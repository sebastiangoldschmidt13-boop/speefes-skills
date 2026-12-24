"""Repeatable checks for arcade_motion.py. Run: python test_arcade_motion.py"""
import json
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import arcade_motion as tool  # noqa: E402


def main():
    checks = {}
    checks["six arcade clips are defined"] = len(tool.CLIPS) == 6
    checks["clip ids are unique and start with arcade-"] = (
        len(set(tool.CLIPS)) == len(tool.CLIPS) and all(k.startswith("arcade-") for k in tool.CLIPS))
    checks["every clip uses the bs.anim-clip.v1 schema"] = all(c["schema"] == tool.SCHEMA for c in tool.CLIPS.values())
    frames_ok = all(c["frames"] == round(c["duration_s"] * c["fps"]) for c in tool.CLIPS.values())
    checks["frame counts match duration times fps"] = frames_ok

    def closes(clip):
        first = {(k[1], k[2]): k[3] for k in clip["keyframes"] if k[0] == 0}
        last = {(k[1], k[2]): k[3] for k in clip["keyframes"] if k[0] == clip["frames"]}
        return all(abs(first.get(key, 0.0) - last.get(key, 0.0)) < 1e-6 for key in set(first) | set(last))

    checks["the looping clip closes on its first frame"] = all(
        closes(c) for c in tool.CLIPS.values() if c["loop"])
    checks["every non-loop clip ends at rest (all values 0 on its last key)"] = all(
        all(abs(k[3]) < 1e-6 for k in c["keyframes"] if k[0] == c["frames"]) for c in tool.CLIPS.values() if not c["loop"])
    limits = {"rot_": 45.0, "loc_": 0.25}
    checks["no key exceeds the safe range (45 degrees, 0.25 m)"] = all(
        abs(k[3]) <= limits[k[2][:4]] for c in tool.CLIPS.values() for k in c["keyframes"])

    tmp = pathlib.Path(tempfile.mkdtemp(prefix="arcade-motion-test-"))
    try:
        written = tool.write(tmp)
        checks["write() produces one file per clip"] = len(written) == 6
        again = tool.write(tmp)  # same content: allowed
        checks["write() twice with the same content does not fail"] = len(again) == 6
        (tmp / "arcade-hit-recoil.json").write_text(json.dumps({"x": 1}), encoding="utf-8")
        try:
            tool.write(tmp)
            refused = False
        except SystemExit:
            refused = True
        checks["write() refuses to overwrite a different file"] = refused
        repo = pathlib.Path(tool.DEFAULT_REPO)
        if repo.exists():
            (tmp / "arcade-hit-recoil.json").unlink()
            tool.write(tmp)
            bad = tool.check_with_studio(sorted(tmp.glob("*.json")), repo)
            checks["all six clips validate with the Blender Studio clip maths"] = bad == 0
        else:
            checks["Blender Studio repo not found; clip maths check skipped (set BFS_REPO)"] = True
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [name for name, ok in checks.items() if not ok]
    for name, ok in checks.items():
        print(("PASS " if ok else "FAIL ") + name)
    print(f"{len(checks) - len(failed)}/{len(checks)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
