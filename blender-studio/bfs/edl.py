"""Edit decision lists: build one from a bake's shots or a video's detected cuts, retime it to the reference's cuts, and cut an mp4 by it.

An EDL here is frames at one fps (24), half-open [in, out):
  {"schema": "bs.edl.v1", "fps": 24, "total": N, "title": ..., "events": [
     {"n": 1, "name": "shot_01", "src_in": a, "src_out": b, "rec_in": c, "rec_out": d}, ...]}
src_* are frames of the SOURCE picture (the remake's rendered frames or video), rec_* are frames of the cut that is assembled.
Events are contiguous (rec_out of one is rec_in of the next, rec_in of the first is 0) and never empty.

  python -m bfs.edl from-bake <bake dir> --out base            base.json + base.edl (CMX3600) + base.sh (ffmpeg)
  python -m bfs.edl from-video <video|frames dir> --out base   the same from the detected cuts
  python -m bfs.edl retime <bake dir> --ref <video|cuts.json> [--tol 6] [--out patch.json]
      move the bake's shot starts onto the reference's cuts when one is within tol frames: a PATCH LIST of t0/t1/f0/f1
      changes (no spec is edited) and the retimed EDL.
  python -m bfs.edl assemble <edl.json> --src <frames dir|video> --out cut.mp4 [--audio ref.mp4] [--range FROM TO]
      a shot whose new length is shorter is trimmed at its end, longer is held on its last frame (start-aligned, so the
      animation keeps its own pace); the reference audio is optional, laid on the cut from 0 and kept local.
      The output's frame count is checked against the EDL total.
"""
import argparse
import json
import subprocess
from pathlib import Path

import numpy as np

from bfs.vidframes import _ff, _low_priority

SCHEMA = "bs.edl.v1"
TC_OFFSET_S = 3600          # CMX record timecode starts at 01:00:00:00


def make(events, fps=24, title="edl"):
    """Normalise a list of {name, src_in, src_out, rec_in, rec_out} into a checked EDL dict."""
    ev = []
    for i, e in enumerate(events, 1):
        ev.append({"n": i, "name": e.get("name", f"shot_{i:02d}"), "src_in": int(e["src_in"]), "src_out": int(e["src_out"]),
                   "rec_in": int(e["rec_in"]), "rec_out": int(e["rec_out"])})
    edl = {"schema": SCHEMA, "fps": fps, "title": title, "total": ev[-1]["rec_out"] if ev else 0, "events": ev}
    problems = validate(edl)
    if problems:
        raise ValueError("bad EDL: " + "; ".join(problems))
    return edl


def validate(edl):
    out, prev = [], 0
    for e in edl["events"]:
        if e["rec_out"] <= e["rec_in"]:
            out.append(f"event {e['n']} is empty or backwards")
        if e["src_out"] <= e["src_in"]:
            out.append(f"event {e['n']} has no source frames")
        if e["rec_in"] != prev:
            out.append(f"event {e['n']} starts at {e['rec_in']}, the last one ended at {prev}")
        prev = e["rec_out"]
    if edl["events"] and edl["total"] != prev:
        out.append("total does not match the last event")
    return out


def from_cuts(cuts, total, fps=24, title="cuts"):
    """EDL of the shots between the cut frames (24 fps frame numbers; the first shot starts at 0)."""
    b = [0] + sorted(c for c in set(cuts) if 0 < c < total) + [total]
    return make([{"src_in": a, "src_out": c, "rec_in": a, "rec_out": c} for a, c in zip(b, b[1:])], fps, title)


def from_bake(bake_dir, title=None):
    meta = json.loads(Path(Path(bake_dir) / "bake.json").read_text(encoding="utf-8"))
    shots = meta["shots"]
    total = meta["frames"]
    starts = [s["f0"] for s in shots]
    ends = starts[1:] + [total]
    ev = [{"name": f"shot_{s['n']:02d}", "src_in": a, "src_out": b, "rec_in": a, "rec_out": b} for s, a, b in zip(shots, starts, ends)]
    return make(ev, int(meta.get("fps", 24)), title or Path(bake_dir).name)


def slice_edl(edl, a, b):
    """The part of an EDL between rec frames [a, b), restarted at 0. Playback is start-aligned, so the frames an event already used
    before a are skipped in its source range. edl["audio_start_f"] remembers a so a reference audio track lines up."""
    ev = []
    for e in edl["events"]:
        lo, hi = max(e["rec_in"], a), min(e["rec_out"], b)
        if hi <= lo:
            continue
        skip = lo - e["rec_in"]
        ev.append({"name": e["name"], "src_in": min(e["src_in"] + skip, e["src_out"] - 1), "src_out": e["src_out"],
                   "rec_in": lo - a, "rec_out": hi - a})
    out = make(ev, edl["fps"], f"{edl['title']}_{a}_{b}")
    out["audio_start_f"] = a
    return out


# ------------------------------------------------------------------ CMX3600

def tc(frame, fps=24, offset_s=0):
    f = int(frame) + int(offset_s * fps)
    return f"{f // (fps * 3600):02d}:{(f // (fps * 60)) % 60:02d}:{(f // fps) % 60:02d}:{f % fps:02d}"


def tc_frames(text, fps=24):
    h, m, s, f = (int(x) for x in text.split(":"))
    return ((h * 60 + m) * 60 + s) * fps + f


def to_cmx(edl):
    fps = edl["fps"]
    lines = [f"TITLE: {edl['title']}", "FCM: NON-DROP FRAME", ""]
    for e in edl["events"]:
        lines.append(f"{e['n']:03d}  AX        V     C        {tc(e['src_in'], fps)} {tc(e['src_out'], fps)} "
                     f"{tc(e['rec_in'], fps, TC_OFFSET_S)} {tc(e['rec_out'], fps, TC_OFFSET_S)}")
        lines.append(f"* FROM CLIP NAME: {e['name']}")
    return "\n".join(lines) + "\n"


def from_cmx(text, fps=24):
    """Parse the CMX3600 text this module writes (cut events only) back into an EDL dict."""
    import re
    pat = re.compile(r"^\d{3}\s+.*?(\d\d:\d\d:\d\d:\d\d)\s+(\d\d:\d\d:\d\d:\d\d)\s+(\d\d:\d\d:\d\d:\d\d)\s+(\d\d:\d\d:\d\d:\d\d)\s*$")
    title, ev, pending = "edl", [], None
    for ln in text.splitlines():
        m = pat.match(ln)
        if ln.startswith("TITLE:"):
            title = ln.split(":", 1)[1].strip()
        elif m:
            t = m.groups()
            pending = {"src_in": tc_frames(t[0], fps), "src_out": tc_frames(t[1], fps),
                       "rec_in": tc_frames(t[2], fps) - TC_OFFSET_S * fps, "rec_out": tc_frames(t[3], fps) - TC_OFFSET_S * fps}
            ev.append(pending)
        elif ln.startswith("* FROM CLIP NAME:") and pending is not None:
            pending["name"] = ln.split(":", 1)[1].strip()
    return make(ev, fps, title)


# ------------------------------------------------------------------ ffmpeg

def filter_graph(edl):
    """filter_complex text: trim each event from input 0, hold or trim to the record length, concat."""
    parts = []
    for i, e in enumerate(edl["events"]):
        src_len, rec_len = e["src_out"] - e["src_in"], e["rec_out"] - e["rec_in"]
        use = min(src_len, rec_len)
        f = f"[0:v]trim=start_frame={e['src_in']}:end_frame={e['src_in'] + use},setpts=PTS-STARTPTS"
        if rec_len > use:
            f += f",tpad=stop_mode=clone:stop={rec_len - use}"
        parts.append(f"{f}[v{i}]")
    n = len(edl["events"])
    parts.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]")
    return ";\n".join(parts)


def command(edl, src, out, audio=None, graph_file=None, crf=14):
    """The ffmpeg argument list for an assembly. src is a frames dir (frame_%05d.jpg) or a video; the graph goes in graph_file."""
    src = Path(src)
    fps = edl["fps"]
    cmd = [_ff("ffmpeg"), "-v", "error", "-y", "-threads", "2"]
    cmd += (["-framerate", str(fps), "-start_number", "0", "-i", str(src / "frame_%05d.jpg")] if src.is_dir() else ["-i", str(src)])
    if audio:
        cmd += ["-ss", f"{edl.get('audio_start_f', 0) / fps:.4f}", "-t", f"{edl['total'] / fps:.4f}", "-i", str(audio)]
    cmd += ["-/filter_complex", str(graph_file), "-map", "[v]"]
    if audio:
        cmd += ["-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", str(fps), str(out)]
    return cmd


def script_text(edl, src, out, audio=None):
    """A bash script that writes the graph and runs ffmpeg (so the cut can be re-made without this module)."""
    g = filter_graph(edl).replace("'", "'\\''")
    cmd = command(edl, src, out, audio, graph_file="$G")
    quoted = " ".join(f'"{c}"' if c != "$G" else '"$G"' for c in cmd)
    return f"#!/bin/bash\n# generated by bfs.edl; local use only (the reference audio and frames are not for sharing)\nG=\"$(mktemp)\"\ncat > \"$G\" <<'EOF'\n{filter_graph(edl)}\nEOF\n{quoted}\nrm -f \"$G\"\n"


def count_frames(path):
    r = subprocess.run([_ff("ffprobe"), "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return int(r.stdout.strip().split()[0])
    except (ValueError, IndexError):
        return None


def assemble(edl, src, out, audio=None, crf=14, tmpdir=None):
    import tempfile
    graph = Path(tempfile.mkdtemp(prefix="bfs_edl_")) / "graph.txt"
    graph.write_text(filter_graph(edl), encoding="utf-8")
    cmd = command(edl, src, out, audio, graph_file=graph, crf=crf)
    r = subprocess.run(cmd, capture_output=True, text=True, **_low_priority())
    try:
        graph.unlink()
        graph.parent.rmdir()
    except OSError:
        pass
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + r.stderr[-600:])
    n = count_frames(out)
    return {"out": str(out), "frames": n, "expected": edl["total"], "ok": n == edl["total"]}


# ------------------------------------------------------------------ retime

def retime(bake_dir, ref_cuts, tol=6, min_len=4, min_shift=2, score=None, margin=0.15):
    """Move bake shot starts onto reference cuts. Returns (patches, edl).
    Only a start that has a reference cut within tol frames moves (the nearest one, each cut used once); boundaries stay in order
    and no shot gets shorter than min_len frames. With a score function (cut score of the reference around a 24 fps frame) a start moves only when the reference
    shows a clearly better cut there (margin 0.15): on the WVM reference this keeps 4 right moves of 9 candidate ones. A start within min_shift (2) frames of its cut is left alone: a one-frame difference is
    the 60 to 24 fps rounding. patches = [{shot, field, from, to}] for t0 and f0 of the moved shot and t1 and
    f1 of the shot before it, so a spec patch can apply them as they are."""
    meta = json.loads(Path(Path(bake_dir) / "bake.json").read_text(encoding="utf-8"))
    fps = meta.get("fps", 24)
    shots = meta["shots"]
    total = meta["frames"]
    starts = [s["f0"] for s in shots]
    new = list(starts)
    used = set()
    refs = sorted(set(int(c) for c in ref_cuts))
    for i in range(1, len(starts)):
        cand = [(abs(c - starts[i]), c) for c in refs if abs(c - starts[i]) <= tol and c not in used]
        if not cand:
            continue
        c = min(cand)[1]
        if score is not None and score(c) - score(starts[i]) < margin:
            continue                            # the picture shows no better cut at the reference frame than at the bake's own start
        if abs(c - starts[i]) < min_shift:      # a frame of difference is the 60 -> 24 fps rounding, not a timing error
            used.add(c)
            continue
        lo = new[i - 1] + min_len
        hi = (starts[i + 1] if i + 1 < len(starts) else total) - min_len
        if lo <= c <= hi:
            new[i] = c
            used.add(c)
    patches = []
    for i in range(1, len(starts)):
        if new[i] != starts[i]:
            a, b = shots[i], shots[i - 1]
            patches += [{"shot": a["n"], "field": "f0", "from": starts[i], "to": new[i]},
                        {"shot": a["n"], "field": "t0", "from": a["t0"], "to": round(new[i] / fps, 3)},
                        {"shot": b["n"], "field": "f1", "from": b["f1"], "to": new[i]},
                        {"shot": b["n"], "field": "t1", "from": b["t1"], "to": round(new[i] / fps, 3)}]
    ends = starts[1:] + [total]
    new_ends = new[1:] + [total]
    ev = [{"name": f"shot_{s['n']:02d}", "src_in": a, "src_out": b, "rec_in": na, "rec_out": nb}
          for s, a, b, na, nb in zip(shots, starts, ends, new, new_ends)]
    return patches, make(ev, int(fps), Path(bake_dir).name + "_retimed")


def ref_cut_list(ref):
    """(cuts as 24 fps frames, score function or None) from a cuts json ([..] or {"cuts": [..]}) or detected from a video."""
    p = Path(ref)
    if p.suffix == ".json":
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return list(d["cuts"] if isinstance(d, dict) else d), None
    from bfs import cutcheck
    from bfs.vidframes import Track, native
    T = Track(p)
    sc = cutcheck.cut_scores(T)

    def score(f):
        n = native(f, T.fps)
        return float(sc[max(0, n - 3):n + 4].max()) if len(sc[max(0, n - 3):n + 4]) else 0.0
    return cutcheck.detect(T), score


# ------------------------------------------------------------------ CLI

def write_all(edl, base, src=None, audio=None):
    base = Path(base)
    base.parent.mkdir(parents=True, exist_ok=True)
    base.with_suffix(".json").write_text(json.dumps(edl, indent=1), encoding="utf-8")
    base.with_suffix(".edl").write_text(to_cmx(edl), encoding="utf-8")
    base.with_suffix(".sh").write_text(script_text(edl, src or "SOURCE_FRAMES_DIR", base.with_suffix(".mp4"), audio), encoding="utf-8")
    return [str(base.with_suffix(x)) for x in (".json", ".edl", ".sh")]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("from-bake")
    p.add_argument("bake")
    p.add_argument("--out", required=True)
    p.add_argument("--src")
    p = sub.add_parser("from-video")
    p.add_argument("video")
    p.add_argument("--out", required=True)
    p = sub.add_parser("retime")
    p.add_argument("bake")
    p.add_argument("--ref", required=True)
    p.add_argument("--tol", type=int, default=6)
    p.add_argument("--min-shift", type=int, default=2)
    p.add_argument("--out", required=True)
    p.add_argument("--src")
    p = sub.add_parser("assemble")
    p.add_argument("edl")
    p.add_argument("--src", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--audio")
    p.add_argument("--range", nargs=2, type=int, metavar=("FROM", "TO"), help="only rec frames [FROM, TO)")
    a = ap.parse_args(argv)
    if a.mode == "from-bake":
        edl = from_bake(a.bake)
        print("[edl]", len(edl["events"]), "events,", edl["total"], "frames ->", write_all(edl, a.out, a.src))
    elif a.mode == "from-video":
        from bfs import cutcheck
        from bfs.vidframes import Track
        T = Track(a.video)
        edl = from_cuts(cutcheck.detect(T), T.n24, 24, Path(a.video).stem)
        print("[edl]", len(edl["events"]), "events,", edl["total"], "frames ->", write_all(edl, a.out))
    elif a.mode == "retime":
        cuts, score = ref_cut_list(a.ref)
        patches, edl = retime(a.bake, cuts, a.tol, min_shift=a.min_shift, score=score)
        out = Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"schema": "bs.retime.v1", "bake": str(a.bake), "tol": a.tol, "patches": patches,
                                   "moved_shots": sorted({p["shot"] for p in patches if p["field"] == "f0"})}, indent=1), encoding="utf-8")
        moved = [e for e in edl["events"] if e["rec_in"] != e["src_in"]]
        print(f"[edl] {len(moved)} shot starts moved, {len(patches)} field changes -> {out}")
        print("  ", write_all(edl, out.with_name(out.stem + "_edl"), a.src))
    else:
        with open(a.edl, encoding="utf-8") as fh:
            edl = json.load(fh)
        if a.range:
            edl = slice_edl(edl, *a.range)
        r = assemble(edl, a.src, a.out, a.audio)
        print("[edl]", r)
    return 0


if __name__ == "__main__":
    main()
