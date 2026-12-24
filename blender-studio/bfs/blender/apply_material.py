"""Set a surface preset (data/materials, bs.material.v1) on the materials of ANY object, headless.

blender -b --factory-startup --python apply_material.py -- --blend <shot-or-character.blend> --preset <id>
        --out <PILOT_SC01_SH010_anim_v007.blend> [--objects a,b | all] [--material name,name] [--report <json>]

For every chosen object and every material slot with a node tree, the Principled BSDF node (found by type, never by
name) gets the preset's values. An input the running Blender does not have is reported as missing, not guessed. The
geometry and the keys are not touched. Saved through bfs.saveguard: projects only, never over a file, never library\\.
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

from bfs import materials, models, naming, paths, saveguard  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "preset": None, "out": None, "objects": "all", "material": None, "report": None}
    names = {"--blend": "blend", "--preset": "preset", "--out": "out", "--objects": "objects",
             "--material": "material", "--report": "report"}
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
    if not opts["blend"] or not opts["preset"] or not opts["out"]:
        raise SystemExit("--blend, --preset and --out are required")
    return opts


def principled(mat):
    if mat is None or not mat.use_nodes or mat.node_tree is None:
        return None
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def set_input(node, key, value):
    """Set the first of the Principled input names this Blender has. Returns the name used, or None."""
    for name in materials.INPUT_NAMES[key]:
        if name in node.inputs:
            node.inputs[name].default_value = value
            return name
    return None


def main():
    opts = parse_args()
    opts["blend"] = models.resolve(str(opts["blend"]), "acting")
    out = Path(opts["out"])
    info = naming.classify(out.name, "shot-file")
    if not info or not info["ok"]:
        raise SystemExit(f"--out must be a shot file name like PILOT_SC01_SH010_anim_v007.blend, got {out.name}")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: materials are set on a copy, never saved into library\\")
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)

    path = paths.repo_root() / "data" / "materials" / f"{opts['preset']}.json"
    if not path.is_file():
        raise SystemExit(f"no material preset {opts['preset']} in data\\materials")
    preset = materials.load_preset(path)
    wanted = materials.values(preset)

    bpy.ops.wm.open_mainfile(filepath=str(opts["blend"]))
    objs = [o for o in bpy.data.objects if o.type == "MESH"]
    if opts["objects"] != "all":
        names = set(opts["objects"].split(","))
        objs = [o for o in objs if o.name in names]
        missing_obj = names - {o.name for o in objs}
        if missing_obj:
            raise SystemExit(f"objects not in the file: {sorted(missing_obj)}")
    mat_filter = set(opts["material"].split(",")) if opts["material"] else None

    touched, skipped, missing = {}, [], set()
    seen = set()
    for ob in objs:
        for slot in ob.material_slots:
            mat = slot.material
            if mat is None or mat.name in seen:
                continue
            if mat_filter is not None and mat.name not in mat_filter:
                continue
            seen.add(mat.name)
            node = principled(mat)
            if node is None:
                skipped.append(mat.name)
                continue
            used = {}
            for key, value in wanted.items():
                name = set_input(node, key, value)
                if name is None:
                    missing.add(key)
                else:
                    used[key] = name
            touched[mat.name] = {"object": ob.name, "inputs": used}

    saved = saveguard.safe_save_as(out)
    report = {"schema": "bfs.apply-material.v1", "preset": preset["id"], "values": wanted,
              "materials": touched, "skipped_no_principled": skipped, "missing_inputs": sorted(missing),
              "saved": str(saved)}
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_APPLY_MATERIAL_OK", json.dumps({"preset": preset["id"], "materials": sorted(touched),
                                               "missing": report["missing_inputs"], "saved": report["saved"]}))


main()
