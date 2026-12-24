"""Structured thinking and layered task planning for a studio job.

    python -m bfs.mind list                                            layers, frameworks and connectors
    python -m bfs.mind plan "<the owner's request>" --out projects\\<...>.json
    python -m bfs.mind done --plan <plan.json> --stage <framework>/<stage> --evidence <file> [--note x]
    python -m bfs.mind status --plan <plan.json>

"plan" turns a request into a layered sheet: the thinking questions to answer, the frameworks it touches (by words),
the routes the studio router matches, each stage's skill, command and check, which connectors are allowed, and what
needs the owner's yes; it also writes the same as a .md beside the .json. A stage is done only with an evidence file
that exists. The tool sorts and tracks work; it does not think for anyone: the answers are the agent's to write.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from . import paths, projects, saveguard

DATA = Path(__file__).resolve().parents[1] / "data" / "framework" / "layers.json"
SCHEMA = "bs.task-plan.v1"


class MindError(ValueError):
    pass


def load(path=DATA) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "bs.framework.v1" or not data.get("frameworks"):
        raise MindError("layers: schema must be bs.framework.v1 with frameworks")
    return data


def frameworks_for(request, data) -> list:
    """Frameworks whose words the request holds, most words first; the tool framework alone only if nothing else fits."""
    text = " " + re.sub(r"[^a-z0-9]+", " ", request.lower()) + " "
    scored = []
    for i, f in enumerate(data["frameworks"]):
        hits = [w for w in f["when"] if re.search(rf" {re.escape(w)}(s|es|d|ing)? ", text)]
        if hits:
            scored.append((sum(len(w.split()) for w in hits), -i, f))
    return [f for _, _, f in sorted(scored, key=lambda row: row[:2], reverse=True)]


def routes_for(request) -> str:
    tool = paths.repo_root() / "skills" / "bfs-master" / "tools" / "plan.py"
    if not tool.is_file():
        return ""
    done = subprocess.run([sys.executable, str(tool), "match", request], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=60)
    return done.stdout.strip()


def make_plan(request, data, routed="") -> dict:
    if not request.strip():
        raise MindError("say what the owner asked for")
    chosen = frameworks_for(request, data)
    stages = [{"id": f"{f['id']}/{s['id']}", "skill": s["skill"], "command": s["command"], "check": s["check"],
               "status": "to do", "evidence": None, "note": ""} for f in chosen for s in f["stages"]]
    return {"schema": SCHEMA, "made": projects.today(), "request": request,
            "thinking": [{"id": t["id"], "ask": t["ask"], "answer": ""} for t in data["thinking"]],
            "frameworks": [f["id"] for f in chosen], "stages": stages,
            "connectors": data["connectors"], "routes": routed}


def sheet(plan) -> str:
    lines = [f"# Task plan ({plan['made']})", "", f"**Request:** {plan['request']}", "", "## Thinking", ""]
    lines += [f"- **{t['id']}**: {t['ask']}\n  - answer: {t['answer'] or '_to write_'}" for t in plan["thinking"]]
    lines += ["", "## Stages", ""]
    if not plan["stages"]:
        lines.append("No framework matched. Read the routes below; else route `custom-build`.")
    else:
        lines += ["| Stage | Skill | Command | Check | Status |", "|---|---|---|---|---|"]
        lines += [f"| {s['id']} | `{s['skill']}` | `{s['command']}` | {s['check']} | {s['status']} |" for s in plan["stages"]]
    lines += ["", "## Connectors", ""]
    lines += [f"- **{c['name']}**: {c['use']}. {c['rule']}" for c in plan["connectors"]]
    if plan.get("routes"):
        lines += ["", "## Router match", "", "```", plan["routes"], "```"]
    return "\n".join(lines) + "\n"


def mark_done(plan, stage, evidence, note="") -> dict:
    if not Path(evidence).is_file():
        raise MindError(f"no evidence file {evidence}: a stage is done only with proof")
    out = json.loads(json.dumps(plan))
    for s in out["stages"]:
        if s["id"] == stage:
            s.update(status="done", evidence=str(evidence), note=note)
            return out
    raise MindError(f"no stage {stage}; have {', '.join(s['id'] for s in out['stages'])}")


def status(plan) -> dict:
    open_ = [s["id"] for s in plan["stages"] if s["status"] != "done"]
    lost = [s["id"] for s in plan["stages"] if s["status"] == "done" and not Path(s["evidence"] or "").is_file()]
    unthought = [t["id"] for t in plan["thinking"] if not t["answer"].strip()]
    return {"stages": len(plan["stages"]), "open": open_, "evidence_missing": lost, "thinking_open": unthought,
            "complete": bool(plan["stages"]) and not open_ and not lost}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.mind")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    p = sub.add_parser("plan")
    p.add_argument("request")
    p.add_argument("--out", required=True)
    d = sub.add_parser("done")
    d.add_argument("--plan", required=True)
    d.add_argument("--stage", required=True)
    d.add_argument("--evidence", required=True)
    d.add_argument("--note", default="")
    s = sub.add_parser("status")
    s.add_argument("--plan", required=True)
    args = ap.parse_args(argv)
    try:
        data = load()
        if args.command == "list":
            for layer in data["layers"]:
                print(f"{layer['id']} {layer['name']:<22} {layer['holds']}")
            print()
            for f in data["frameworks"]:
                print(f"{f['id']:<24} {' > '.join(s['id'] for s in f['stages'])}")
            print()
            for c in data["connectors"]:
                print(f"{c['use']:<8} {c['name']}")
            return 0
        if args.command == "plan":
            out = Path(saveguard.check_write_path(args.out))
            if out.exists():
                raise MindError(f"{out} exists")
            plan = make_plan(args.request, data, routes_for(args.request))
            saveguard.prepare_write(out).write_text(json.dumps(plan, indent=1), encoding="utf-8")
            saveguard.prepare_write(out.with_suffix(".md")).write_text(sheet(plan), encoding="utf-8")
            print(json.dumps({"plan": str(out), "frameworks": plan["frameworks"], "stages": len(plan["stages"])}))
            return 0
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        if plan.get("schema") != SCHEMA:
            raise MindError("that is not a task plan")
        if args.command == "done":
            changed = mark_done(plan, args.stage, args.evidence, args.note)
            path = Path(saveguard.check_write_path(args.plan))
            path.write_text(json.dumps(changed, indent=1), encoding="utf-8")       # the plan is its own live record
            path.with_suffix(".md").write_text(sheet(changed), encoding="utf-8")
            plan = changed
        found = status(plan)
        print(json.dumps(found, indent=1))
        return 0 if found["complete"] else 1
    except (MindError, saveguard.SaveGuardError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f"mind: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
