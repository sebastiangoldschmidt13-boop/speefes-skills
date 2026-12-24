"""Roblox Studio import pack for a baked fight (bs.fightbake.v1): one .rbxmx per rig with the whole scene.

    python -m bfs.rbxscene export --bake <bake_dir> --rig r15|r6 --set <scene.blend.set.json> --out <file.rbxmx>
    python -m bfs.rbxscene check <file.rbxmx>

What lands in Studio (drag the file into Workspace, or right-click Workspace > Insert from File):
  Model "<title>_<RIG>"  (ModelStreamingMode Persistent, so streaming never drops a part)
    Origin            anchored invisible part at the scene origin; move the model and playback follows it
    Set/              every set piece of the Blender hall as a Part (windows Neon), same sizes and places
    Actors/<id>/      default block rig: HumanoidRootPart (anchored) + R15 or R6 parts joined by Motor6Ds with the
                      standard joint names, a classic Head mesh and the default face decal; no accessories
    FX/               empty: effect parts are made and removed by the player while it runs
    Data/             ModuleScripts: Meta, Camera_k, Actor_<id>_k, FX_k (integer text, chunked under 190k chars)
    FightPlayer       Script with RunContext Client: Play button / key P, Skip button / key X
Nothing is uploaded and no asset ids are needed: the face is rbxasset://textures/face.png (built into Roblox).
Coordinates: Blender (x, y, z) -> Roblox (x, z, -y); rotations R -> P R P^T (bfs.fightrig.rot_to_roblox).
"""

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

from bfs import fightrig as FR

P = FR.P_B2R
CHUNK = 190_000
HERE = Path(__file__).resolve().parent

# light presets for Roblox (approximations of the Blender presets in bfs/blender/fight_build.py PRESETS)
RB_PRESETS = {
    "warm":        dict(ambient=[0.42, 0.3, 0.22], brightness=2.6, clock=15.6, sun=[1.0, 0.72, 0.45], fog=[1.0, 0.8, 0.62], fog_density=0.36, haze=2.2, tint=[1.0, 0.9, 0.82], contrast=0.12, saturation=0.08, cc_brightness=0.02, glow=[1, 1, 1], glow_brightness=0, window_transparency=0),
    "warm_bright": dict(ambient=[0.6, 0.45, 0.35], brightness=3.4, clock=15.0, sun=[1.0, 0.8, 0.55], fog=[1.0, 0.86, 0.72], fog_density=0.42, haze=3.0, tint=[1.0, 0.93, 0.86], contrast=0.08, saturation=0.05, cc_brightness=0.06, glow=[1, 1, 1], glow_brightness=0, window_transparency=0),
    "dust_haze":   dict(ambient=[0.45, 0.33, 0.25], brightness=1.8, clock=16.8, sun=[1.0, 0.72, 0.45], fog=[1.0, 0.8, 0.62], fog_density=0.62, haze=5.0, tint=[1.0, 0.88, 0.78], contrast=0.1, saturation=0.0, cc_brightness=0.0, glow=[1, 1, 1], glow_brightness=0, window_transparency=0),
    "dark_purple": dict(ambient=[0.08, 0.03, 0.1], brightness=0.0, clock=0.0, sun=[0, 0, 0], fog=[0.35, 0.15, 0.45], fog_density=0.3, haze=1.0, tint=[0.85, 0.65, 1.0], contrast=0.25, saturation=0.2, cc_brightness=-0.05, glow=[0.85, 0.3, 1.0], glow_brightness=4, window_transparency=0.85),
    "dark_green":  dict(ambient=[0.04, 0.09, 0.09], brightness=0.1, clock=0.5, sun=[0.5, 0.8, 0.9], fog=[0.2, 0.5, 0.45], fog_density=0.3, haze=1.0, tint=[0.75, 1.0, 0.92], contrast=0.25, saturation=0.15, cc_brightness=-0.05, glow=[0.35, 1.0, 0.75], glow_brightness=5, window_transparency=0.8),
    "red_dark":    dict(ambient=[0.1, 0.02, 0.03], brightness=0.0, clock=0.0, sun=[0, 0, 0], fog=[0.5, 0.12, 0.12], fog_density=0.35, haze=1.0, tint=[1.0, 0.7, 0.72], contrast=0.3, saturation=0.2, cc_brightness=-0.05, glow=[1.0, 0.15, 0.25], glow_brightness=4, window_transparency=0.85),
    "sunset_back": dict(ambient=[0.55, 0.4, 0.32], brightness=2.2, clock=17.6, sun=[1.0, 0.7, 0.5], fog=[1.0, 0.82, 0.7], fog_density=0.45, haze=4.0, tint=[1.0, 0.9, 0.8], contrast=0.15, saturation=0.05, cc_brightness=0.05, glow=[1, 1, 1], glow_brightness=0, window_transparency=0),
    "dim_warm":    dict(ambient=[0.2, 0.13, 0.1], brightness=0.8, clock=17.2, sun=[1.0, 0.7, 0.45], fog=[0.45, 0.32, 0.26], fog_density=0.3, haze=1.2, tint=[0.95, 0.85, 0.82], contrast=0.2, saturation=0.05, cc_brightness=-0.04, glow=[0.85, 0.3, 1.0], glow_brightness=2, window_transparency=0.4),
    "white_void":  dict(ambient=[1, 1, 1], brightness=3.0, clock=12.0, sun=[1, 1, 1], fog=[1, 1, 1], fog_density=0.9, haze=10.0, tint=[1, 1, 1], contrast=0, saturation=-1, cc_brightness=0.3, glow=[1, 1, 1], glow_brightness=0, window_transparency=0),
    "black":       dict(ambient=[0, 0, 0], brightness=0, clock=0.0, sun=[0, 0, 0], fog=[0, 0, 0], fog_density=0.9, haze=0.0, tint=[0.2, 0.2, 0.2], contrast=0, saturation=-1, cc_brightness=-0.5, glow=[1, 1, 1], glow_brightness=0, window_transparency=1),
}


# ------------------------------------------------------------------------------------------------- xml helpers
class Ref:
    n = 0

    @classmethod
    def new(cls):
        cls.n += 1
        return f"RBX{cls.n:08X}"


def item(parent, cls, name, ref=None):
    it = ET.SubElement(parent, "Item", {"class": cls, "referent": ref or Ref.new()})
    props = ET.SubElement(it, "Properties")
    prop(props, "string", "Name", name)
    return it, props


def prop(props, typ, name, value=None):
    e = ET.SubElement(props, typ, {"name": name})
    if value is not None:
        e.text = value if isinstance(value, str) else str(value)
    return e


def cframe(props, name, pos, R=np.eye(3)):
    e = ET.SubElement(props, "CoordinateFrame", {"name": name})
    for k, v in zip("XYZ", pos):
        ET.SubElement(e, k).text = f"{float(v):.4f}"
    for i in range(3):
        for j in range(3):
            ET.SubElement(e, f"R{i}{j}").text = f"{float(R[i, j]):.6f}"


def vec3(props, name, v):
    e = ET.SubElement(props, "Vector3", {"name": name})
    for k, x in zip("XYZ", v):
        ET.SubElement(e, k).text = f"{float(x):.4f}"


def color(props, rgb):
    r, g, b = (int(round(max(0.0, min(1.0, c)) * 255)) for c in rgb[:3])
    prop(props, "Color3uint8", "Color3uint8", str((0xFF << 24) | (r << 16) | (g << 8) | b))


def srgb(rgb):
    """Blender material colours are linear; Roblox Color3 is sRGB."""
    out = []
    for c in rgb[:3]:
        c = max(0.0, min(1.0, float(c)))
        out.append(12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)
    return out


MATERIAL = {"Plastic": 256, "SmoothPlastic": 272, "Neon": 288, "Wood": 512, "Concrete": 816, "Metal": 1088, "Glass": 1568}


def part(parent, name, cf_pos, R, size, rgb, cls="Part", material="SmoothPlastic", anchored=True, transparency=0.0,
         shape=1, cast_shadow=True, collide=False):
    it, pr = item(parent, cls, name)
    cframe(pr, "CFrame", cf_pos, R)
    vec3(pr, "size", size)
    color(pr, rgb)
    prop(pr, "token", "Material", str(MATERIAL[material]))
    prop(pr, "bool", "Anchored", "true" if anchored else "false")
    prop(pr, "bool", "CanCollide", "true" if collide else "false")
    prop(pr, "bool", "CanTouch", "false")
    prop(pr, "bool", "CastShadow", "true" if cast_shadow else "false")
    prop(pr, "float", "Transparency", f"{transparency:.3f}")
    for s in ("TopSurface", "BottomSurface", "FrontSurface", "BackSurface", "LeftSurface", "RightSurface"):
        prop(pr, "token", s, "0")
    if cls == "Part":
        prop(pr, "token", "shape", str(shape))
    return it, pr


def script(parent, cls, name, source, run_context=None):
    it, pr = item(parent, cls, name)
    if run_context is not None:
        prop(pr, "token", "RunContext", str(run_context))
    e = prop(pr, "ProtectedString", "Source")
    e.text = source
    return it


# ------------------------------------------------------------------------------------------------- data encoding
def q_rb(q_wxyz):
    """Blender quaternion (w,x,y,z) -> Roblox (qx,qy,qz,qw) under the P similarity (det P = +1)."""
    w, x, y, z = q_wxyz
    v = P @ np.array([x, y, z])
    return v[0], v[1], v[2], w


def ints(vals, scale):
    return ",".join(str(int(round(float(v) * scale))) for v in vals)


def chunk_records(prefix, start, recs, data_folder):
    """recs: list of record strings (empty = hidden) for frames start.. -> ModuleScripts prefix_1..k."""
    k, i = 1, 0
    while i < len(recs):
        size, j = 0, i
        while j < len(recs) and size + len(recs[j]) + 1 < CHUNK:
            size += len(recs[j]) + 1
            j += 1
        j = max(j, i + 1)
        body = ";".join(recs[i:j])
        script(data_folder, "ModuleScript", f"{prefix}_{k}", f'return {{start = {start + i}, recs = "{body}"}}')
        i, k = j, k + 1
    return k - 1


def luau_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float, np.floating, np.integer)):
        return f"{float(v):.4g}" if isinstance(v, (float, np.floating)) else str(int(v))
    if isinstance(v, str):
        return json.dumps(v)
    if isinstance(v, dict):
        return "{" + ", ".join(f"[{json.dumps(k)}] = {luau_value(x)}" for k, x in v.items()) + "}"
    return "{" + ", ".join(luau_value(x) for x in v) + "}"


# ------------------------------------------------------------------------------------------------- export
def export(bake_dir, rig, set_json, out, title="WVM_Fight"):
    bake_dir = Path(bake_dir)
    meta = json.loads((bake_dir / "bake.json").read_text(encoding="utf-8"))
    Z = np.load(bake_dir / "bake.npz")
    N, fps = meta["frames"], meta["fps"]
    parts_tab, order, _ = FR.RIGS[rig]
    Ref.n = 0
    root = ET.Element("roblox", {"xmlns:xmime": "http://www.w3.org/2005/05/xmlmime",
                                 "xmlns:xsi": "http://www.w3.org/2001/XMLSchema-instance",
                                 "xsi:noNamespaceSchemaLocation": "http://www.roblox.com/roblox.xsd", "version": "4"})
    mdl, mpr = item(root, "Model", f"{title}_{rig.upper()}")
    prop(mpr, "token", "ModelStreamingMode", "2")
    part(mdl, "Origin", (0, 0, 0), np.eye(3), (1, 1, 1), (1, 1, 1), transparency=1.0, cast_shadow=False)

    # set
    sf, _ = item(mdl, "Folder", "Set")
    for s in json.loads(Path(set_json).read_text(encoding="utf-8")):
        R = P @ np.array(s["rot"]) @ P.T
        sx, sy, sz = s["size"]
        size = [max(sx, 0.05), max(sz, 0.05), max(sy, 0.05)]
        rgb = srgb(s["rgb"])
        if s["neon"]:
            it, pr = part(sf, s["name"], P @ np.array(s["centre"]), R, size, [1.0, 0.86, 0.66], material="Neon",
                          cast_shadow=False)
            a = ET.SubElement(pr, "BinaryString", {"name": "AttributesSerialize"})
            a.text = _attr_bool("window", True)
            continue
        mat = "Concrete" if s["name"].startswith(("wall", "floor", "pillar", "ceiling")) else (
            "Wood" if s["name"].startswith(("beam", "brace", "crate", "table", "chair")) else "SmoothPlastic")
        if s["shape"] == "cyl":
            # Roblox cylinders run along local X; Blender's along local Z: turn the part so X follows the long axis
            Rc = R @ np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]], float)
            part(sf, s["name"], P @ np.array(s["centre"]), Rc, [size[1], size[0], size[2]], rgb, material="Metal"
                 if s["name"].startswith("barrel") else "Glass", shape=2)
        else:
            part(sf, s["name"], P @ np.array(s["centre"]), R, size, rgb, material=mat)

    # actors
    af, _ = item(mdl, "Folder", "Actors")
    joint_part = {}
    for aid, info in meta["actors"].items():
        cols = dict({"skin": [0.9, 0.7, 0.55], "shirt": [0.5, 0.5, 0.5], "pants": [0.2, 0.2, 0.25]},
                    **info.get("colors", {}))
        cols.setdefault("sleeve", cols["shirt"])
        cols.setdefault("shoes", cols["pants"])
        am, _ = item(af, "Model", aid)
        refs = {}
        hrp_size = (2, 2, 1)
        hz = FR.RIGS[rig][2]
        it, pr = part(am, "HumanoidRootPart", (0, -500, 0), np.eye(3), hrp_size, (0.6, 0.6, 0.6), transparency=1.0,
                      cast_shadow=False)
        refs["HumanoidRootPart"] = (it.get("referent"), np.zeros(3))
        for p in order:
            parent, joint, pivot, centre, size = parts_tab[p]
            if p == "Head" or "Hand" in p:
                rgb = cols.get("skin", [0.9, 0.7, 0.55])
            elif "Arm" in p:
                rgb = cols.get("sleeve", cols.get("shirt")) if ("Lower" in p or rig == "r6") else cols.get("shirt")
            elif p in ("UpperTorso", "Torso"):
                rgb = cols.get("shirt", [0.5, 0.5, 0.5])
            elif "Foot" in p:
                rgb = cols.get("shoes", cols.get("pants"))
            else:
                rgb = cols.get("pants", [0.2, 0.2, 0.25])
            c = np.array(centre)
            rsize = [size[0], size[2], size[1]]
            it, pr = part(am, p, P @ (c + np.array([0, 0, -500])), np.eye(3), rsize, srgb(rgb), anchored=False)
            prop(pr, "bool", "Massless", "true")
            refs[p] = (it.get("referent"), c)
            if p == "Head":
                mi, mp = item(it, "SpecialMesh", "Mesh")
                prop(mp, "token", "MeshType", "0")
                vec3(mp, "Scale", (1.0, 1.0, 1.0))
                di, dp = item(it, "Decal", "face")
                cont = ET.SubElement(dp, "Content", {"name": "Texture"})
                ET.SubElement(cont, "url").text = "rbxasset://textures/face.png"
                prop(dp, "token", "Face", "5")
            # Motor6D lives in the child part, Roblox style
            pref, pc = refs[parent]
            mi, mp = item(it, "Motor6D", joint)
            ET.SubElement(mp, "Ref", {"name": "Part0"}).text = pref
            ET.SubElement(mp, "Ref", {"name": "Part1"}).text = it.get("referent")
            cframe(mp, "C0", P @ (np.array(pivot) - pc))
            cframe(mp, "C1", P @ (np.array(pivot) - c))
            joint_part[joint] = p
    # Data
    df, _ = item(mdl, "Folder", "Data")
    item(mdl, "Folder", "FX")
    joints = [parts_tab[p][1] for p in order]
    # camera: Roblox camera looks down -Z with +Y up like Blender's, so only the world turns: R_rb = P R_b
    crecs = []
    for f in range(N):
        Rb = FR.quat_to_mat(Z["cam_quat"][f])
        q = FR.mat_to_quat(P @ Rb)
        lens = float(Z["cam_lens"][f])
        hf = 2 * np.arctan(18.0 / lens)
        vf = np.degrees(2 * np.arctan(np.tan(hf / 2) * 9 / 16))
        crecs.append(ints(P @ Z["cam_pos"][f], 100) + "," + ints([q[1], q[2], q[3], q[0]], 1e4) + "," + str(int(vf * 100)))
    chunk_records("Camera", 0, crecs, df)
    for aid in meta["actors"]:
        vis = Z[f"vis__{aid}"]
        recs = []
        for f in range(N):
            if not vis[f]:
                recs.append("")
                continue
            vals = list(P @ Z[f"pos__{aid}__{rig}"][f])
            rq = q_rb(Z[f"quat__{aid}__{rig}"][f])
            r = ints(vals, 100) + "," + ints(rq, 1e4)
            for p in order:
                r += "," + ints(q_rb(Z[f"loc__{aid}__{rig}__{p}"][f]), 1e4)
            recs.append(r)
        chunk_records(f"Actor_{aid}", 0, recs, df)
    # fx: one record per active frame, in shared chunks
    fx_meta, entries = [], []
    for i, fm in enumerate(meta["fx"]):
        al = Z[f"fx{i}__alpha"]
        on = np.nonzero(al > 0.002)[0]
        fx_meta.append({"shape": fm["shape"], "color": srgb(fm["color"]), "emit": float(fm.get("emit", 0.0))})
        if not len(on):
            continue
        a0, a1 = int(on[0]), int(on[-1]) + 1
        recs = []
        for f in range(a0, a1):
            if al[f] <= 0.002:
                recs.append("")
                continue
            sx, sy, sz = Z[f"fx{i}__scale"][f]
            recs.append(ints(P @ Z[f"fx{i}__pos"][f], 100) + "," + ints(q_rb(Z[f"fx{i}__quat"][f]), 1e4) + ","
                        + ints([sx, sz, sy], 100) + "," + str(int(round(float(al[f]) * 100))))
        entries.append((i + 1, a0, ";".join(recs)))
    k, buf, size = 1, [], 0
    for ent in entries + [(None, None, None)]:
        idx, a0, body = ent
        if body is None or (size + len(body) + 40 > CHUNK and buf):
            src = "return {" + ", ".join(f'[{j}] = {{{s}, "{b}"}}' for j, s, b in buf) + "}"
            script(df, "ModuleScript", f"FX_{k}", src)
            k, buf, size = k + 1, [], 0
            if body is None:
                break
        buf.append((idx, a0, body))
        size += len(body) + 40
    # screen tracks
    scr_meta = []
    for i, sm in enumerate(meta["screen"]):
        al = Z[f"scr{i}__alpha"]
        on = np.nonzero(al > 0.002)[0]
        a0, a1 = (int(on[0]), int(on[-1]) + 1) if len(on) else (0, 1)
        scr_meta.append({"kind": sm["kind"], "color": srgb(sm.get("color", [1, 1, 1])), "start": a0,
                         "alpha": ints(al[a0:a1], 100)})
    li = Z["light"].astype(int)
    changes = [[0, int(li[0]) + 1]] + [[f, int(li[f]) + 1] for f in range(1, N) if li[f] != li[f - 1]]
    presets = [RB_PRESETS[n] for n in meta["lights"]]
    meta_lua = {"fps": fps, "frames": N, "rig": rig.upper(), "actors": {a: True for a in meta["actors"]},
                "joint_order": joints, "joint_part": joint_part, "fx": fx_meta, "screen": scr_meta,
                "presets": presets, "light_changes": changes}
    script(df, "ModuleScript", "Meta", "return " + luau_value(meta_lua))
    script(mdl, "Script", "FightPlayer", (HERE / "rbxscene_player.luau").read_text(encoding="utf-8"), run_context=2)
    tree = ET.ElementTree(root)
    ET.indent(tree, space="", level=0)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out, encoding="utf-8", xml_declaration=False)
    print(f"[rbxscene] {rig}: {Ref.n} instances, {out.stat().st_size / 1e6:.1f} MB -> {out}")
    return out


def _attr_bool(name, value):
    """AttributesSerialize: u32 count, then per attribute: u32 len + name, u8 type (0x03 bool), u8 value; base64."""
    import base64
    import struct
    b = struct.pack("<I", 1) + struct.pack("<I", len(name)) + name.encode() + bytes([0x03, 1 if value else 0])
    return base64.b64encode(b).decode()


def check(path):
    """Structural check: XML parses, referents unique, Motor6D refs resolve, every ModuleScript under the size cap,
    every actor has its full joint set, decoded camera/actor records have the right field counts."""
    tree = ET.parse(path)
    errs, refs, motors, sizes = [], set(), [], []
    for it in tree.iter("Item"):
        r = it.get("referent")
        if r in refs:
            errs.append(f"duplicate referent {r}")
        refs.add(r)
        if it.get("class") == "Motor6D":
            motors.append([e.text for e in it.iter("Ref")])
        if it.get("class") in ("ModuleScript", "Script"):
            src = it.find("Properties/ProtectedString").text or ""
            sizes.append(len(src))
            if len(src) > 200_000:
                errs.append(f"script over 200k chars: {it.find('Properties/string').text}")
    for m in motors:
        for r in m:
            if r not in refs:
                errs.append(f"Motor6D ref {r} missing")
    names = {}
    for it in tree.iter("Item"):
        if it.get("class") == "ModuleScript":
            names[it.find("Properties/string").text] = it.find("Properties/ProtectedString").text
    meta_src = names.get("Meta", "")
    njoint = meta_src.count('"joint_order"') and meta_src.split('["joint_order"] = {')[1].split("}")[0].count(",") + 1
    for nm, src in names.items():
        if nm.startswith(("Camera_", "Actor_")):
            body = src.split('recs = "')[1].rsplit('"', 1)[0]
            want = 8 if nm.startswith("Camera_") else 7 + 4 * njoint
            for rec in body.split(";"):
                if rec and len(rec.split(",")) != want:
                    errs.append(f"{nm}: record with {len(rec.split(','))} fields, want {want}")
                    break
    res = {"file": str(path), "instances": len(refs), "motors": len(motors), "scripts": len(sizes),
           "largest_script": max(sizes) if sizes else 0, "joints": njoint, "errors": errs[:20], "ok": not errs}
    print(json.dumps(res, indent=1))
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bfs.rbxscene")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--bake", required=True)
    e.add_argument("--rig", default="r15", choices=["r15", "r6"])
    e.add_argument("--set", required=True)
    e.add_argument("--out", required=True)
    e.add_argument("--title", default="WVM_Fight")
    c = sub.add_parser("check")
    c.add_argument("file")
    a = ap.parse_args(argv)
    if a.cmd == "export":
        export(a.bake, a.rig, a.set, a.out, a.title)
    else:
        return 0 if check(a.file)["ok"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
