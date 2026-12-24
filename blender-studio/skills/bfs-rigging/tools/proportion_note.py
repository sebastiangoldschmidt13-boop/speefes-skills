"""Write the vault note of joint distances and a front-view chart from the proportion presets, so both stay in step.

    python skills\\bfs-rigging\\tools\\proportion_note.py --height 1.8 --note <vault note.md> --svg <chart.svg>
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bfs import proportions as pr  # noqa: E402

PRESETS = [("human-adult", "Human adult"), ("minecraft-blocky", "Minecraft blocky"), ("r15-approx", "R15 approximation"),
           ("stylised-mannequin", "Stylised mannequin")]
JOINT_NAMES = {"spine": "spine", "chest": "chest", "neck": "neck", "head": "head (skull base)",
               "shoulder.L": "collar joint", "upper_arm.L": "shoulder", "forearm.L": "elbow", "hand.L": "wrist",
               "thigh.L": "hip joint", "shin.L": "knee", "foot.L": "ankle"}
SEGMENT_NAMES = {"upper_arm": "upper arm", "forearm": "forearm", "hand": "hand", "thigh": "thigh", "shin": "shin",
                 "foot": "foot bone"}


def load(pid):
    return pr.load_preset(ROOT / "data" / "proportions" / f"{pid}.json")


def note_text(height):
    lines = ["---", "tags:", "  - blender-studio", "  - framework", "  - proportions", "  - rig", "  - 2026-11-29",
             "type: rule", "department: blender-studio", "status: building", "owner: vault owner",
             "updated: 2026-11-29",
             "next_action: Owner checks the distances on one of their own models with the measure tool.", "---", "",
             "# Proportions: how far every joint sits from the main joint", "",
             "The main joint is the hips. Every distance below is for a character **%g m** tall; the presets store them as "
             "shares of the height, so any size works. Left side shown; the right side mirrors it. The back/front offset is "
             "0 for every joint in these presets." % height, "",
             "## Measure or build on any model", "",
             "- Measure a rig: `python -m bfs blender run bfs\\blender\\rig_proportions.py -- measure --blend <file> "
             "--map standard|mixamo|roblox-r15 --preset <id> --report <json under projects>`. It reads the rest pose, "
             "reports each joint's offset from the hips, segment lengths, the height, the floor and unapplied scales, and "
             "each difference from the preset. It reports; it does not fail a model.",
             "- Build a guide skeleton: `... rig_proportions.py -- guide --preset <id> --height <m> --out "
             "projects\\<...>\\guide.blend`. Overlay it on your model and move your joints to it.",
             "- Bone names: only through a map file in `data\\proportions\\bone-maps` (standard, mixamo, roblox-r15). "
             "Names are never guessed.", ""]
    for pid, title in PRESETS:
        preset = load(pid)
        rows = pr.distance_table(preset, height)
        lines += ["## %s (`%s`)" % (title, pid), "", "| Joint | Out to the side (cm) | Up from the hips (cm) | Straight distance (cm) |",
                  "|---|---|---|---|"]
        for r in rows:
            lines.append("| %s | %g | %g | %g |" % (JOINT_NAMES[r["joint"]], r["left_cm"], r["up_cm"], r["distance_cm"]))
        lines += ["", "Hips above the floor: %g cm. Segment lengths: %s." % (
            round(preset["hip_height"] * height * 100, 1),
            ", ".join("%s %g cm" % (SEGMENT_NAMES[k], round(v * height * 100, 1)) for k, v in preset["segments"].items())), ""]
    lines += ["Elbow, wrist, knee and ankle places depend on the pose: these rows show an A-pose (arms 45 degrees from "
              "straight down) and straight legs.", "",
              "## Where the numbers come from", "",
              "- Minecraft blocky, R15 approximation and the mannequin: measured from our own library characters at rest.",
              "- Human adult: segment lengths read from a published table (Muhajir Ab. Rahim et al., 2007): upper arm "
              "0.186, forearm 0.146, hand 0.108, thigh 0.245, shin 0.246, ankle height 0.039, trunk 0.288, neck 0.052, "
              "head 0.13 of the height. Hip joint half-width from a robotics thesis (0.236 of leg height). Shoulder "
              "half-width 0.1295: the value was seen but its label was not confirmed in text. The trunk split, the collar "
              "joint and the foot bone are house choices. The sources are listed in the preset file.", "",
              "Part of [[06-Projects/Blender-Studio/_index|Blender Studio]] and [[Home]].", ""]
    return "\n".join(lines)


def svg_text(height):
    panel_w, panel_h, scale = 400, 460, 150.0 / height * 1.7
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
           'font-family="Segoe UI, sans-serif">'
           % (panel_w * len(PRESETS), panel_h + 20, panel_w * len(PRESETS), panel_h + 20),
           '<rect width="100%" height="100%" fill="#15171c"/>']
    floor = panel_h - 30
    for i, (pid, title) in enumerate(PRESETS):
        preset = load(pid)
        bones = pr.layout(preset, height)
        cx = panel_w * i + panel_w / 2
        pt = lambda p: (cx + p[0] * scale, floor - p[2] * scale)
        out.append('<text x="%d" y="22" fill="#e8e8ea" font-size="15" text-anchor="middle">%s, %g m</text>' % (cx, title, height))
        out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#3a3f4a"/>' % (cx - 150, floor, cx + 150, floor))
        for name, b in bones.items():                     # thin links from each joint to its parent's start
            if name == "root" or b["parent"] in (None, "root"):
                continue
            (x1, y1), (x2, y2) = pt(bones[b["parent"]]["head"]), pt(b["head"])
            out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#56627a" stroke-width="1" stroke-dasharray="3 3"/>' % (x1, y1, x2, y2))
        for name, b in bones.items():
            if name == "root":
                continue
            (x1, y1), (x2, y2) = pt(b["head"]), pt(b["tail"])
            out.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" stroke="#8fb4ff" stroke-width="3" stroke-linecap="round"/>' % (x1, y1, x2, y2))
        hips = bones["hips"]["head"]
        for name in ("upper_arm.L", "forearm.L", "hand.L", "thigh.L", "shin.L", "foot.L", "head"):
            p = bones[name]["head"]
            x, y = pt(p)
            d = sum((a - b) ** 2 for a, b in zip(p, hips)) ** 0.5 * 100
            out.append('<circle cx="%.1f" cy="%.1f" r="3.5" fill="#ffcf6b"/>' % (x, y))
            out.append('<text x="%.1f" y="%.1f" fill="#ffcf6b" font-size="11">%.0f</text>' % (x + 6, y - 4, d))
        hx, hy = pt(hips)
        out.append('<circle cx="%.1f" cy="%.1f" r="6" fill="#ff6b6b"/>' % (hx, hy))
    out.append('<text x="12" y="%d" fill="#9aa0ac" font-size="12">Red: main joint (hips). Yellow numbers: straight distance from the hips in cm. Right side mirrors left.</text>' % (panel_h + 12))
    out.append("</svg>")
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--height", type=float, default=1.8)
    p.add_argument("--note")
    p.add_argument("--svg")
    a = p.parse_args(argv)
    if a.note:
        Path(a.note).write_text(note_text(a.height), encoding="utf-8")
        print("wrote", a.note)
    if a.svg:
        out = Path(a.svg)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(svg_text(a.height), encoding="utf-8")
        print("wrote", a.svg)


if __name__ == "__main__":
    main()
