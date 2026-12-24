"""The gate before anything is shown: every guardrail runs, and the report lists what passed, failed, was accepted and
was not run. Nothing is called finished while something failed or was not run.

    python -m bfs.showgate check --reel <reel.json> --video renders\\<film>.mp4 --out renders\\_checks\\<new folder>
           [--reference <video>] [--cuts 1,20,..] [--cast rival,patient] [--accepted <json>] [--takes-from <folder>]
           [--skip takes]
    python -m bfs.showgate summary --report <folder>\\gate.json

Runs: the reel covers every frame and all final frames exist; the standards gate on every take (body, objects, joints,
material rules; a segment's "hand", "floor", "layout", "angles" fields are passed on); the standards gate on the film
(review, sound, look against the reference); the cast checks (parity, faces differ, hair); the material tool rules.
--takes-from reuses standard reports already made (named <take stem>.json) instead of running them again. The
standards reports are kept in projects\\_gates\\<name of --out>. What cannot
be judged by tools (taste, whether it reads as high end, what the sound is like to hear) is listed for the owner.
"""

import argparse
import json
import sys
from pathlib import Path

from . import paths, reel as reels, saveguard, standard

OWNER_EYES = ("Does it look good and high end to you?", "Do the characters feel like your world?",
              "Does the sound feel right? (nobody has listened to it)", "May anything be published? (never without your yes)")


class GateError(ValueError):
    pass


def row(name, status, why=()) -> dict:
    return {"check": name, "status": status, "why": [str(w)[:300] for w in why][:12]}


def from_standard(name, report) -> dict:
    fails = [f"{r['id']}: {r['why'][0]}" for r in report["rules"] if r["status"] == standard.FAIL and r["why"]]
    unrun = [r["id"] for r in report["rules"] if r["status"] == standard.NOT_RUN]
    accepted = [f"{r['id']}: {a['reason']} ({a['by']})" for r in report["rules"] for a in r.get("accepted", [])]
    status = "fail" if report[standard.FAIL] else "passed what ran"
    return {**row(name, status, fails), "not_run": unrun, "accepted": accepted}


def reel_check(path, preset="final") -> dict:
    try:
        reel = reels.load(path)
        facts = reels.facts(reel, preset)
    except (reels.ReelError, OSError, ValueError, KeyError) as exc:
        return row("reel", "fail", [exc])
    missing = [f"{s.get('take')}: {len(s['missing'])} frames missing" for s in facts if s["missing"]]
    return row("reel", "fail" if missing else "pass", missing)


def take_rows(reel, folder, reuse=None, accepted=None, call=standard.tool, log=print) -> list:
    out, done = [], set()
    for s in reel["segments"]:
        take = s.get("take")
        if not take or take in done:
            continue
        done.add(take)
        stem = Path(take).stem
        kept = Path(reuse) / f"{stem}.json" if reuse else None
        report_path = kept if kept and kept.is_file() else folder / f"{stem}.json"
        if not report_path.is_file():
            command = ["bfs.standard", "check", "--take", take, "--out", str(report_path)]
            for key in ("hand", "floor", "layout", "angles"):
                if s.get(key) is not None:
                    command += [f"--{key}", str(s[key])]
            if accepted:
                command += ["--accepted", str(accepted)]
            log(f"standards: {stem}")
            try:
                code, _, err = call(command, timeout=3600)
            except Exception as exc:                       # a tool that hangs or crashes is "not run"
                out.append(row(stem, "not run", [exc]))
                continue
        if not report_path.is_file():
            out.append(row(stem, "not run", [err.strip()[-300:] or f"exit {code}"]))
            continue
        out.append(from_standard(stem, json.loads(report_path.read_text(encoding="utf-8"))))
    return out


def tool_row(name, command, call=standard.tool) -> dict:
    """A check that answers 0 pass, 1 fail, anything else not run."""
    try:
        code, text, err = call(command, timeout=3600)
    except Exception as exc:
        return row(name, "not run", [exc])
    if code == 0:
        return row(name, "pass")
    lines = [x for x in (text + "\n" + err).splitlines() if x.strip()]
    return row(name, "fail" if code == 1 else "not run", lines[-8:])


def decide(rows) -> dict:
    failed = [r["check"] for r in rows if r["status"] == "fail"]
    unrun = sorted({r["check"] for r in rows if r["status"] == "not run"}
                   | {f"{r['check']}: {x}" for r in rows for x in r.get("not_run", [])})
    accepted = [f"{r['check']}: {x}" for r in rows for x in r.get("accepted", [])]
    if failed:
        verdict = "not finished: checks failed"
    elif unrun:
        verdict = "not finished: some checks were not run"
    else:
        verdict = "finished by the tools" + (", with accepted differences" if accepted else "")
    return {"verdict": verdict, "failed": failed, "not_run": unrun, "accepted": accepted, "owner": list(OWNER_EYES),
            "rows": rows}


def summary(report) -> str:
    lines = [f"Verdict: {report['verdict']}", f"Failed ({len(report['failed'])}):"]
    for r in report["rows"]:
        if r["status"] == "fail":
            lines.append(f"  {r['check']}: " + ("; ".join(r["why"][:3]) or "see its report"))
    lines.append(f"Not run ({len(report['not_run'])}): " + ", ".join(report["not_run"][:20]))
    lines.append(f"Accepted differences ({len(report['accepted'])}):")
    lines += [f"  {a}" for a in report["accepted"]]
    lines.append("For you to judge:")
    lines += [f"  {q}" for q in report["owner"]]
    return "\n".join(lines)


def check(opts, log=print, call=standard.tool) -> dict:
    folder = Path(opts["out"]).resolve()
    if (paths.repo_root() / "renders").resolve() not in folder.parents or folder.exists():
        raise GateError("--out is a new folder under renders\\")
    reel = reels.load(opts["reel"])
    reports = paths.repo_root() / "projects" / "_gates" / folder.name       # bfs.standard writes only under projects
    if reports.exists():
        raise GateError(f"{reports} exists: choose a new --out name")
    folder.mkdir(parents=True)
    reports.mkdir(parents=True)
    rows = [reel_check(opts["reel"])]
    if "takes" in (opts.get("skip") or ""):
        rows.append(row("takes", "not run", ["skipped on request"]))
    else:
        rows += take_rows(reel, reports, opts.get("takes_from"), opts.get("accepted"), call, log)
    if opts.get("video"):
        film = reports / "film_standard.json"
        command = ["bfs.standard", "check", "--video", opts["video"], "--out", str(film)]
        for key in ("reference", "cuts", "accepted"):
            if opts.get(key):
                command += [f"--{key}", opts[key]]
        log("standards: the film")
        try:
            call(command, timeout=3600)
            report = json.loads(film.read_text(encoding="utf-8"))
            report["rules"] = [r for r in report["rules"] if r["id"] in ("video-clean", "cut-rhythm", "sound", "look-matches",
                                                                         "style-consistent", "matter-tools")]
            report[standard.FAIL] = sum(r["status"] == standard.FAIL for r in report["rules"])
            rows.append(from_standard("film", report))
        except Exception as exc:
            rows.append(row("film", "not run", [exc]))
    else:
        rows.append(row("film", "not run", ["no --video"]))
    if opts.get("cast"):
        who = [w.strip() for w in opts["cast"].split(",") if w.strip()]
        log("cast checks")
        rows.append(tool_row("cast-parity", ["bfs.cast", "check", *who], call))
        rows.append(tool_row("faces-differ", ["bfs.facegeo", "check", *who, "--out", str(folder / "faces")], call))
        rows.append(tool_row("hair", ["bfs.hairstyle", "check", *who], call))
    else:
        rows.append(row("cast", "not run", ["no --cast"]))
    rows.append(tool_row("material-rules", ["bfs.matter", "check"], call))
    report = decide(rows)
    (folder / "gate.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    (folder / "gate.txt").write_text(summary(report) + "\n", encoding="utf-8")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.showgate")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    for flag in ("--reel", "--out"):
        c.add_argument(flag, required=True)
    for flag in ("--video", "--reference", "--cuts", "--cast", "--accepted", "--takes-from", "--skip"):
        c.add_argument(flag)
    s = sub.add_parser("summary")
    s.add_argument("--report", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "summary":
            print(summary(json.loads(Path(args.report).read_text(encoding="utf-8"))))
            return 0
        report = check({k: v for k, v in vars(args).items() if v is not None})
        print(summary(report))
        return 1 if report["failed"] else 3 if report["not_run"] else 0
    except (GateError, reels.ReelError, saveguard.SaveGuardError, OSError, ValueError, KeyError) as exc:
        print(f"showgate: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
