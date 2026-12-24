"""Headless: night look-dev helpers on a small built scene (floor under a haze box, a red front LED driven through a
Math node, a head that turns to the camera, lights thinned out) and the audit report."""
import json
import unittest
from pathlib import Path

import _env

from bfs import blender_run

BLENDER_OK = Path(blender_run.BLENDER).is_file() if hasattr(blender_run, "BLENDER") else True

SCRIPT = r'''
import json, math, sys
from pathlib import Path
import bpy
from mathutils import Vector
sys.path.insert(0, sys.argv[sys.argv.index("--") + 2])
import night_lookdev as nl
out = Path(sys.argv[sys.argv.index("--") + 1])
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
bpy.ops.mesh.primitive_plane_add(size=20); floor = bpy.context.object; floor.name = "STA_pad"
bpy.ops.mesh.primitive_cube_add(size=4, location=(0, 0, 1)); haze = bpy.context.object; haze.name = "BEAM_box"
vm = bpy.data.materials.new("beam_volume"); vm.use_nodes = True; nt = vm.node_tree
bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"); outn = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
nt.links.remove(outn.inputs["Surface"].links[0]); vol = nt.nodes.new("ShaderNodeVolumePrincipled")
nt.links.new(vol.outputs[0], outn.inputs["Volume"]); haze.data.materials.append(vm)
bpy.ops.mesh.primitive_cube_add(size=0.1, location=(2, 0, 0.5)); led = bpy.context.object; led["bfs_light_group"] = "head"
m = bpy.data.materials.new("SPR_led_drl"); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
em = nt.nodes.new("ShaderNodeEmission"); em.inputs["Color"].default_value = (1, 0.035, 0.03, 1)
val = nt.nodes.new("ShaderNodeValue"); val.outputs[0].default_value = 1.0
mul = nt.nodes.new("ShaderNodeMath"); mul.operation = "MULTIPLY"; mul.inputs[1].default_value = 40
nt.links.new(val.outputs[0], mul.inputs[0]); nt.links.new(mul.outputs[0], em.inputs["Strength"])
o = nt.nodes.new("ShaderNodeOutputMaterial"); nt.links.new(em.outputs[0], o.inputs["Surface"]); led.data.materials.append(m)
bpy.ops.object.armature_add(location=(0, 0, 1.4)); rig = bpy.context.object; rig.name = "RIG"
bpy.ops.object.mode_set(mode="EDIT"); b = rig.data.edit_bones[0]; b.name = "Head"; b.head = (0, 0, 0); b.tail = (0, 0, 0.3)
bpy.ops.object.mode_set(mode="OBJECT")
bpy.ops.mesh.primitive_cube_add(size=0.3, location=(0, 0, 1.55)); head = bpy.context.object; head.name = "SEB_Head"
bpy.ops.mesh.primitive_cube_add(size=0.05, location=(0.16, 0, 1.55)); face = bpy.context.object; face.name = "SEB_acc_mask"
for ob in (head, face):
    ob.parent = rig; ob.parent_type = "BONE"; ob.parent_bone = "Head"; ob.matrix_parent_inverse = (rig.matrix_world @ rig.pose.bones["Head"].matrix @ __import__("mathutils").Matrix.Translation((0, 0.3, 0))).inverted()
bpy.ops.object.camera_add(location=(0, 5, 3.0)); cam = bpy.context.object; sc.camera = cam   # above the head: pitch is tested too
nl.aim(cam, (0, 5, 3.0), (0, 0, 1.5))
lights = []
for i, (x, y) in enumerate([(-2, -2), (0, -2), (2, -2), (-2, 2), (0, 2), (2, 2)]):
    ld = bpy.data.lights.new(f"canopy_{i}", "POINT"); ld.energy = 300
    lo = bpy.data.objects.new(f"canopy_{i}", ld); lo.location = (x, y, 4); sc.collection.objects.link(lo); lights.append(lo)
bpy.context.view_layer.update()
def facing():
    hc = sum((head.matrix_world @ Vector(c) for c in head.bound_box), Vector()) / 8
    fc = sum((face.matrix_world @ Vector(c) for c in face.bound_box), Vector()) / 8
    return math.degrees((fc - hc).angle(cam.matrix_world.translation - hc))
res = {}
hit, loc = nl.find_floor((0.5, 0.5, 1.0))
res["floor"] = hit.name if hit else None
res["is_volume"] = nl.is_volume(haze)
res["strength"] = nl.emission_strength(m)[1]
res["set_index"] = nl.set_unlinked(mul, 70)
res["strength_after"] = nl.emission_strength(m)[1]
res["face_before"] = facing()
res["yaw_pitch"] = nl.head_look(rig, "Head", face, head, cam.matrix_world.translation, max_yaw=95)
res["face_after"] = facing()
res["thin"] = nl.thin_lights(lights, [(0, -2), (2, 2)])
res["audit"] = nl.audit()
out.write_text(json.dumps(res))
'''


@unittest.skipUnless(BLENDER_OK, "needs blender.exe")
class NightLookdev(_env.TempRootsCase):
    def test_helpers_and_audit(self):
        work = self.repo / "projects" / "T1"
        work.mkdir(parents=True)
        script = work / "night_check.py"
        script.write_text(SCRIPT, encoding="utf-8")
        out = work / "night.json"
        r = blender_run.run(script, [out, _env.CODE_ROOT / "bfs" / "blender"], timeout=300)
        self.assertTrue(r.ok, blender_run.log_tail(r.log_path))
        res = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(res["floor"], "STA_pad")                 # the ray stepped past the haze box
        self.assertTrue(res["is_volume"])
        self.assertEqual(res["strength"], 40.0)
        self.assertEqual(res["set_index"], 1)                     # input 0 is linked from the driver value
        self.assertEqual(res["strength_after"], 70.0)
        self.assertGreater(res["face_before"], 60)
        self.assertLess(res["face_after"], 3)   # 90 degree turn; the default 80 degree cap would leave 10
        self.assertEqual(res["thin"], [2, 4])
        warns = " ".join(res["audit"]["warnings"])
        self.assertIn("SPR_led_drl", warns)
        self.assertIn("emits red", warns)
        self.assertEqual(res["audit"]["lights_on"], 2)


if __name__ == "__main__":
    unittest.main()
