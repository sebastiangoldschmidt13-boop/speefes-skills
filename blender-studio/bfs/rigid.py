"""Rig identifier: what rig is in a file, how sure, what is missing, and how its joints map onto Roblox R15.

  python -m bfs.rigid <file> [<file> ...] [--json out.json]
      .rbxmx/.rbxlx (every rigged Model inside: Motor6D / AnimationConstraint / Humanoid), .gltf/.glb (skins and nodes),
      .json (a part-name keyed dict such as rigs/r15_meshes.json), .fbx/.blend (read through headless Blender).

Families: roblox_r15, roblox_r6, rigify_metarig, rigify_generated, mixamo, unreal, unity_humanoid, quadruped, custom.
Each result: family, confidence (share of that family's key joints found), missing key joints, joint count, root, and an
R15 mapping (which bone would drive each R15 part) built from side words (left/right, .L/_l) and body words.
"""
import argparse
import json
import re
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"

R15 = ["HumanoidRootPart", "LowerTorso", "UpperTorso", "Head", "LeftUpperArm", "LeftLowerArm", "LeftHand", "RightUpperArm",
       "RightLowerArm", "RightHand", "LeftUpperLeg", "LeftLowerLeg", "LeftFoot", "RightUpperLeg", "RightLowerLeg", "RightFoot"]
R6 = ["HumanoidRootPart", "Torso", "Head", "Left Arm", "Right Arm", "Left Leg", "Right Leg"]
FAMILIES = {
    "roblox_r15": R15[1:],
    "roblox_r6": R6[1:],
    "rigify_metarig": ["spine", "spine.003", "upper_arm.L", "forearm.L", "hand.L", "thigh.L", "shin.L", "foot.L", "upper_arm.R", "thigh.R"],
    "rigify_generated": ["DEF-spine", "DEF-upper_arm.L", "DEF-thigh.L", "ORG-spine", "MCH-WGT"],
    "mixamo": ["mixamorig:Hips", "mixamorig:Spine", "mixamorig:Head", "mixamorig:LeftArm", "mixamorig:LeftForeArm",
               "mixamorig:LeftUpLeg", "mixamorig:LeftLeg", "mixamorig:RightArm", "mixamorig:RightUpLeg"],
    "unreal": ["pelvis", "spine_01", "neck_01", "head", "clavicle_l", "upperarm_l", "lowerarm_l", "hand_l", "thigh_l", "calf_l", "foot_l"],
    "unity_humanoid": ["Hips", "Spine", "Chest", "Neck", "Head", "LeftUpperArm", "LeftLowerArm", "LeftHand", "LeftUpperLeg", "LeftLowerLeg", "LeftFoot"],
}
# body words -> R15 part (side is added from the side words); order matters: the first match wins
WORDS = [("hand|wrist|palm", "Hand"), ("fore ?arm|lower ?arm|elbow|lowerarm", "LowerArm"), ("upper ?arm|arm|shoulder(?!.*blade)", "UpperArm"),
         ("foot|ankle|toe", "Foot"), ("thigh|up ?leg|upper ?leg|hip(?!s)", "UpperLeg"), ("shin|calf|lower ?leg|knee|leg", "LowerLeg"),
         ("head|skull", "Head"), ("chest|upper ?torso|spine.?0?[2-4]|ribs|upper ?body", "UpperTorso"),
         ("hips|pelvis|lower ?torso|spine$|spine.?0?1$|waist", "LowerTorso"), ("root|humanoidrootpart", "HumanoidRootPart")]
LEFT = re.compile(r"(^|[^a-z])(left|l)([^a-z]|$)|\.l$|_l$|left", re.I)
RIGHT = re.compile(r"(^|[^a-z])(right|r)([^a-z]|$)|\.r$|_r$|right", re.I)
QUAD = re.compile(r"(front|back|fore|hind|rear).?(leg|paw|foot)|tail|paw|snout|muzzle|wing|[._](f|b|h)(l|r)$", re.I)   # leg.FL, paw_hr


# ------------------------------------------------------------------------------------------------- readers
def read_rbxmx(path):
    """One entry per Model that holds joints: {name, joints: [(name, parent)]}."""
    root = ET.parse(path).getroot()
    out = []

    def name_of(item):
        for p in item.findall("Properties/string"):
            if p.get("name") == "Name":
                return p.text or ""
        return ""

    def walk_models(item):
        for ch in item.findall("Item"):
            if ch.get("class") == "Model":
                if any(d.get("class") == "Model" for d in ch.findall(".//Item")) and any(
                        d.get("class") == "Model" and any(x.get("class") in ("Motor6D", "Humanoid", "AnimationConstraint") for x in d.iter("Item"))
                        for d in ch.findall(".//Item")):
                    walk_models(ch)        # a group of characters: report each rigged Model inside, not the group
                    continue
                parts, joints, refs = {}, [], {}
                for d in ch.iter("Item"):
                    refs[d.get("referent")] = d
                for d in ch.iter("Item"):
                    if d.get("class") in ("Part", "MeshPart"):
                        parts[d.get("referent")] = name_of(d)
                for d in ch.iter("Item"):
                    if d.get("class") in ("Motor6D", "AnimationConstraint", "Weld", "Motor"):
                        pr = {p.get("name"): (p.text or "") for p in d.findall("Properties/Ref")}
                        a, b = pr.get("Part0") or pr.get("Attachment0"), pr.get("Part1") or pr.get("Attachment1")
                        if d.get("class") == "AnimationConstraint":   # attachments: their parent part
                            a = _parent_ref(refs, a); b = _parent_ref(refs, b)
                        if a in parts and b in parts:
                            joints.append((parts[b], parts[a]))
                has_hum = any(d.get("class") == "Humanoid" for d in ch.iter("Item"))
                if joints or has_hum:
                    names = {c for c, _ in joints} | {p for _, p in joints}
                    root_ = [p for p in names if p not in {c for c, _ in joints}]
                    out.append({"name": name_of(ch), "joints": joints + [(r, None) for r in root_], "parts": sorted(set(parts.values()))})
                else:
                    walk_models(ch)
            else:
                walk_models(ch)

    walk_models(root)
    return out


def _parent_ref(refs, ref):
    if ref not in refs:
        return ref
    for item in refs.values():
        if refs[ref] in list(item):
            return item.get("referent")
    return ref


def read_gltf(path):
    path = Path(path)
    if path.suffix.lower() == ".glb":
        b = path.read_bytes()
        L = struct.unpack("<I", b[12:16])[0]
        j = json.loads(b[20:20 + L])
    else:
        j = json.loads(path.read_text(encoding="utf-8"))
    nodes = j.get("nodes", [])
    parent = {}
    for i, n in enumerate(nodes):
        for c in n.get("children", []):
            parent[c] = i
    out = []
    skins = j.get("skins", [])
    for si, s in enumerate(skins or [{"joints": list(range(len(nodes))), "name": "nodes"}]):
        js = set(s["joints"])
        joints = [(nodes[k].get("name", f"node{k}"), nodes[parent[k]].get("name") if parent.get(k) in js else None) for k in s["joints"]]
        out.append({"name": s.get("name", f"skin{si}"), "joints": joints})
    return out


def read_blender(path):
    """fbx/blend through headless Blender: armature bones (name, parent), else mesh object hierarchy."""
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "dump.json"
        script = Path(td) / "dump.py"
        script.write_text(
            "import bpy, json, sys\n"
            f"src = r'{Path(path).resolve()}'\n"
            "if src.lower().endswith('.fbx'):\n"
            "    bpy.ops.wm.read_factory_settings(use_empty=True); bpy.ops.import_scene.fbx(filepath=src)\n"
            "res = []\n"
            "for o in bpy.data.objects:\n"
            "    if o.type == 'ARMATURE':\n"
            "        res.append({'name': o.name, 'joints': [(b.name, b.parent.name if b.parent else None) for b in o.data.bones]})\n"
            "if not res:\n"
            "    res.append({'name': 'objects', 'joints': [(o.name, o.parent.name if o.parent else None) for o in bpy.data.objects if o.type in ('MESH', 'EMPTY')]})\n"
            f"json.dump(res, open(r'{out}', 'w'))\n", encoding="utf-8")
        args = [BLENDER, "-b"] + ([str(path)] if str(path).lower().endswith(".blend") else ["--factory-startup"]) + ["-noaudio", "--python", str(script)]
        subprocess.run(args, capture_output=True, timeout=600)
        if not out.exists():
            raise RuntimeError(f"Blender could not read {path}")
        return [{"name": r["name"], "joints": [tuple(x) for x in r["joints"]]} for r in json.load(open(out))]


def read_any(path):
    s = Path(path).suffix.lower()
    if s in (".rbxmx", ".rbxlx"):
        return read_rbxmx(path)
    if s in (".gltf", ".glb"):
        return read_gltf(path)
    if s in (".fbx", ".blend"):
        return read_blender(path)
    if s == ".json":
        d = json.load(open(path, encoding="utf-8"))
        return [{"name": Path(path).stem, "joints": [(k, None) for k in d]}]
    raise ValueError(f"unsupported file type: {s}")


# ------------------------------------------------------------------------------------------------- classify
def _norm(n):
    return n.split(":")[-1] if n.lower().startswith("mixamorig") else n


def side_of(name):
    n = _norm(name)
    if LEFT.search(n) and not RIGHT.search(n.replace("Left", "")):
        return "Left"
    if RIGHT.search(n):
        return "Right"
    return ""


def map_r15(names):
    """Best bone per R15 part. Several bones may share a body word (spine, spine.001...): the one nearest the root wins
    for the trunk parts, the first listed for limbs."""
    m = {}
    for n in names:
        low = re.sub(r"^(def|org|mch|mixamorig)[-_:]", "", _norm(n), flags=re.I).lower()
        if re.search(r"(^|[^a-z])(mch|wgt|ik|pole|target|twist|tweak|ctrl|prop)([^a-z]|$)", low):
            continue
        for pat, part in WORDS:
            if re.search(pat, low):
                side = side_of(n) if part not in ("Head", "UpperTorso", "LowerTorso", "HumanoidRootPart") else ""
                if part in ("Hand", "LowerArm", "UpperArm", "Foot", "LowerLeg", "UpperLeg") and not side:
                    break
                key = side + part
                m.setdefault(key, n)
                break
    return {k: m[k] for k in R15 if k in m}


def classify(entry):
    joints = entry["joints"]
    names = [n for n, _ in joints]
    nameset = set(names)
    scores = {}
    for fam, keys in FAMILIES.items():
        found = [k for k in keys if k in nameset or any(n.endswith(k) for n in names)]
        scores[fam] = (len(found) / len(keys), [k for k in keys if k not in found])
    fam, (conf, missing) = max(scores.items(), key=lambda kv: kv[1][0])
    quad = sum(1 for n in names if QUAD.search(n))
    if conf < 0.6:
        fam, missing = ("quadruped", []) if quad >= 3 else ("custom", [])
        conf = round(min(1.0, quad / 6), 2) if fam == "quadruped" else 0.0
    # Roblox R15 and Unity share limb names: LowerTorso/UpperTorso decide
    if fam == "unity_humanoid" and {"LowerTorso", "UpperTorso"} <= nameset:
        fam, conf, missing = "roblox_r15", scores["roblox_r15"][0], scores["roblox_r15"][1]
    roots = [n for n, p in joints if p is None]
    mapping = map_r15(names)
    return {"name": entry.get("name"), "family": fam, "confidence": round(conf, 2), "missing": missing, "joints": len(names),
            "root": roots[:3], "r15_map": mapping, "r15_mapped": f"{len(mapping)}/{len(R15)}",
            "quadruped_words": quad}


def identify(path):
    return [dict(classify(e), file=str(path)) for e in read_any(path)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("files", nargs="+"); ap.add_argument("--json")
    a = ap.parse_args(argv)
    res = []
    for f in a.files:
        try:
            r = identify(f)
        except Exception as e:  # report and go on with the next file
            print(f"[rigid] {f}: {e}", file=sys.stderr)
            continue
        for x in r:
            print(f"[rigid] {Path(f).name} :: {x['name']}: {x['family']} ({x['confidence']:.0%}), {x['joints']} joints, "
                  f"root {x['root']}, R15 mapped {x['r15_mapped']}" + (f", missing {x['missing']}" if x["missing"] else ""))
        res += r
    if a.json:
        json.dump(res, open(a.json, "w", encoding="utf-8"), indent=1)
    return res


if __name__ == "__main__":
    main()
