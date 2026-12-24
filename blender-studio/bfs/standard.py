"""The studio's standards in one command: every rule, the tool that checks it, and what passed, failed or was not run.

    python -m bfs.standard list
    python -m bfs.standard check [--take <built take>] [--layout <layout>] [--angles <job>] [--hand L|R]
           [--video <film>] [--frames <rendered frames>] [--reference <film>] [--ref-from s --ref-to s]
           [--cuts 1,85,...] [--pack <verify pack>] [--accepted <accepted.json>] [--floor z] --out projects\\<...>.json

Rules are in data\\standards\\studio.json. "auto" rules run their tool; "eyes" rules take their answer from a verify
pack (bfs.verify). A rule without what it needs, or whose tool failed to run or gave an answer that cannot be read, is
"not run", never "pass". Differences the lead or the owner accepted are listed in a bs.accepted.v1 file
({"items": [{"rule": id, "match": "text of the finding", "reason": "...", "by": "owner|lead"}]}) and are shown as
accepted with their reason, never hidden. Owner rules are reminders: no tool can check them.

Exit code: 0 meets the standard, 1 a rule failed, 3 incomplete (some rules not checked), 2 the check itself failed.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from . import paths, saveguard, take as takes

DATA = Path(__file__).resolve().parents[1] / "data" / "standards" / "studio.json"
PASS, FAIL, NOT_RUN, ACCEPTED = "pass", "fail", "not run", "accepted"


class StandardError_(ValueError):
    pass


def rules(path=DATA) -> list:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "bs.standards.v1" or not data.get("rules"):
        raise StandardError_("standards: schema must be bs.standards.v1 with rules")
    seen = set()
    for r in data["rules"]:
        if not all(r.get(k) for k in ("id", "area", "kind", "check", "rule")) or r["kind"] not in ("auto", "eyes"):
            raise StandardError_(f"standards: a rule needs id, area, kind (auto or eyes), check and rule: {r}")
        if r["id"] in seen:
            raise StandardError_(f"standards: {r['id']} twice")
        seen.add(r["id"])
    return data["rules"]


def load_accepted(path, listed) -> list:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "bs.accepted.v1" or not isinstance(data.get("items"), list):
        raise StandardError_("accepted: schema must be bs.accepted.v1 with items")
    known = {r["id"] for r in listed}
    for item in data["items"]:
        if item.get("rule") not in known or len(str(item.get("match", ""))) < 4 or not item.get("reason") or item.get("by") not in ("owner", "lead"):
            raise StandardError_(f"accepted: each item needs a known rule, match (4+ letters), reason and by owner or lead: {item}")
    return data["items"]


def tool(args, timeout=1800):
    done = subprocess.run([sys.executable, "-m", *args], cwd=paths.repo_root(), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)
    return done.returncode, done.stdout, done.stderr


def parse_json(text) -> dict:
    """The JSON object a tool printed; the first line that opens with a brace."""
    found = re.search(r"^\{", text, re.M)
    if not found:
        raise StandardError_("the tool printed no result")
    return json.JSONDecoder().raw_decode(text[found.start():])[0]


def fresh(path) -> Path:
    """The path, or the first numbered form of it that does not exist yet."""
    path, n = Path(path), 1
    while path.exists():
        n += 1
        path = path.with_name(f"{Path(path.stem).name.rsplit('~', 1)[0]}~{n}{path.suffix}")
    return path


def read_realcheck(text) -> dict:
    found = parse_json(text)["faults"]
    return {"realcheck.position": found["position"], "realcheck.making": found["making"]}


def read_guard(path) -> dict:
    found = json.loads(Path(path).read_text(encoding="utf-8"))["findings"]
    return {"animguard": [f"[{f['kind']}] {f['text']}" for f in found]}


def run_checks(opts, call=tool) -> dict:
    """{check name: {"status": pass|fail|not run, "why": [...]}} for the auto checks that have what they need."""
    out = {}

    def one(names, command, read):
        """Run one tool; `read(stdout)` gives {check name: [faults]}. Anything unclear is "not run"."""
        try:
            code, text, err = call(command)
            if code not in (0, 1):
                raise StandardError_(f"the tool stopped (exit {code}): {err.strip()[-300:]}")
            got = read(text)
            if code == 1 and not any(got.get(n) for n in names):
                raise StandardError_(f"the tool reported a problem that could not be read: {(err or text).strip()[-300:]}")
            for n in names:
                out[n] = {"status": FAIL if got.get(n) else PASS, "why": list(got.get(n, []))}
        except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as exc:
            for n in names:
                out[n] = {"status": NOT_RUN, "why": [str(exc)[:400]]}

    def faults_of(name):
        return lambda text: {name: [str(f) for f in parse_json(text)["faults"]]}

    stem = Path(opts["out"]).stem if opts.get("out") else "standard"
    side = Path(opts.get("out", "standard.json")).resolve().parent
    checks_dir = paths.repo_root() / "renders" / "_checks"
    spec = takes.load(opts["take"]) if opts.get("take") else None
    scene = takes.names(spec)["scene"] if spec else None
    if spec and not scene.is_file():
        for name in ("realcheck.position", "realcheck.making", "animguard", "nogap.joints", "angles", "hold", "matter.scene",
                     "craft"):
            out[name] = {"status": NOT_RUN, "why": ["the take is not built"]}
    elif spec:
        extra = ["--layout", opts["layout"]] if opts.get("layout") else []
        one(["realcheck.position", "realcheck.making"], ["bfs.realcheck", "scene", "--take", opts["take"], *extra], read_realcheck)
        one(["craft"], ["bfs.motionstyle", "check", "--take", opts["take"]], faults_of("craft"))
        report = fresh(side / f"{stem}_animguard.json")

        floor = ["--floor", str(opts["floor"])] if opts.get("floor") is not None else []
        one(["animguard"], ["bfs.animguard", "check", "--blend", str(scene), "--out", str(report), *floor],
            lambda _text: read_guard(report))
        one(["nogap.joints"], ["bfs.nogap", "joints", "--take", opts["take"], "--see",
                               str(fresh(checks_dir / f"std_joints_{stem}"))], faults_of("nogap.joints"))
        joints = out.get("nogap.joints", {})
        if joints.get("status") == FAIL and all("not checked by a picture" in line for line in joints["why"]):
            joints["status"] = NOT_RUN                 # nothing see-through was measured: unproven, not proven open
        if opts.get("angles"):
            one(["angles"], ["bfs.angles", "check", "--take", opts["take"], "--job", opts["angles"]], faults_of("angles"))
        if opts.get("hand"):
            one(["hold"], ["bfs.hold", "check", "--take", opts["take"], "--hand", opts["hand"]], faults_of("hold"))
    if spec or opts.get("video"):
        one(["matter.tools"], ["bfs.matter", "check"], faults_of("matter.tools"))
    if spec and scene.is_file():
        one(["matter.scene"], ["bfs.matter", "check", "--blend", str(scene)],
            lambda text: {"matter.scene": [str(f) for f in parse_json(text)["scene"]["faults"]]})
    if opts.get("video"):
        folder = fresh(checks_dir / f"std_review_{stem}")
        command = ["bfs.review", "film", "--video", opts["video"], "--out", str(folder)]
        for flag, key in (("--take", "take"), ("--frames", "frames"), ("--reference", "reference")):
            if opts.get(key):
                command += [flag, opts[key]]

        def reviewed(_text):
            found = [f for f in json.loads((folder / "report.json").read_text(encoding="utf-8"))["findings"]
                     if f["severity"] in ("bug", "quality")]
            line = lambda f: f"{f['severity']} {f['area']}: {f['what']}"
            return {"review": [line(f) for f in found if f["area"] != "sound"],
                    "review.sound": [line(f) for f in found if f["area"] == "sound"]}

        one(["review", "review.sound"], command, reviewed)
        rhythm = ["bfs.rhythm", "check", "--video", opts["video"]]
        if opts.get("cuts"):
            rhythm += ["--cuts", opts["cuts"]]
        one(["rhythm"], rhythm, faults_of("rhythm"))
        if opts.get("reference"):
            command = ["bfs.style", "compare", "--ours", opts["video"], "--reference", opts["reference"]]
            for flag, key in (("--ref-from", "ref_from"), ("--ref-to", "ref_to")):
                if opts.get(key) is not None:
                    command += [flag, str(opts[key])]
            one(["style"], command, faults_of("style"))
        if opts.get("cuts"):
            command = ["bfs.style", "shots", "--video", opts["video"], "--cuts", opts["cuts"]]
            if opts.get("reference"):
                command += ["--reference", opts["reference"]]
            one(["style.shots"], command, faults_of("style.shots"))
    return out


def from_verdicts(key, verdicts) -> dict:
    mine = re.compile(rf" / {re.escape(key)}(:|$)")
    fails = [f for f in verdicts["fails"] if mine.search(f)]
    open_ = [m for m in verdicts["missing"] + verdicts["not_sure"] if mine.search(m) or ": no verdict" in m]
    return {"status": FAIL if fails else NOT_RUN if open_ else PASS, "why": fails or open_}


def judge(listed, checks, verdicts=None, accepted=()) -> dict:
    rows, reminders = [], []
    for r in listed:
        if r["check"] == "owner":
            reminders.append({"id": r["id"], "rule": r["rule"]})
            continue
        if r["kind"] == "auto":
            got = checks.get(r["check"], {"status": NOT_RUN, "why": [f"needs {r.get('needs', 'a take or a film')}"]})
        elif verdicts and r["check"].startswith("verify:"):
            got = from_verdicts(r["check"].split(":", 1)[1], verdicts)
        else:
            got = {"status": NOT_RUN, "why": ["needs eyes: a verify pack"]}
        status, why, allowed = got["status"], list(got["why"]), []
        if status == FAIL:
            keep = []
            for line in why:
                item = next((a for a in accepted if a["rule"] == r["id"] and a["match"] in line), None)
                if item:
                    allowed.append({"finding": line, "reason": item["reason"], "by": item["by"]})
                else:
                    keep.append(line)
            why = keep
            status = FAIL if keep else ACCEPTED
        rows.append({"id": r["id"], "rule": r["rule"], "status": status, "why": why, "accepted": allowed})
    counts = {s: sum(1 for x in rows if x["status"] == s) for s in (PASS, ACCEPTED, FAIL, NOT_RUN)}
    if counts[FAIL]:
        verdict = "does not meet the standard"
    elif counts[NOT_RUN]:
        verdict = "incomplete: some rules not checked"
    else:
        verdict = "meets the standard" + (" with accepted differences" if counts[ACCEPTED] else "")
    return {"verdict": verdict, **counts, "rules": rows, "owner_reminders": reminders}


def exit_code(report) -> int:
    return 1 if report[FAIL] else 3 if report[NOT_RUN] else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.standard")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    c = sub.add_parser("check")
    for flag in ("--take", "--layout", "--angles", "--hand", "--video", "--frames", "--reference", "--pack", "--cuts", "--accepted"):
        c.add_argument(flag)
    c.add_argument("--floor", type=float, help="the height the character stands on, when it is not 0")
    c.add_argument("--ref-from", type=float)
    c.add_argument("--ref-to", type=float)
    c.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        listed = rules()
        if args.command == "list":
            for r in listed:
                print(f"{r['id']:<28} {r['kind']:<5} {r['check']:<20} {r['rule']}")
            return 0
        out = Path(saveguard.check_write_path(args.out))
        if out.exists():
            raise StandardError_(f"{out} exists: choose a new name")
        accepted = load_accepted(args.accepted, listed) if args.accepted else []
        verdicts = None
        if args.pack:
            from . import verify
            verdicts = verify.gather(args.pack)
            if "calibration" in verdicts:
                raise StandardError_("that pack is a known-bad calibration pack, not a check of our work")
        opts = {k: v for k, v in vars(args).items() if v is not None}
        saveguard.prepare_write(out)
        report = judge(listed, run_checks(opts), verdicts, accepted)
        report["checked"] = {k: v for k, v in opts.items() if k not in ("command", "out")}
        if verdicts:
            report["verified_times"] = verdicts.get("times", [])
        out.write_text(json.dumps(report, indent=1), encoding="utf-8")
        for row in report["rules"]:
            first = row["why"][0] if row["why"] else (row["accepted"][0]["reason"] if row["accepted"] else "")
            print(f"{row['status']:<9}{row['id']}" + (f": {first[:200]}" if row["status"] != PASS and first else ""))
        print(json.dumps({k: report[k] for k in ("verdict", PASS, ACCEPTED, FAIL, NOT_RUN)}))
        return exit_code(report)
    except (StandardError_, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError, KeyError,
            subprocess.TimeoutExpired) as exc:
        print(f"standard: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
