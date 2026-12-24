"""A closed loop that tunes a render's numbers against a reference: render, measure, read the worst gap, move the knob that fixes it.

    python -m bfs.autotune SPEC.json

SPEC.json:
    {
      "reference": "photo.jpg",
      "regions": {"sky": [0.55, 0, 0.85, 0.12]},            (optional boxes as fractions, or the path of a JSON file with them; see bfs.matchscore)
      "workdir": "renders/_tune/frst_01",                    (a NEW folder: trials, pictures and trials.jsonl go here)
      "render": ["python", "-m", "bfs", "blender", "run", "build.py", "--", "--png", "{png}", "--sky", "{sky}", "--haze", "{haze}"],
      "grade":  ["python", "-m", "bfs.photopost", "grade", "--in", "{png}", "--out", "{graded}"],          (optional)
      "knobs": [
        {"name": "sky",  "lo": 0.8, "hi": 4.0, "start": 2.0, "affects": [["band_luma_0", 1], ["band_luma_1", 1], ["band_luma_2", 1]]},
        {"name": "haze", "lo": 0.001, "hi": 0.01, "start": 0.003, "log": true, "affects": [["band_luma_3", 1], ["band_luma_4", 1]]}
      ],
      "budget": 10, "target": 90, "step": 0.12, "size": [450, 800]
    }

`affects` lists (check name or prefix, sign): sign +1 means a bigger knob value raises that check's measured number (a
brighter band, more detail), -1 means it lowers it. The loop is the same one a person does by hand:

    1. measure the render against the reference (bfs.matchscore)
    2. take the worst check that some knob affects; if the render is too bright there, move that knob the other way
    3. render again; keep the move if the score rose, otherwise put it back and halve that knob's step
    4. stop at the target score, when the budget of renders is spent, or when nothing is left to try

It never edits a scene or a script and writes only new files. It improves numbers, not looks: after a run, look at the picture
(`bfs.diffmap` shows where it still differs). A knob that is not listed is never touched.
"""

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

from . import matchscore


class TuneError(ValueError):
    pass


class Knob:
    def __init__(self, name, lo, hi, start, log=False, affects=()):
        if not (lo < hi):
            raise TuneError(f"knob {name}: lo must be below hi")
        if not (lo <= start <= hi):
            raise TuneError(f"knob {name}: start {start} is outside {lo}..{hi}")
        if log and lo <= 0:
            raise TuneError(f"knob {name}: a log knob needs lo > 0")
        self.name, self.lo, self.hi, self.start, self.log = name, float(lo), float(hi), float(start), bool(log)
        self.affects = [(str(n), int(s)) for n, s in affects]
        self.value = float(start)
        self.step = None                    # a fraction of the range (in log space for log knobs)

    def _to_unit(self, v):
        return (math.log(v) - math.log(self.lo)) / (math.log(self.hi) - math.log(self.lo)) if self.log else (v - self.lo) / (self.hi - self.lo)

    def _from_unit(self, u):
        if u >= 1.0:
            return self.hi
        if u <= 0.0:
            return self.lo
        return math.exp(math.log(self.lo) + u * (math.log(self.hi) - math.log(self.lo))) if self.log else self.lo + u * (self.hi - self.lo)

    def moved(self, direction, step):
        return self._from_unit(self._to_unit(self.value) + direction * step)

    def effect_on(self, check_name):
        """+1, -1 or 0: how raising this knob moves that check."""
        for name, sign in self.affects:
            if check_name == name or check_name.startswith(name):
                return sign
        return 0


def knobs_from_spec(items):
    return [Knob(k["name"], k["lo"], k["hi"], k["start"], k.get("log", False), k.get("affects", [])) for k in items]


def tune(knobs, evaluate, budget=10, target=92.0, step=0.12, min_step=0.02, min_penalty=0.05, log=None):
    """Run the loop. evaluate(params) -> a matchscore result dict ({"score", "checks"}). Returns the history and the best params."""
    for k in knobs:
        k.step = step
    history = []
    tried = set()                                   # (knob, direction) that cannot move any more (at a limit)

    def run(params, note):
        res = evaluate(dict(params))
        entry = {"trial": len(history), "params": dict(params), "score": res["score"], "note": note,
                 "worst": [c["name"] for c in res["checks"][:3]]}
        history.append(entry)
        if log:
            log(entry)
        return res

    params = {k.name: k.value for k in knobs}
    best = run(params, "start")
    best_params = dict(params)
    while len(history) < budget and best["score"] < target:
        move = None
        for c in best["checks"]:
            if c["penalty"] < min_penalty:
                break
            for k in knobs:
                if k.step < min_step:
                    continue
                eff = k.effect_on(c["name"])
                if not eff:
                    continue
                direction = -1 if c["signed"] > 0 else 1                 # too bright: lower the measure
                direction *= eff
                if (k.name, direction) in tried:
                    continue
                move = (k, direction, c["name"])
                break
            if move:
                break
        if move is None:
            break
        k, direction, why = move
        old = k.value
        k.value = k.moved(direction, k.step)
        if abs(k.value - old) < 1e-12:                                    # already at its limit
            tried.add((k.name, direction))
            k.value = old
            continue
        trial = {kk.name: kk.value for kk in knobs}
        res = run(trial, f"{k.name} {'up' if k.value > old else 'down'} for {why}")
        if res["score"] > best["score"] + 1e-9:
            best, best_params = res, dict(trial)
        else:
            k.value = old
            k.step *= 0.5                                                      # too big a move: try a smaller one next time
    return {"best_params": best_params, "best_score": best["score"], "trials": len(history), "history": history, "best": best}


# ---------------------------------------------------------------- running real renders

def _format(cmd, mapping):
    out = []
    for part in cmd:
        try:
            out.append(str(part).format(**mapping))
        except (KeyError, IndexError) as error:
            raise TuneError(f"the command uses {{{error.args[0]}}} but that is not a knob or a picture name") from error
    return out


def make_evaluator(spec, base: Path):
    ref = Path(spec["reference"])
    if not ref.exists():
        raise TuneError(f"no reference picture: {ref}")
    regions = spec.get("regions")
    if isinstance(regions, str):                                          # a path to a JSON file of boxes
        regions = json.loads(Path(regions).read_text(encoding="utf-8"))
    size = tuple(spec.get("size", (450, 800)))
    counter = {"n": 0}

    def evaluate(params):
        n = counter["n"]
        counter["n"] += 1
        png = base / f"trial_{n:02d}.png"
        graded = base / f"trial_{n:02d}_graded.png"
        scene = base / f"trial_{n:02d}.blend"
        mapping = dict(params, png=str(png), graded=str(graded), scene=str(scene), n=n)
        done = subprocess.run(_format(spec["render"], mapping), capture_output=True, text=True)
        if done.returncode != 0 or not png.exists():
            raise TuneError(f"trial {n}: the render command failed ({done.returncode}): {(done.stderr or done.stdout)[-400:]}")
        final = png
        if spec.get("grade"):
            g = subprocess.run(_format(spec["grade"], mapping), capture_output=True, text=True)
            if g.returncode != 0 or not graded.exists():
                raise TuneError(f"trial {n}: the grade command failed ({g.returncode}): {(g.stderr or g.stdout)[-400:]}")
            final = graded
        return matchscore.score_files(ref, final, regions, size)

    return evaluate


def run_spec(spec_path) -> dict:
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    for key in ("reference", "workdir", "render", "knobs"):
        if key not in spec:
            raise TuneError(f"the spec needs '{key}'")
    base = Path(spec["workdir"])
    if (base / "trials.jsonl").exists():
        raise TuneError(f"refused: {base}\\trials.jsonl exists; give a new workdir")
    base.mkdir(parents=True, exist_ok=True)
    knobs = knobs_from_spec(spec["knobs"])
    log_file = (base / "trials.jsonl").open("a", encoding="utf-8")

    def log(entry):
        log_file.write(json.dumps(entry) + "\n")
        log_file.flush()
        print(f"trial {entry['trial']:>2}  score {entry['score']:6.2f}  {entry['note']}")

    try:
        result = tune(knobs, make_evaluator(spec, base), int(spec.get("budget", 10)), float(spec.get("target", 92.0)), float(spec.get("step", 0.12)), log=log)
    finally:
        log_file.close()
    summary = {k: v for k, v in result.items() if k != "best"}
    (base / "best.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.autotune")
    ap.add_argument("spec")
    args = ap.parse_args(argv)
    try:
        s = run_spec(args.spec)
        print(f"best score {s['best_score']:.2f} after {s['trials']} renders; best knobs: {json.dumps(s['best_params'])}")
        return 0
    except (TuneError, matchscore.MatchError, OSError, KeyError, json.JSONDecodeError) as error:
        print(f"autotune: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
