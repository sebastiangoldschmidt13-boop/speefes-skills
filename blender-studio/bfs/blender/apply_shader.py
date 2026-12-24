"""Put a look (data/shaders, bs.shader.v1) on the materials of ANY object, headless.

blender -b --factory-startup --python apply_shader.py -- --blend <shot-or-character.blend>
        --out <PILOT_SC01_SH010_shade_v001.blend> [--look <id>[,<id>...] | none] [--outline <id> | none]
        [--objects a,b | all] [--material name,name] [--exposure-ev -3.32] [--thickness 0.008] [--report <json>]

--look     at most one base look (toon-2band, toon-3band, flat-pixel, soft-skin) plus rim-light and emissive-glow.
           'none' takes the look off again.
--outline  an inverted-hull outline for any mesh (outline-black). 'none' removes it.
At least one of the two is needed. Each one only touches its own part: --outline alone leaves the look as it is.

How a look is built: the material's own nodes are kept. New nodes are added beside them, tagged `bfs_shader`, and
the material output is moved over to them. The colour and the cut-out alpha come from whatever fed the original
shader (an image texture, any node chain, or a plain colour). The original link is remembered on the node it came
from, so a later run first takes the old look off completely and then builds the new one: nothing stacks.

The outline is a Solidify modifier called `bfs_outline` at the end of the stack, with one extra material slot for
every slot the mesh had, so a cut-out texture also cuts out its line.

--exposure-ev is the exposure of the render that will show the file (stage_report.json: exposure.applied_ev). Looks
that read or emit light are scaled to it. The default is the stage renderer's auto-key, -3.32.

The geometry and the keys are not touched. Saved through bfs.saveguard: projects only, never over a file, never
library\\. A JSON report is written beside the new file unless --report names another place.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

from bfs import models, naming, paths, saveguard, shading  # noqa: E402

TAG = "bfs_shader"                      # on every node a look adds
ORIG = "bfs_orig_surface"               # on the original shader node: the identifier of the output that fed the surface
REWIRED = "bfs_rewired"                 # on the material output a look moved
PREV_INTERP = "bfs_prev_interpolation"  # on an image node whose interpolation a look changed
RECORD = "bfs_shader_look"              # on the material: what is on it, as JSON text
OUTLINE_TAG = "bfs_outline"             # on materials made for the outline
OUTLINE_BASE_TAG = "bfs_outline_base"   # on the plain material given to a mesh that had none
OUTLINE_MOD = "bfs_outline"             # the modifier's name

COLOUR_INPUTS = ("Base Color", "Color", "Diffuse Color", "Albedo")
COLOUR_SHADERS = {"BSDF_DIFFUSE", "EMISSION", "BSDF_GLOSSY", "BSDF_ANISOTROPIC", "SUBSURFACE_SCATTERING",
                  "BSDF_TRANSLUCENT", "BSDF_TOON", "BSDF_SHEEN", "BSDF_VELVET", "BSDF_GLASS", "BSDF_REFRACTION"}


# ---- command line -----------------------------------------------------------------------------

def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    names = {"--blend": "blend", "--out": "out", "--look": "look", "--outline": "outline", "--objects": "objects",
             "--material": "material", "--exposure-ev": "exposure_ev", "--thickness": "thickness",
             "--report": "report"}
    opts = {v: None for v in names.values()}
    opts["objects"] = "all"
    i = 0
    while i < len(argv):
        a = argv[i]
        if a not in names:
            raise SystemExit(f"unknown argument {a}")
        i += 1
        if i >= len(argv):
            raise SystemExit(f"{a} needs a value")
        opts[names[a]] = argv[i]
        i += 1
    if not opts["blend"] or not opts["out"]:
        raise SystemExit("--blend and --out are required")
    if opts["look"] is None and opts["outline"] is None:
        raise SystemExit("give --look, --outline or both")
    return opts


def number(text, flag):
    try:
        return float(text)
    except ValueError:
        raise SystemExit(f"{flag} needs a number, got {text!r}")


# ---- small node helpers ------------------------------------------------------------------------

def sock(collection, identifier):
    """A socket by its identifier. Names repeat (Mix, Mix Shader, Math) and differ from identifiers in places."""
    for s in collection:
        if s.identifier == identifier:
            return s
    raise KeyError(f"no socket {identifier!r} in {[s.identifier for s in collection]}")


def find_input(node, name):
    return next((s for s in node.inputs if s.name == name or s.identifier == name), None)


def source_of(socket):
    """What feeds an input: ('link', output socket) or ('value', the stored value)."""
    if socket.is_linked:
        return ("link", socket.links[0].from_socket)
    value = socket.default_value
    try:
        return ("value", tuple(float(v) for v in value))
    except TypeError:
        return ("value", float(value))


def follow(node, socket):
    """Step back over reroutes to the node that really produces a shader."""
    seen = 0
    while node.type == "REROUTE" and node.inputs[0].is_linked and seen < 64:
        socket = node.inputs[0].links[0].from_socket
        node = socket.node
        seen += 1
    return node, socket


def upstream_images(socket):
    """Image texture nodes that feed an output socket, directly or through other nodes (node groups are not entered)."""
    found, seen, stack = [], set(), [socket.node]
    while stack:
        node = stack.pop()
        if node.name in seen:
            continue
        seen.add(node.name)
        if node.type == "TEX_IMAGE":
            found.append(node)
        for inp in node.inputs:
            for link in inp.links:
                stack.append(link.from_node)
    return sorted(found, key=lambda n: n.name)


# ---- reading a material ------------------------------------------------------------------------

def shader_facts(node, depth=0):
    """Where a shader node's colour, cut-out alpha and normal come from, or None when no colour can be found."""
    if depth > 8:
        return None
    node, _ = follow(node, None)
    facts = {"colour": None, "alpha": None, "invert": False, "normal": None, "principled": None,
             "alpha_in_principled": False, "notes": []}
    if node.type == "BSDF_PRINCIPLED":
        facts["principled"] = node
        facts["colour"] = source_of(sock(node.inputs, "Base Color"))
        alpha = source_of(sock(node.inputs, "Alpha"))
        if not (alpha[0] == "value" and alpha[1] >= 1.0):
            facts["alpha"] = alpha
            facts["alpha_in_principled"] = True
        normal = sock(node.inputs, "Normal")
        if normal.is_linked:
            facts["normal"] = source_of(normal)
        return facts
    if node.type in COLOUR_SHADERS:
        colour = find_input(node, "Color")
        if colour is None:
            return None
        facts["colour"] = source_of(colour)
        normal = find_input(node, "Normal")
        if normal is not None and normal.is_linked:
            facts["normal"] = source_of(normal)
        return facts
    if node.type in ("MIX_SHADER", "ADD_SHADER"):
        branches = [s for s in node.inputs if s.type == "SHADER"]
        nodes = [follow(s.links[0].from_node, s.links[0].from_socket)[0] if s.is_linked else None for s in branches]
        clear = [n is not None and n.type == "BSDF_TRANSPARENT" for n in nodes]
        if node.type == "MIX_SHADER" and clear.count(True) == 1:
            other = nodes[clear.index(False)]
            inner = shader_facts(other, depth + 1) if other is not None else None
            if inner is None:
                return None
            if inner["alpha"] is not None:
                inner["notes"].append("two cut-outs in one material: only the outer mix factor is used")
            inner["alpha"] = source_of(sock(node.inputs, "Fac"))
            inner["invert"] = clear[1]          # factor 1 shows the second branch
            inner["alpha_in_principled"] = False
            return inner
        for n in nodes:
            inner = shader_facts(n, depth + 1) if n is not None else None
            if inner is not None:
                inner["notes"].append("mixed shaders: the colour of one branch is used")
                inner["alpha_in_principled"] = False    # the mix around it is replaced, so wrap the cut-out again
                return inner
        return None
    if node.type == "GROUP":
        for name in COLOUR_INPUTS:
            colour = find_input(node, name)
            if colour is not None and colour.type == "RGBA":
                facts["colour"] = source_of(colour)
                alpha = find_input(node, "Alpha")
                if alpha is not None and (alpha.is_linked or float(alpha.default_value) < 1.0):
                    facts["alpha"] = source_of(alpha)
                normal = find_input(node, "Normal")
                if normal is not None and normal.is_linked:
                    facts["normal"] = source_of(normal)
                facts["notes"].append(f"node group: colour taken from its input {colour.name!r}")
                return facts
    return None


def analyse(mat):
    """(facts, None) for a material with its original wiring, or (None, why not)."""
    nt = mat.node_tree
    if nt is None:
        return None, "no node tree"
    out = nt.get_output_node("EEVEE")
    if out is None:
        return None, "no material output"
    surface = sock(out.inputs, "Surface")
    if not surface.is_linked:
        return None, "nothing is connected to the surface output"
    link = surface.links[0]
    facts = shader_facts(link.from_node)
    if facts is None:
        images = upstream_images(link.from_socket)
        if not images:
            return None, f"no base colour found behind a {link.from_node.bl_idname}"
        facts = {"colour": ("link", sock(images[0].outputs, "Color")), "alpha": None, "invert": False, "normal": None,
                 "principled": None, "alpha_in_principled": False,
                 "notes": [f"unknown shader: the first image texture, {images[0].name!r}, is used as the colour"]}
    facts.update({"out": out, "surface_node": link.from_node, "surface_socket": link.from_socket})
    return facts, None


def describe(source):
    if source is None:
        return "none"
    kind, value = source
    if kind == "value":
        if isinstance(value, tuple):
            return "colour " + ", ".join(f"{v:.3f}" for v in value[:3])
        return f"value {value:.3f}"
    images = upstream_images(value)
    if images:
        return "image " + ", ".join(sorted({n.image.name if n.image else "(no image)" for n in images}))
    return f"linked {value.node.bl_idname}"


def dropped_inputs(facts, kind):
    """What the original shader had that a toon or flat look does not carry over."""
    node = facts["principled"]
    if node is None or kind not in ("toon", "flat"):
        return []
    keep = {"Base Color", "Alpha", "Weight"} | ({"Normal"} if kind == "toon" else set())
    lost = [s.identifier for s in node.inputs if s.is_linked and s.identifier not in keep]
    strength = sock(node.inputs, "Emission Strength")
    colour = sock(node.inputs, "Emission Color")
    emits = strength.is_linked or strength.default_value > 0.0
    if emits and (colour.is_linked or max(tuple(colour.default_value)[:3]) > 0.0):
        lost.append("the original emission")
    return lost


# ---- taking a look off -------------------------------------------------------------------------

def strip_look(mat):
    """Put a material back as it was before any look. Returns what was found: nodes removed and whether the original
    link could be restored."""
    nt = mat.node_tree
    result = {"removed": 0, "restored": False, "lost_original": False}
    if nt is None:
        return result
    for node in nt.nodes:
        if PREV_INTERP in node:
            node.interpolation = node[PREV_INTERP]
            del node[PREV_INTERP]
    original = next((n for n in nt.nodes if ORIG in n), None)
    out = next((n for n in nt.nodes if REWIRED in n), None)
    had_look = RECORD in mat or any(TAG in n for n in nt.nodes)
    if original is not None and out is not None:
        nt.links.new(sock(original.outputs, original[ORIG]), sock(out.inputs, "Surface"))
        result["restored"] = True
    elif had_look:
        result["lost_original"] = True
    for node in [n for n in nt.nodes if ORIG in n]:
        del node[ORIG]
    for node in [n for n in nt.nodes if REWIRED in n]:
        del node[REWIRED]
    for node in [n for n in nt.nodes if TAG in n]:
        nt.nodes.remove(node)
        result["removed"] += 1
    if RECORD in mat:
        del mat[RECORD]
    return result


# ---- building a look ---------------------------------------------------------------------------

class Builder:
    """Adds tagged nodes to one material's tree, to the right of the original nodes' output."""

    def __init__(self, mat, anchor):
        self.nt = mat.node_tree
        self.x, self.y = anchor.location.x, anchor.location.y - 450.0
        self.count = 0

    def node(self, idname, role):
        n = self.nt.nodes.new(idname)
        n.name = f"bfs_{role}"
        n.label = n.name
        n[TAG] = 1
        n.location = (self.x - 1400.0 + 200.0 * (self.count % 8), self.y - 260.0 * (self.count // 8))
        self.count += 1
        return n

    def feed(self, source, socket):
        kind, value = source
        if kind == "link":
            self.nt.links.new(value, socket)
        elif isinstance(value, tuple):
            socket.default_value = value
        else:
            current = socket.default_value
            if hasattr(current, "__len__"):
                socket.default_value = [value] * 3 + [1.0] if len(current) == 4 else [value] * len(current)
            else:
                socket.default_value = value

    def math(self, role, operation, a, b):
        n = self.node("ShaderNodeMath", role)
        n.operation = operation
        self.feed(a, sock(n.inputs, "Value"))
        self.feed(b, sock(n.inputs, "Value_001"))
        return ("link", sock(n.outputs, "Value"))

    def emission(self, role, colour, strength):
        n = self.node("ShaderNodeEmission", role)
        self.feed(colour, sock(n.inputs, "Color"))
        self.feed(strength, sock(n.inputs, "Strength"))
        return sock(n.outputs, "Emission")

    def cut_out(self, shader, alpha, role="cutout"):
        """Mix with a transparent shader so the cut-out stays cut out."""
        if alpha is None:
            return shader
        clear = self.node("ShaderNodeBsdfTransparent", f"{role}_clear")
        mix = self.node("ShaderNodeMixShader", f"{role}_mix")
        self.feed(alpha, sock(mix.inputs, "Fac"))
        self.nt.links.new(sock(clear.outputs, "BSDF"), sock(mix.inputs, "Shader"))
        self.nt.links.new(shader, sock(mix.inputs, "Shader_001"))
        return sock(mix.outputs, "Shader")

    def alpha_value(self, facts):
        """The cut-out as a number source where 1 = solid, or None for an opaque material."""
        if facts["alpha"] is None:
            return None
        if facts["invert"]:
            return self.math("alpha_invert", "SUBTRACT", ("value", 1.0), facts["alpha"])
        return facts["alpha"]

    def toon(self, preset, facts, light_ref):
        diffuse = self.node("ShaderNodeBsdfDiffuse", "toon_light")
        sock(diffuse.inputs, "Color").default_value = (1.0, 1.0, 1.0, 1.0)
        if facts["normal"] is not None:
            self.feed(facts["normal"], sock(diffuse.inputs, "Normal"))
        to_rgb = self.node("ShaderNodeShaderToRGB", "toon_to_rgb")
        self.nt.links.new(sock(diffuse.outputs, "BSDF"), sock(to_rgb.inputs, "Shader"))
        grey = self.node("ShaderNodeRGBToBW", "toon_grey")
        self.nt.links.new(sock(to_rgb.outputs, "Color"), sock(grey.inputs, "Color"))
        relative = self.math("toon_relative", "DIVIDE", ("link", sock(grey.outputs, "Val")), ("value", light_ref))
        ramp = self.node("ShaderNodeValToRGB", "toon_bands")
        stops = shading.ramp_stops(preset)
        ramp.color_ramp.interpolation = "CONSTANT"
        elements = ramp.color_ramp.elements
        while len(elements) > 1:
            elements.remove(elements[-1])
        for i, (position, level) in enumerate(stops):
            element = elements[0] if i == 0 else elements.new(position)
            element.position = position
            element.color = (level, level, level, 1.0)
        self.feed(relative, sock(ramp.inputs, "Fac"))
        mix = self.node("ShaderNodeMix", "toon_colour")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.clamp_result = False
        sock(mix.inputs, "Factor_Float").default_value = 1.0
        self.feed(facts["colour"], sock(mix.inputs, "A_Color"))
        self.nt.links.new(sock(ramp.outputs, "Color"), sock(mix.inputs, "B_Color"))
        shader = self.emission("toon_emit", ("link", sock(mix.outputs, "Result_Color")), ("value", light_ref))
        return self.cut_out(shader, self.alpha_value(facts))

    def flat(self, preset, facts, light_ref):
        notes = []
        images = []
        for source in (facts["colour"], facts["alpha"]):
            if source is not None and source[0] == "link":
                images += [n for n in upstream_images(source[1]) if n not in images]
        for node in images:
            if node.interpolation != preset["interpolation"]:
                node[PREV_INTERP] = node.interpolation
                node.interpolation = preset["interpolation"]
        if facts["colour"][0] == "link" and not images:
            notes.append("no image node found behind the colour, so no interpolation was set")
        shader = self.emission("flat_emit", facts["colour"], ("value", light_ref * preset["level"]))
        return self.cut_out(shader, self.alpha_value(facts)), notes

    def soft_skin(self, preset, facts):
        notes = []
        new = self.node("ShaderNodeBsdfPrincipled", "skin_bsdf")
        old = facts["principled"]
        if old is not None:
            for source in old.inputs:
                if source.identifier == "Weight":
                    continue
                target = sock(new.inputs, source.identifier)
                if source.is_linked:
                    self.nt.links.new(source.links[0].from_socket, target)
                elif hasattr(source, "default_value"):
                    target.default_value = source.default_value
            for prop in ("distribution", "subsurface_method"):
                if hasattr(old, prop):
                    setattr(new, prop, getattr(old, prop))
        else:
            self.feed(facts["colour"], sock(new.inputs, "Base Color"))
            if facts["normal"] is not None:
                self.feed(facts["normal"], sock(new.inputs, "Normal"))
            notes.append("no Principled BSDF to copy: a new one takes the colour and the normal only")
        wanted = {"Subsurface Weight": preset["subsurface_weight"],
                  "Subsurface Radius": tuple(preset["subsurface_radius"]),
                  "Subsurface Scale": preset["subsurface_scale_m"]}
        if "roughness" in preset:
            wanted["Roughness"] = preset["roughness"]
        if "specular" in preset:
            wanted["Specular IOR Level"] = preset["specular"]
        for identifier, value in wanted.items():
            target = sock(new.inputs, identifier)
            if target.is_linked:
                notes.append(f"{identifier} was driven by a node; the preset's number replaces it in this look")
                for link in list(target.links):
                    self.nt.links.remove(link)
            target.default_value = value
        shader = sock(new.outputs, "BSDF")
        if old is not None and facts["alpha_in_principled"]:
            return shader, notes                       # the copy already carries the Alpha input
        return self.cut_out(shader, self.alpha_value(facts)), notes

    def layer(self, preset, facts, light_ref, below):
        """Add a rim or glow light on top of `below`. It is multiplied by the cut-out, so clear pixels stay clear."""
        kind = preset["kind"]
        strength = ("value", preset["strength"] * light_ref)
        if kind == "rim":
            weight = self.node("ShaderNodeLayerWeight", "rim_facing")
            sock(weight.inputs, "Blend").default_value = 0.5      # Facing is then 0 face-on, 1 at a grazing angle
            if facts["normal"] is not None:
                self.feed(facts["normal"], sock(weight.inputs, "Normal"))
            power = self.math("rim_power", "POWER", ("link", sock(weight.outputs, "Facing")), ("value", preset["power"]))
            strength = self.math("rim_strength", "MULTIPLY", power, strength)
            colour = ("value", (*preset["colour"], 1.0))
        else:
            colour = facts["colour"] if preset["colour"] is None else ("value", (*preset["colour"], 1.0))
        alpha = self.alpha_value(facts)
        if alpha is not None:
            strength = self.math(f"{kind}_alpha", "MULTIPLY", strength, alpha)
        light = self.emission(f"{kind}_emit", colour, strength)
        add = self.node("ShaderNodeAddShader", f"{kind}_add")
        self.nt.links.new(below, sock(add.inputs, "Shader"))
        self.nt.links.new(light, sock(add.inputs, "Shader_001"))
        return sock(add.outputs, "Shader")


def apply_look(mat, plan, light_ref):
    """Build the planned look on one material (already stripped). Returns its report entry, or (None, why not)."""
    facts, why = analyse(mat)
    if facts is None:
        return None, why
    base, layers = plan["base"], plan["layers"]
    builder = Builder(mat, facts["out"])
    notes = list(facts["notes"])
    entry = {"colour_from": describe(facts["colour"]), "cut_out_from": describe(facts["alpha"]),
             "base": base["id"] if base else None, "layers": [p["id"] for p in layers]}
    lost = dropped_inputs(facts, base["kind"]) if base else []
    shader = facts["surface_socket"]
    if base is not None:
        if base["kind"] == "toon":
            shader = builder.toon(base, facts, light_ref)
        elif base["kind"] == "flat":
            shader, more = builder.flat(base, facts, light_ref)
            notes += more
        else:
            shader, more = builder.soft_skin(base, facts)
            notes += more
    for preset in layers:
        shader = builder.layer(preset, facts, light_ref, shader)
    facts["surface_node"][ORIG] = facts["surface_socket"].identifier
    facts["out"][REWIRED] = 1
    mat.node_tree.links.new(shader, sock(facts["out"].inputs, "Surface"))
    mat[RECORD] = json.dumps({"look": [p["id"] for p in ([base] if base else []) + layers],
                              "light_reference": light_ref})
    if mat.node_tree.animation_data is not None:
        notes.append("animation on this material's nodes stays on the original nodes and is not copied to the look")
    entry.update({"nodes_added": builder.count, "not_carried_over": lost, "notes": notes})
    return entry, None


# ---- the outline -------------------------------------------------------------------------------

def strip_outline(objects):
    """Remove the outline from these objects (all objects that share one mesh are passed in together)."""
    removed = 0
    for ob in objects:
        for mod in [m for m in ob.modifiers if m.name == OUTLINE_MOD and m.type == "SOLIDIFY"]:
            ob.modifiers.remove(mod)
            removed += 1
    for mesh in {ob.data.name: ob.data for ob in objects}.values():
        slots = mesh.materials
        popped = 0
        for i in range(len(slots) - 1, -1, -1):          # ours are at the end, so no face changes material
            mat = slots[i]
            if mat is not None and (OUTLINE_TAG in mat or OUTLINE_BASE_TAG in mat):
                slots.pop(index=i)
                popped += 1
        if popped and len(slots) == 0:
            slots.clear()                                # popping the last one leaves an empty slot on the object
    for mat in list(bpy.data.materials):
        if (OUTLINE_TAG in mat or OUTLINE_BASE_TAG in mat) and mat.users == 0:
            bpy.data.materials.remove(mat)
    return removed


def cut_out_copy(source):
    """(a copy of the source material with any look taken off, its facts) when its original wiring has a cut-out,
    else (None, None). The caller owns the copy."""
    if source is None or OUTLINE_BASE_TAG in source:
        return None, None
    probe = source.copy()
    strip_look(probe)
    facts, _ = analyse(probe)
    if facts is None or facts["alpha"] is None:
        bpy.data.materials.remove(probe)
        return None, None
    return probe, facts


def outline_material(preset_id, colour, light_ref, source=None, invisible=False):
    """A back-face-culled flat colour for one slot. A source with a cut-out gets its own copy, so the same texture
    cuts the line out; all opaque sources share one material; `invisible` draws nothing."""
    mat = facts = None
    if invisible:
        name = f"{OUTLINE_TAG}_{preset_id}_none"
    else:
        mat, facts = cut_out_copy(source)
        name = f"{OUTLINE_TAG}_{preset_id}" if mat is None else f"{OUTLINE_TAG}_{preset_id}_{source.name}"
    existing = bpy.data.materials.get(name)
    if existing is not None and existing != mat and OUTLINE_TAG in existing:
        if mat is not None:
            bpy.data.materials.remove(mat)
        return existing                                   # two meshes with the same material share the line
    if mat is None:
        mat = bpy.data.materials.new(name)
        if mat.node_tree is None:
            mat.use_nodes = True
        mat.node_tree.nodes.clear()
        out = mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
    else:
        mat.name = name
        out = facts["out"]
    builder = Builder(mat, out)
    if invisible:
        shader = sock(builder.node("ShaderNodeBsdfTransparent", "outline_none").outputs, "BSDF")
        mat.surface_render_method = "DITHERED"
    else:
        shader = builder.emission("outline_emit", ("value", (*colour, 1.0)), ("value", light_ref))
        if facts is not None:
            shader = builder.cut_out(shader, builder.alpha_value(facts), "outline")
    mat.node_tree.links.new(shader, sock(out.inputs, "Surface"))
    mat[OUTLINE_TAG] = source.name if facts is not None else ""
    mat.use_backface_culling = True
    mat.use_backface_culling_shadow = True     # without this the hull shades the model it wraps
    mat.diffuse_color = (*colour, 0.0 if invisible else 1.0)
    return mat


def open_edges(mesh):
    uses = [0] * len(mesh.edges)
    for loop in mesh.loops:
        uses[loop.edge_index] += 1
    return sum(1 for n in uses if n == 1)


def model_size(objects):
    """Largest dimension of the world box around all the objects as they stand (armature and modifiers included)."""
    dg = bpy.context.evaluated_depsgraph_get()
    points = []
    for ob in objects:
        ev = ob.evaluated_get(dg)
        points += [ev.matrix_world @ Vector(c) for c in ev.bound_box]
    if not points:
        return 0.0
    return max(max(p[i] for p in points) - min(p[i] for p in points) for i in range(3))


def add_outline(objects, preset, thickness_m, light_ref, material_filter):
    report, prepared = {}, {}
    for ob in objects:
        mesh = ob.data
        warnings = []
        if not mesh.polygons:
            report[ob.name] = {"skipped": "no faces"}
            continue
        if ob.get("bfs_hidden_at_rest"):        # eyelids wait inside the face: a line round them would show there
            report[ob.name] = {"skipped": "hidden at rest"}
            continue
        if mesh.name not in prepared:
            if len(mesh.materials) == 0:
                plain = bpy.data.materials.new(f"bfs_base_{mesh.name}")
                if plain.node_tree is None:
                    plain.use_nodes = True
                plain[OUTLINE_BASE_TAG] = 1
                mesh.materials.append(plain)
            count = len(mesh.materials)
            sources = [slot.material for slot in ob.material_slots]
            for source in sources:                         # one line slot per original slot, in the same order
                skip = material_filter is not None and (source is None or source.name not in material_filter)
                # the skin patches behind a drawn eye (add_face_parts.py) are meant not to be seen as shapes
                skip = skip or (source is not None and source.name.startswith(("BFS_eye_cover", "BFS_eye_back")))
                mesh.materials.append(outline_material(preset["id"], preset["colour"], light_ref, source, skip))
            prepared[mesh.name] = count
        count = prepared[mesh.name]
        scale = ob.matrix_world.to_scale()
        factor = sum(abs(v) for v in scale) / 3.0
        if factor <= 0:
            report[ob.name] = {"skipped": "the object's scale is zero"}
            continue
        if max(abs(v) for v in scale) - min(abs(v) for v in scale) > 0.01 * factor:
            warnings.append("uneven object scale: the line is thicker in some directions")
        if ob.matrix_world.determinant() < 0:
            warnings.append("mirrored object (negative scale): check that the line is not inside out")
        edges = open_edges(mesh)
        if edges:
            warnings.append(f"{edges} open edges (an open or split mesh): little or no line along open borders, "
                            "and the hull may crack where vertices are split")
        mod = ob.modifiers.new(OUTLINE_MOD, "SOLIDIFY")
        mod.thickness = thickness_m / factor
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.use_even_offset = True
        mod.use_quality_normals = True
        mod.use_rim = False
        mod.material_offset = count
        report[ob.name] = {"thickness_m": thickness_m, "thickness_object_units": mod.thickness,
                           "slots_before": count, "faces": len(mesh.polygons), "open_edges": edges,
                           "warnings": warnings}
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    for ob in objects:
        row = report.get(ob.name)
        if row is None or "skipped" in row or ob.name not in bpy.context.view_layer.objects:
            continue
        ev = ob.evaluated_get(dg)
        mesh = ev.to_mesh()
        row["hull_faces"] = sum(1 for p in mesh.polygons if p.material_index >= row["slots_before"])
        ev.to_mesh_clear()
    return report


# ---- main --------------------------------------------------------------------------------------

def tagged_counts(materials):
    return {m.name: sum(1 for n in m.node_tree.nodes if TAG in n) for m in materials if m.node_tree is not None}


def main():
    opts = parse_args()
    opts["blend"] = models.resolve(str(opts["blend"]), "acting")
    out = Path(opts["out"])
    info = naming.classify(out.name, "shot-file")
    if not info or not info["ok"]:
        raise SystemExit(f"--out must be a shot file name like PILOT_SC01_SH010_shade_v001.blend, got {out.name}")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: looks are put on a copy, never saved into library\\")
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else out.with_name(out.stem + "_shading.json")
    saveguard.check_write_path(report_path)
    if not Path(opts["blend"]).is_file():
        raise SystemExit(f"no such file: {opts['blend']}")

    try:
        exposure = shading.DEFAULT_EXPOSURE_EV if opts["exposure_ev"] is None else number(opts["exposure_ev"],
                                                                                          "--exposure-ev")
        light_ref = shading.light_reference(exposure)
        look = outline = None
        if opts["look"] is not None:
            look = shading.plan_look([shading.get(i) for i in shading.parse_ids(opts["look"])])
        if opts["outline"] is not None:
            ids = shading.parse_ids(opts["outline"])
            if len(ids) > 1:
                raise shading.ShaderError("--outline takes one preset")
            outline = shading.plan_outline(shading.get(ids[0])) if ids else False
        thickness = None if opts["thickness"] is None else number(opts["thickness"], "--thickness")
        if thickness is not None:
            if not outline:
                raise shading.ShaderError("--thickness only goes with an --outline preset")
            shading.outline_thickness(outline, 1.0, thickness)
    except shading.ShaderError as exc:
        raise SystemExit(f"refused: {exc}")

    bpy.ops.wm.open_mainfile(filepath=str(Path(opts["blend"]).resolve()))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    chosen = meshes
    if opts["objects"] != "all":
        names = set(opts["objects"].split(","))
        chosen = [o for o in meshes if o.name in names]
        missing = names - {o.name for o in chosen}
        if missing:
            raise SystemExit(f"refused: no mesh objects with these names: {sorted(missing)}")
    if not chosen:
        raise SystemExit("refused: the file has no mesh objects")
    for ob in chosen:
        if ob.library is not None or ob.data.library is not None:
            raise SystemExit(f"refused: {ob.name} is linked from another file; make it local first")

    own = []                                      # the chosen objects' own materials, each once
    for ob in chosen:
        for slot in ob.material_slots:
            mat = slot.material
            if mat is not None and mat not in own and OUTLINE_TAG not in mat and OUTLINE_BASE_TAG not in mat:
                own.append(mat)
    material_filter = set(opts["material"].split(",")) if opts["material"] else None
    if material_filter is not None:
        missing = material_filter - {m.name for m in own}
        if missing:
            raise SystemExit(f"refused: no chosen object uses these materials: {sorted(missing)}")
    targets = [m for m in own if material_filter is None or m.name in material_filter]

    warnings, touched, skipped, removed_looks = [], {}, {}, {}
    if look is not None:
        wants_look = look["base"] is not None or bool(look["layers"])
        engine = bpy.context.scene.render.engine
        if look["base"] is not None and look["base"]["kind"] == "toon" and "EEVEE" not in engine:
            warnings.append(f"the file renders with {engine}; the toon look needs Eevee (Shader to RGB)")
        for mat in targets:
            if mat.library is not None:
                skipped[mat.name] = "linked from another file"
                continue
            users = sorted(o.name for o in bpy.data.objects
                           if o.type == "MESH" and any(s.material == mat for s in o.material_slots))
            stripped = strip_look(mat)
            if stripped["removed"]:
                removed_looks[mat.name] = stripped
            if stripped["lost_original"]:
                warnings.append(f"{mat.name}: the original shader node was gone, so the old look could only be deleted")
            if not wants_look:
                continue
            entry, why = apply_look(mat, look, light_ref)
            if entry is None:
                skipped[mat.name] = why
                continue
            entry["objects"] = users
            others = [n for n in users if n not in {o.name for o in chosen}]
            if others:
                warnings.append(f"{mat.name} is shared: this also changes {', '.join(others)}")
            touched[mat.name] = entry
        for ob in chosen:
            if not any(s.material for s in ob.material_slots):
                warnings.append(f"{ob.name} has no material, so it got no look")
        if wants_look and not touched:
            raise SystemExit(f"refused: no material could take the look: {skipped or 'the objects have none'}")
        if any(p["kind"] == "flat" for p in ([look["base"]] if look["base"] else [])):
            warnings.append("flat look: render with view transform Standard to see the painted colours "
                            "(AgX, the default, shifts them)")

    outline_report, outline_removed = {}, 0
    thickness_m = None
    if outline is not None:
        shared = {o.data.name for o in chosen}
        group = [o for o in meshes if o.data.name in shared]
        extra = sorted(o.name for o in group if o not in chosen)
        if extra:
            warnings.append(f"outline: {', '.join(extra)} share a mesh with a chosen object and are treated with it")
        outline_removed = strip_outline(group)
        if outline:
            bpy.context.view_layer.update()
            try:
                thickness_m = shading.outline_thickness(outline, model_size(group), thickness)
            except shading.ShaderError as exc:
                raise SystemExit(f"refused: {exc}")
            outline_report = add_outline(group, outline, thickness_m, light_ref, material_filter)
            for name, row in outline_report.items():
                warnings += [f"{name}: {w}" for w in row.get("warnings", [])]

    every = sorted((m for m in bpy.data.materials), key=lambda m: m.name)
    counts = {k: v for k, v in tagged_counts(every).items() if v}
    saved = saveguard.safe_save_as(out)
    report = {
        "schema": "bfs.apply-shader.v1", "blender_version": bpy.app.version_string,
        "source": str(Path(opts["blend"]).resolve()), "saved": str(saved),
        "look": None if look is None else
        [p["id"] for p in ([look["base"]] if look["base"] else []) + look["layers"]],
        "outline": None if outline is None else (outline["id"] if outline else "none"),
        "exposure_ev": exposure, "light_reference": light_ref,
        "objects": sorted(o.name for o in chosen), "materials": touched, "skipped": skipped,
        "looks_removed": removed_looks, "outline_modifiers_removed": outline_removed,
        "outline_thickness_m": thickness_m, "outline_objects": outline_report,
        "added_nodes_per_material": counts, "warnings": warnings,
        "basis": "house choice, to be judged by eye",
    }
    saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_APPLY_SHADER_OK", json.dumps({"look": report["look"], "outline": report["outline"],
                                             "materials": sorted(touched), "saved": report["saved"],
                                             "report": str(report_path), "warnings": len(warnings)}))


main()
