"""Blender side of bfs/rbx_toolbox.py. Run only through it, never by hand:

    blender -b --factory-startup --python rbx_toolbox_blender.py -- --mode probe --out <new json> --addon-parent <dir>
    blender -b --factory-startup --python rbx_toolbox_blender.py -- --mode run --op <idname> --args-json <json>
            --out <new .blend under projects\\> [--report <new json>] --addon-parent <dir>

Enables the RBX Toolbox add-on from its installed folder. Every socket connect attempt is recorded (and refused), with
the thread it came from: the add-on's own background update check runs on its own thread at load and is reported
apart from anything the operator itself does on the main thread. `probe` lists the add-on's operators. `run` calls one
operator, checks the scene changed, and saves to a NEW file through the studio save guard (bfs/saveguard.py).

Never opens a live Blender: this is a fresh `--factory-startup` process, and nothing is uploaded or sent.
"""

import argparse
import json
import os
import socket
import sys
import threading
import time
import traceback

import addon_utils
import bpy

ADDON = "RBX_Toolbox"
ATTEMPTS = []
MAIN = threading.main_thread()


def _record(address):
    current = threading.current_thread()
    ATTEMPTS.append({
        "address": str(address),
        "thread": current.name,
        "main_thread": current is MAIN,
        "t": round(time.time(), 3),
    })


def _blocked_connect(self, address, *args, **kwargs):
    _record(address)
    raise OSError("blocked by rbx_toolbox_blender: no network in the studio runs")


def _blocked_connect_ex(self, address, *args, **kwargs):
    _record(address)
    return 10061  # WSAECONNREFUSED


def install_network_recorder():
    socket.socket.connect = _blocked_connect
    socket.socket.connect_ex = _blocked_connect_ex


def _args():
    argv = sys.argv
    rest = argv[argv.index("--") + 1:] if "--" in argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("probe", "run"), required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--report")
    parser.add_argument("--op")
    parser.add_argument("--args-json", default="{}")
    parser.add_argument("--addon-parent", required=True)
    return parser.parse_args(rest)


def _walk(classes):
    for cls in classes:
        yield cls
        yield from _walk(cls.__subclasses__())


def _addon_operators(addon_parent):
    """Operator classes whose defining module file is inside the add-on folder."""
    root = os.path.normcase(os.path.join(addon_parent, ADDON))
    found = []
    for cls in _walk(bpy.types.Operator.__subclasses__()):
        module = getattr(cls, "__module__", "") or ""
        file = getattr(sys.modules.get(module), "__file__", "") or ""
        if not file or not os.path.normcase(file).startswith(root):
            continue
        found.append({
            "class": cls.__name__,
            "idname": getattr(cls, "bl_idname", "") or "",
            "label": getattr(cls, "bl_label", "") or "",
            "module": module,
            "description": (getattr(cls, "bl_description", "") or "")[:160],
        })
    return sorted(found, key=lambda d: (d["module"], d["class"]))


def _operator_callable(idname):
    category, name = idname.split(".", 1)
    return getattr(getattr(bpy.ops, category), name)


def _scene_names():
    return {
        "objects": {o.name for o in bpy.data.objects},
        "collections": {c.name for c in bpy.data.collections},
    }


def _enable(addon_parent):
    sys.path.insert(0, addon_parent)
    addon_utils.enable(ADDON, default_set=False, persistent=False)
    mod = sys.modules.get(ADDON)
    if mod is None:
        raise RuntimeError(f"{ADDON} did not load from {addon_parent}")
    return getattr(mod, "bl_info", {}).get("version")


def run_probe(args):
    version = _enable(args.addon_parent)
    report = {
        "mode": "probe",
        "blender": bpy.app.version_string,
        "addon_version": version,
        "addon_parent": args.addon_parent,
        "operators": _addon_operators(args.addon_parent),
        "network_attempts": list(ATTEMPTS),
    }
    report["operator_count"] = len(report["operators"])
    addon_utils.disable(ADDON, default_set=False)
    with open(args.out, "x", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2, ensure_ascii=False)
    print(f"RBX_PROBE operators={report['operator_count']} network_attempts={len(ATTEMPTS)}")
    return 0


def run_op(args):
    version = _enable(args.addon_parent)
    before_run = len(ATTEMPTS)
    before = _scene_names()
    op_args = json.loads(args.args_json or "{}")
    result, error = None, None
    try:
        result = _operator_callable(args.op)(**op_args)
        result = sorted(result) if isinstance(result, set) else result
    except Exception:  # the operator's own error is the record, not a crash of this script
        error = traceback.format_exc(limit=6)
    during = ATTEMPTS[before_run:]
    after = _scene_names()
    new_objects = sorted(after["objects"] - before["objects"])
    new_collections = sorted(after["collections"] - before["collections"])
    main_thread_network = [a for a in during if a["main_thread"]]
    background_network = [a for a in during if not a["main_thread"]]

    saved_to = None
    if error is None and result == ["FINISHED"] and not main_thread_network and (new_objects or new_collections):
        repo_root = os.environ.get("BFS_REPO_ROOT")
        if repo_root:
            sys.path.insert(0, repo_root)
        from bfs import saveguard
        saved_to = str(saveguard.safe_save_as(args.out, repo_root=repo_root))

    passed = bool(saved_to) and error is None and not main_thread_network
    report = {
        "mode": "run",
        "op": args.op,
        "args": op_args,
        "blender": bpy.app.version_string,
        "addon_version": version,
        "result": result,
        "error": error,
        "new_objects": new_objects[:200],
        "new_object_count": len(new_objects),
        "new_collections": new_collections,
        "network_at_load": list(ATTEMPTS[:before_run]),
        "network_on_main_thread": main_thread_network,
        "network_on_background_threads": background_network,
        "saved_to": saved_to,
        "passed": passed,
    }
    print(f"RBX_RUN op={args.op} result={result} new_objects={len(new_objects)} "
          f"main_network={len(main_thread_network)} passed={passed}")
    if args.report:
        with open(args.report, "x", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=False)
    addon_utils.disable(ADDON, default_set=False)
    return 0


def main():
    args = _args()
    install_network_recorder()
    if args.mode == "probe":
        return run_probe(args)
    if not args.op:
        raise SystemExit("--op is required in run mode")
    return run_op(args)


if __name__ == "__main__":
    sys.exit(main())
