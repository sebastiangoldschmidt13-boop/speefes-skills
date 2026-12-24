"""Use the RBX Toolbox Blender add-on (Gl2imm/RBX_Toolbox, installed in Blender 5.2) from the studio.

The add-on is a third-party GPL add-on. This module decides which of its operators Claude may run, records what
each run did (scene change, network attempts, traceback), and never runs a network, upload, login, install or
paid-key operator. Standard library only, so it runs without Blender; the Blender side is
bfs/blender/rbx_toolbox_blender.py.

    python -m bfs.rbx_toolbox policy                         print the operator policy table
    python -m bfs.rbx_toolbox scan [--addon-dir <dir>]       static scan: network and dialog hits per add-on module
    python -m bfs.rbx_toolbox probe [--out <new json>]       headless: enable the add-on, list its operators, record sockets
    python -m bfs.rbx_toolbox run --op <idname> [--args <json>] --out <new .blend> [--report <new json>] [--allow-review]

Verdicts (policy, default deny):
    ALLOW     offline, scene-only, run headless here with a recorded run. Still needs a file to save into under projects\\.
    REVIEW    offline by the code scan, never run here yet. `run` refuses it unless --allow-review is given, and the
              report then says "not verified".
    GUI_ONLY  opens a dialog, a folder or a browser, or needs a click. Never run headless.
    NEVER     network, upload, Roblox sign-in, installs, updates, a paid key, or a change that breaks the studio's
              metre rule. Never run by Claude; the owner does it by hand, after his yes.
An operator not in the table is refused as NOT_CLASSIFIED until someone classifies it.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

from . import paths, saveguard

ADDON_NAME = "RBX_Toolbox"
ADDON_DEFAULT_PARENT = Path(os.environ.get("APPDATA", "")) / "Blender Foundation" / "Blender" / "5.2" / "scripts" / "addons"

VERDICTS = ("ALLOW", "REVIEW", "GUI_ONLY", "NEVER")

NETWORK_RE = re.compile(
    r"\brequests\.|\burllib\b|\burlopen\b|\burlretrieve\b|\bhttp\.client\b|\bsocket\.|\bwebbrowser\b|"
    r"\bsubprocess\b|\bensurepip\b|\bhttpx\b|\boauth2\b"
)
DIALOG_RE = re.compile(r"INVOKE_DEFAULT|invoke_props_dialog|invoke_popup|\bshow_popup\b|\bdraw_menu\b|startfile")

# Explicit classifications, by operator idname. Anything not listed is NOT_CLASSIFIED (refused).
# Reasons cite the code (file and what it does). "ALLOW" means: offline by scan AND run headless here.
POLICY = {
    # --- ALLOW: appends the add-on's own template collections, no network, no file write
    "object.rbx_ugc_template": ("ALLOW", "functions/ugc_templates.py: action chain_1, chain_2 or fur_sample appends a collection from the add-on's RBX_Templates.blend. No network in the module. Other actions need a selected mesh: see REVIEW notes."),
    # --- REVIEW: offline by the code scan, not run here yet
    "object.button_bnds": ("REVIEW", "functions/ugc_bounds.py: appends a UGC bounds collection from RBX_Templates.blend; the bnds value picks the size. Not run here."),
    "object.button_cmr": ("REVIEW", "functions/cam_staging.py: camera staging. Not run here."),
    "object.button_dmmy": ("REVIEW", "functions/dmy_buttons.py: dummy rig helper. Not run here."),
    "object.rbx_button_hdrifull": ("REVIEW", "functions/hdri_sky.py: HDRI sky setup from the add-on folder. Not run here."),
    "object.rbx_button_ava": ("REVIEW", "functions/avatar_buttons.py: avatar room helper. Not run here."),
    "object.rbx_button_lc": ("REVIEW", "functions/dmy_lc_buttons.py: layered-clothing helper. Not run here."),
    "object.rbx_button_of": ("REVIEW", "functions/funct_others.py: miscellaneous helper. Not run here."),
    "object.button_hair": ("REVIEW", "functions/hair_buttons.py: hair helper. Not run here."),
    "object.button_bn": ("REVIEW", "functions/armature_buttons.py: armature helper. Not run here."),
    "object.rbx_attach_to_attachment": ("REVIEW", "functions/attach_parent.py: needs a selected accessory and a target. Not run here."),
    "object.rbx_attach_to_bone": ("REVIEW", "functions/attach_parent.py: needs a selected accessory and a bone. Not run here."),
    "object.rbx_attach_to_mesh": ("REVIEW", "functions/attach_parent.py: needs a selected accessory and a mesh. Not run here."),
    "object.rbx_lc_anim_v2": ("REVIEW", "func_import_v2/func_lc_animations.py: Spawn Rig. Not run here."),
    "object.rbx_lc_anim_v2_add_anim": ("REVIEW", "func_import_v2/func_lc_animations.py: needs a spawned rig. Not run here."),
    "object.rbx_lc_anim_v2_play": ("REVIEW", "func_import_v2/func_lc_animations.py: playback. Not run here."),
    "object.rbx_lc_anim_v2_stop": ("REVIEW", "func_import_v2/func_lc_animations.py: playback. Not run here."),
    "object.rbx_lc_anim_v2_speed": ("REVIEW", "func_import_v2/func_lc_animations.py: playback speed. Not run here."),
    "object.rbx_lc_anim_v2_delete": ("REVIEW", "func_import_v2/func_lc_animations.py: deletes a spawned rig. Not run here."),
    "rbx.generate_keyframes": ("REVIEW", "func_import_v2/rbx_build_keyframesequence.py: builds keyframes for an upload file. Offline by scan; the output is meant for upload, so never upload from it."),
    "rbx.check_animation_emote": ("REVIEW", "oauth/lib/check_animation_operator.py: lives in the sign-in package; may need a login. Not run here."),
    # --- GUI_ONLY: popups, folders, browser pages
    "object.rbx_terms_of_use": ("GUI_ONLY", "functions/menu_ui.py: opens the terms popup."),
    "object.rbx_adv_upload_info_popup": ("GUI_ONLY", "popup with upload instructions."),
    "object.rbx_import_discovery_info_popup": ("GUI_ONLY", "popup."),
    "object.rbx_import_discovery_options": ("GUI_ONLY", "options popover."),
    "wm.rbx_import_model_summary": ("GUI_ONLY", "summary popup."),
    "object.rbx_import_discovery_tick": ("GUI_ONLY", "checklist popover."),
    "object.rbx_import_reset": ("GUI_ONLY", "resets the discovery panel."),
    "object.rbx_open_tmp_folder": ("GUI_ONLY", "opens the add-on's tmp folder in Explorer."),
    "object.rbx_import_discovery_open_folder": ("GUI_ONLY", "opens a folder in Explorer."),
    "object.rbx_lc_anim_test_info_popup": ("GUI_ONLY", "popup."),
    "rbx.install_dependencies": ("NEVER", "installs Python packages in the background (pip). Never."),
    # --- NEVER: network, upload, sign-in, installs, updates, paid keys, outward actions
    "object.rbx_operators": ("NEVER", "functions/func_export.py: exp_fbx branches open a file dialog (INVOKE_DEFAULT) and export at global_scale 0.01; set_unit sets the scene to centimetres and scale 0.01, which the studio's metre rule forbids. Use bfs export targets for Roblox files."),
    "object.button_wear": ("NEVER", "functions/wear_r6_rig.py: downloads the R6 rig with requests.get (lines 273-310). Network. The owner's R6 is CHR-021 in library\\characters."),
    "object.url_handler": ("NEVER", "functions/url_handler.py: opens web pages in the browser (releases, Discord, donation and game-pass links)."),
    "object.rbx_import_discovery": ("NEVER", "func_import_v2/rbx_import_discovery.py: looks up Roblox items over the web (func_rbx_api.py). Network."),
    "object.rbx_import_discovery_download": ("NEVER", "downloads Roblox items over the web. Network, needs the owner's yes per file."),
    "object.rbx_import_user_avatar": ("NEVER", "imports a Roblox user's avatar over the web. Network."),
    "rbx.best_feature": ("NEVER", "a game that takes over the viewport; not a studio tool."),
    "rbx.best_feature_unlock": ("NEVER", "unlocks the same game; not a studio tool."),
    "rbx.event_loop": ("NEVER", "starts a background timer; not a studio tool."),
    "rbx.oauth2login": ("NEVER", "Roblox sign-in in the browser. Owner only."),
    "rbx.oauth2logout": ("NEVER", "Roblox sign-out. Owner only."),
    "rbx.oauth2_cancel_login": ("NEVER", "part of the Roblox sign-in. Owner only."),
    "rbx.upload": ("NEVER", "uploads to Roblox. Only with the owner's yes for that batch."),
    "rbx.upload_animation": ("NEVER", "uploads an animation to Roblox. Only with the owner's yes for that batch."),
    "rbx.copy_to_clipboard": ("NEVER", "copies upload data for the Roblox web page. Part of the upload flow."),
    "wm.install_update": ("NEVER", "downloads and installs an add-on update from GitHub."),
    "wm.update_aepbr": ("NEVER", "downloads and installs an update from GitHub."),
    "rbx.aifill_link": ("NEVER", "links the owner's OpenAI key."),
    "rbx.aifill_unlink": ("NEVER", "removes the owner's OpenAI key."),
    "rbx.aifill_generate": ("NEVER", "sends texture images to api.openai.com with the owner's key (costs money)."),
    "rbx.aifill_apply_anyway": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_cancel": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_clear_area": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_compare": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_info": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_load_result": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_make_space": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_open_temp": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_save": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_save_as": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_undo": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_use_selection": ("NEVER", "part of the paid AI texture fill."),
    "rbx.aifill_view": ("NEVER", "part of the paid AI texture fill."),
}

# Rule for the arguments of ALLOW operators: only these values may be passed (the rest is refused).
ALLOWED_ARGS = {
    "object.rbx_ugc_template": {"action": ("chain_1", "chain_2", "fur_sample")},
}


def verdict_for(idname: str):
    """(verdict, reason) for an operator idname. Unknown idnames are NOT_CLASSIFIED."""
    if idname in POLICY:
        verdict, reason = POLICY[idname]
        return verdict, reason
    return "NOT_CLASSIFIED", "not in the policy table: classify it in bfs/rbx_toolbox.py before any run"


def check_run(idname: str, args: dict, allow_review: bool = False):
    """(ok, reason). The only gate for `run`: a refusal names the rule."""
    verdict, reason = verdict_for(idname)
    if verdict == "NOT_CLASSIFIED":
        return False, f"refused: {idname} is not classified ({reason})"
    if verdict in ("NEVER", "GUI_ONLY"):
        return False, f"refused: {idname} is {verdict}: {reason}"
    if verdict == "REVIEW" and not allow_review:
        return False, f"refused: {idname} is REVIEW (offline by scan, never run here). Add --allow-review to run it, and say it is not verified."
    allowed = ALLOWED_ARGS.get(idname, {})
    for key, value in (args or {}).items():
        if key not in allowed and idname in ALLOWED_ARGS:
            return False, f"refused: argument '{key}' is not allowed for {idname}"
        if key in allowed and value not in allowed[key]:
            return False, f"refused: {idname} {key}={value!r} is not allowed (allowed: {', '.join(allowed[key])})"
    return True, f"{idname} is {verdict}: {reason}"


def scan_module(text: str) -> dict:
    """Count network and dialog patterns in one module's source. Static, regex-based, a lower bound only."""
    net = [m.group(0) for m in NETWORK_RE.finditer(text)]
    dialog = [m.group(0) for m in DIALOG_RE.finditer(text)]
    return {"network_hits": len(net), "network_terms": sorted(set(net)), "dialog_hits": len(dialog)}


def scan_addon(addon_dir) -> dict:
    """Scan every .py file of the add-on. Returns {relative path: scan_module(...)} for files with a hit."""
    root = Path(addon_dir)
    if not (root / "__init__.py").is_file():
        raise FileNotFoundError(f"no add-on at {root} (expected __init__.py there)")
    found = {}
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        if "dependencies_private" in rel or "__pycache__" in rel:
            continue  # vendored third-party client code, not the add-on's own calls
        info = scan_module(path.read_text(encoding="utf-8", errors="replace"))
        if info["network_hits"] or info["dialog_hits"]:
            found[rel] = info
    return found


def module_file_for(idname_module: str) -> str:
    """Map a probe's module name (e.g. functions.ugc_templates) to a path under the add-on."""
    return idname_module.replace(".", "/") + ".py"


def validate_probe(probe: dict, addon_dir=None) -> dict:
    """Coverage and cross-check of a probe report against the policy table.

    Returns {'unclassified': [...], 'allow_with_network': [...], 'counts': {...}}. Empty lists = pass.
    """
    unclassified, allow_bad, counts = [], [], {v: 0 for v in VERDICTS + ("NOT_CLASSIFIED",)}
    scan = scan_addon(addon_dir) if addon_dir else None
    for op in probe.get("operators", []):
        idname = op.get("idname") or ""
        verdict, _ = verdict_for(idname)
        counts[verdict] = counts.get(verdict, 0) + 1
        if verdict == "NOT_CLASSIFIED":
            unclassified.append(idname)
        if verdict == "ALLOW" and scan is not None:
            rel = module_file_for(op.get("module", "").split("RBX_Toolbox.", 1)[-1])
            hit = scan.get(rel)
            if hit and hit["network_hits"]:
                allow_bad.append({"idname": idname, "file": rel, "terms": hit["network_terms"]})
    return {"unclassified": sorted(unclassified), "allow_with_network": allow_bad, "counts": counts}


def _new_path(out, kind):
    """A new file under projects\\ or library\\ of the repo, never over an existing file."""
    if not out:
        raise SystemExit(f"{kind}: --out is required (a NEW path under projects\\)")
    return saveguard.prepare_write(out)


def _cmd_policy(_args):
    for idname in sorted(POLICY):
        verdict, reason = POLICY[idname]
        print(f"{verdict:9} {idname:42} {reason}")
    return 0


def _cmd_scan(args):
    found = scan_addon(args.addon_dir or ADDON_DEFAULT_PARENT / ADDON_NAME)
    print(json.dumps(found, indent=2, ensure_ascii=False))
    return 0


def _cmd_probe(args):
    from . import blender_run
    out = _new_path(args.out, "probe")
    result = blender_run.run(paths.repo_root() / "bfs" / "blender" / "rbx_toolbox_blender.py",
                             script_args=["--mode", "probe", "--out", str(out), "--addon-parent", str(args.addon_parent or ADDON_DEFAULT_PARENT)],
                             timeout=240)
    # The add-on prints its own tracebacks (blocked update check on its thread), so the exit code and the written
    # report decide, not the log's traceback marker.
    ran = result.returncode == 0 and not result.timed_out and out.is_file()
    print(json.dumps({"ok": ran, "log": result.log_path, "seconds": result.seconds, "out": str(out),
                      "log_has_traceback": result.script_error}, indent=2))
    return 0 if ran else 1


def _cmd_run(args):
    from . import blender_run
    try:
        op_args = json.loads(args.args or "{}")
    except json.JSONDecodeError as exc:
        print(f"refused: --args is not JSON ({exc})")
        return 2
    ok, reason = check_run(args.op, op_args, allow_review=args.allow_review)
    print(reason)
    if not ok:
        return 2
    out = _new_path(args.out, "run")
    report = _new_path(args.report, "run report") if args.report else None
    script_args = ["--mode", "run", "--op", args.op, "--args-json", json.dumps(op_args), "--out", str(out),
                   "--addon-parent", str(args.addon_parent or ADDON_DEFAULT_PARENT)]
    if report:
        script_args += ["--report", str(report)]
    result = blender_run.run(paths.repo_root() / "bfs" / "blender" / "rbx_toolbox_blender.py",
                             script_args=script_args, timeout=300)
    summary = {"log": result.log_path, "seconds": result.seconds, "out": str(out),
               "log_has_traceback": result.script_error}
    run_ok = False
    if report and report.is_file():
        summary["report"] = json.loads(report.read_text(encoding="utf-8"))
        run_ok = result.returncode == 0 and not result.timed_out and bool(summary["report"].get("passed"))
    summary["passed"] = run_ok
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if run_ok else 1


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m bfs.rbx_toolbox", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("policy")
    p = sub.add_parser("scan")
    p.add_argument("--addon-dir")
    p = sub.add_parser("probe")
    p.add_argument("--out")
    p.add_argument("--addon-parent")
    p = sub.add_parser("run")
    p.add_argument("--op", required=True)
    p.add_argument("--args")
    p.add_argument("--out")
    p.add_argument("--report")
    p.add_argument("--addon-parent")
    p.add_argument("--allow-review", action="store_true")
    args = parser.parse_args(argv)
    handler = {"policy": _cmd_policy, "scan": _cmd_scan, "probe": _cmd_probe, "run": _cmd_run}[args.cmd]
    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
