"""Character library, Python side: build a base character headless and write its vault card.

The Blender work is bfs/blender/build_character.py. This module picks the next free library name,
runs Blender with a timeout, reads the build report and writes the vault card (never over an
existing card).
"""

import json
from pathlib import Path

from . import blender_run, naming, paths, projects, rbxm

SCRIPT = Path(__file__).resolve().parent / "blender" / "build_character.py"
R15_SCRIPT = SCRIPT.with_name("build_r15.py")
HUMANOID_SCRIPT = SCRIPT.with_name("build_humanoid.py")
KINDS = {"blocky": "blocky-base", "r15": "r15-base", "stylized": "stylized-base", "roblox-r15": "roblox-r15",
         "humanoid": "humanoid-rigify"}

BUILT_WITH = {
    "blocky": "bmesh boxes, 1 unit = 1 m, 32 units of 0.05625 m (Minecraft-style proportions)",
    "r15": "bmesh boxes in studs at 0.28 m per stud, R15 joint layout (LowerTorso, UpperTorso, Head, arms and legs in three parts)",
    "stylized": "bmesh mannequin on a skeleton taken from Rigify's human metarig, standard bone names",
}


class CharacterError(Exception):
    pass


def next_target(kind: str):
    if kind not in KINDS:
        raise CharacterError(f"kind must be one of {', '.join(KINDS)}")
    number, version, name = naming.next_character(paths.characters_dir(), KINDS[kind])
    return number, version, paths.characters_dir() / name


def r15_card_text(report: dict) -> str:
    check = report.get("check", {})
    return (
        "---\n"
        "tags: [blender-studio, character, roblox-r15]\n"
        "type: working\n"
        "department: blender-studio\n"
        "status: building\n"
        "owner: vault owner\n"
        f"updated: {projects.today()}\n"
        "next_action: use it in a real shot and compare it with the character in Roblox Studio\n"
        "---\n"
        f"\n# {report['id']} Roblox R15 (measured from the installed Studio)\n\n"
        f"- height_m: {report['height_m']} (1 stud = 0.28 m)\n"
        f"- bones ({len(report['bones'])}): {', '.join(report['bones'])}\n"
        f"- measured from: {report['rig_source']}\n"
        f"- check: HipHeight in the file {check.get('hip_height_file')}, measured {check.get('hip_height_measured')}\n"
        "- geometry: boxes of the file's part sizes, a rounded head and our own eyes; no Roblox mesh or texture copied\n"
        "- licence: Roblox names and proportions belong to Roblox. For Roblox work, kept on this PC, not for sale or "
        "publishing as our own\n"
        f"- file: {report['file']}\n"
        f"- preview: {report.get('preview')}\n"
        f"- rest pose: arms straight down; walk action {report['walk_action']}; Blender {report['blender']}\n"
        "- not checked: an export back into Roblox Studio\n\n"
        "Part of [[Home]].\n"
    )


def humanoid_card_text(report: dict) -> str:
    return (
        "---\n"
        "tags: [blender-studio, character, humanoid, rigify]\n"
        "type: working\n"
        "department: blender-studio\n"
        "status: building\n"
        "owner: vault owner\n"
        f"updated: {projects.today()}\n"
        "next_action: open it in Blender and try the IK and finger controls, then say what the body should look like\n"
        "---\n"
        f"\n# {report['id']} open humanoid (Rigify)\n\n"
        f"- height_m: {report['height_m']}\n"
        f"- rig: {report['rig_source']}; {report['bones']} bones, {report['deform_bones']} of them move the skin\n"
        "- controls: IK and FK arms and legs, spine and chest, shoulders, every finger (Rigify's own)\n"
        f"- body: {report['triangles']} triangles, our own mesh with automatic weights; eyes and hair separate\n"
        "- face: brows, lids, moving eyes and mouth come from the face parts\n"
        "- licence: Rigify ships with Blender (open source); mesh built here; no third-party assets\n"
        f"- file: {report['file']}\n"
        f"- preview: {report.get('preview')}\n\n"
        "Part of [[Home]].\n"
    )


def card_text(report: dict) -> str:
    if report.get("kind") == "humanoid-rigify":
        return humanoid_card_text(report)
    if report.get("kind") == "roblox-r15":
        return r15_card_text(report)
    cid = report["id"]
    bones = ", ".join(report["bones"])
    approx = ""
    if report["kind"] == "r15":
        approx = ("\nThis is a Roblox-proportion approximation built here from boxes (1 stud = 0.28 m). "
                  "It is not a Roblox asset and was not taken from one.\n")
    rig = report.get("rig_source", "")
    return (
        "---\n"
        f"tags: [blender-studio, character, {report['kind']}]\n"
        "type: working\n"
        "department: blender-studio\n"
        "status: built, not yet checked in a real scene\n"
        "owner: vault owner\n"
        f"updated: {projects.today()}\n"
        "next_action: use it in a real shot and note what is missing\n"
        "---\n"
        f"\n# {cid} {report['slug']}\n"
        f"{approx}\n"
        f"- height_m: {report['height_m']}\n"
        f"- triangles: {report['triangles']}\n"
        f"- bones ({len(report['bones'])}): {bones}\n"
        "- licence: self-made, procedural, no third-party assets\n"
        f"- file: {report['file']}\n"
        f"- preview: {report.get('preview')}\n"
        f"- built with: {BUILT_WITH[report['kind']]}; skeleton: {rig}; Blender {report['blender']}\n"
        "- animation: A-pose rest, procedural walk cycle (24 fps, 48 frames, action "
        f"{report['walk_action']})\n"
        "- status: built, not yet checked in a real scene\n\n"
        "Part of [[Home]].\n"
    )


def write_card(report: dict) -> dict:
    note = paths.vault_twin() / "Characters" / f"{report['id']}.md"
    state = projects.write_note(note, card_text(report))
    return {"note": str(note), "note_state": state}


JAW_STYLES = ("hinged", "rear", "strip")


def build(kind: str, timeout: int = 300, card: bool = True, jaw_style: str = None, face_rig: bool = False) -> dict:
    """Build the next version of a base character. `jaw_style` (blocky and r15 only) is 'strip' (blocky only: one
    head block with a mouth strip on its face, no jaw block; the script's default for blocky), 'hinged' (the default
    for r15) or 'rear' (the v001 hinge); None leaves the choice to the script.

    `face_rig` (blocky only) adds the eye and lid bones and blocks of bfs/face.py: eyes that can look around and lids that blink."""
    if face_rig and kind != "blocky":
        raise CharacterError("face_rig is for the blocky base only")
    if jaw_style == "strip" and kind != "blocky":
        raise CharacterError("jaw_style 'strip' is for the blocky base only")
    if jaw_style is not None and jaw_style not in JAW_STYLES:
        raise CharacterError(f"jaw_style must be one of {', '.join(JAW_STYLES)}")
    if kind == "humanoid" and jaw_style:
        raise CharacterError("the open humanoid has no jaw bone; its mouth is a face part")
    if kind == "roblox-r15":
        if jaw_style:
            raise CharacterError("the Roblox R15 has no jaw")
        if not rbxm.MEASURED.is_file():
            raise CharacterError("no measurements yet: run `python -m bfs.rbxm extract` first")
    number, version, out = next_target(kind)
    preview = paths.previews_dir() / (out.stem + ".png")
    report_path = paths.logs_dir() / f"{out.stem}.report.json"
    args = ["--out", out, "--preview", preview, "--report", report_path]
    own_script = {"roblox-r15": R15_SCRIPT, "humanoid": HUMANOID_SCRIPT}.get(kind)
    if own_script is None:
        args = ["--kind", kind] + args
    if jaw_style:
        args += ["--jaw-style", jaw_style]
    if face_rig:
        args += ["--face-rig"]
    result = blender_run.run(own_script or SCRIPT, args, timeout=timeout)
    if not result.ok:
        tail = blender_run.log_tail(result.log_path)
        why = "timed out" if result.timed_out else f"exit code {result.returncode}"
        raise CharacterError(f"Blender build of {kind} failed ({why}); log {result.log_path}\n{tail}")
    if not report_path.is_file():
        raise CharacterError(f"Blender finished but wrote no report; log {result.log_path}")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    info = {"report": report, "log": result.log_path, "seconds": result.seconds}
    if card:
        info["card"] = write_card(report)
    return info


def latest_file(character: str) -> Path:
    """Newest library file for 'CHR-003' or a slug like 'stylized-base'."""
    folder = paths.characters_dir()
    best = None
    if folder.is_dir():
        for entry in folder.iterdir():
            m = naming.CHARACTER_FILE_RE.match(entry.name)
            if not m or m.group("ext") != "blend":
                continue
            ident = f"CHR-{m.group('number')}"
            if character in (ident, m.group("slug")):
                key = int(m.group("version"))
                if best is None or key > best[0]:
                    best = (key, entry)
    if not best:
        raise CharacterError(f"no library file for {character!r} in {folder}")
    return best[1]
