"""Sound timing: synthetic clicks land within a hop of the truth, thuds and crashes are told apart, the temp wav is gone,
the event-triggered average recovers a known lag and finds nothing for unrelated events, bake hits are read from the npz."""
import _env  # noqa: F401
import json
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

from test_cutcheck import synth_video  # noqa: F401  (also points BFS_VIDCACHE at a temp folder)
from bfs import sfxsync as S  # noqa: E402
from bfs.vidframes import _ff  # noqa: E402

SR = S.SR


def burst(kind, n=int(0.25 * SR), seed=0):
    t = np.arange(n) / SR
    rs = np.random.RandomState(seed)
    if kind == "thud":
        return np.sin(2 * np.pi * 70 * t) * np.exp(-t * 18) * 0.9
    if kind == "crash":
        x = rs.randn(n)
        x = np.diff(x, prepend=0)                  # tilt the noise to the highs
        return x / np.abs(x).max() * np.exp(-t * 14) * 0.8
    raise ValueError(kind)


def make_audio(spec, seconds=8.0, floor=0.004, seed=1):
    x = np.random.RandomState(seed).randn(int(seconds * SR)).astype(np.float32) * floor
    for t, kind in spec:
        b = burst(kind)
        a = int(t * SR)
        x[a:a + len(b)] += b[: len(x) - a]
    return x


def write_wav(path, x):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype(np.int16).tobytes())


class Onsets(unittest.TestCase):
    spec = [(1.0, "thud"), (2.5, "crash"), (4.2, "thud"), (6.0, "crash")]

    def test_onsets_within_a_hop_and_classes(self):
        res = S.analyse_audio(make_audio(self.spec))
        on = res["onsets"]
        self.assertEqual(len(on), 4, [o["t"] for o in on])
        for (t, kind), o in zip(self.spec, on):
            self.assertLess(abs(o["t"] - t), 0.012, (t, o["t"]))      # 5.8 ms hop, 11.6 ms allowed
            self.assertEqual(o["kind"], "impact" if kind == "thud" else "crash")

    def test_end_to_end_through_ffmpeg_removes_its_temp_wav(self):
        tmp = Path(tempfile.mkdtemp(prefix="bfs-sfx-"))
        write_wav(tmp / "a.wav", make_audio(self.spec))
        vid = tmp / "v.mp4"
        synth_video(tmp / "pic.mp4", [("shot", 1, 480)], fps=60)
        subprocess.run([_ff("ffmpeg"), "-v", "error", "-y", "-i", str(tmp / "pic.mp4"), "-i", str(tmp / "a.wav"), "-c:v", "copy",
                        "-c:a", "aac", "-b:a", "192k", str(vid)], check=True)
        before = set(Path(tempfile.gettempdir()).glob("bfs_sfx_*"))
        res = S.analyse(vid)
        self.assertEqual(set(Path(tempfile.gettempdir()).glob("bfs_sfx_*")), before)
        on = [o for o in res["onsets"]]
        self.assertEqual(len(on), 4)
        for (t, _), o in zip(self.spec, on):
            self.assertLess(abs(o["t"] - t), 0.03)                       # aac smears the attack a little

    def test_video_without_audio_stops_cleanly(self):
        tmp = Path(tempfile.mkdtemp(prefix="bfs-sfx-"))
        synth_video(tmp / "pic.mp4", [("shot", 1, 60)], fps=60)
        with self.assertRaises(SystemExit):
            S.analyse(tmp / "pic.mp4")


class Align(unittest.TestCase):
    def test_known_lag_is_recovered_and_unrelated_events_are_not(self):
        rng = np.random.RandomState(4)
        frames = sorted(rng.choice(np.arange(30, 2200), 40, replace=False).tolist())
        flux = np.zeros(2400, np.float32)
        for f in frames:                             # the sound comes 3 frames after each picture event
            flux[f + 3] = 9.0
        flux += np.random.RandomState(5).rand(2400).astype(np.float32)
        good = S.eta(flux, frames)
        self.assertEqual(good["best_lag"], 3)
        self.assertGreater(good["best_z"], 8)
        other = sorted(np.random.RandomState(9).choice(np.arange(30, 2200), 40, replace=False).tolist())
        bad = S.eta(flux, other)
        self.assertLess(bad["best_z"], 4)

    def test_nearest_onset_offset_and_misses(self):
        on = [{"t": 1.0, "strength": 9, "in_bed": False, "kind": "hit", "frame24": 24}, {"t": 3.0, "strength": 9, "in_bed": False, "kind": "hit", "frame24": 72}]
        rows, summ = S.align_events(on, [26, 100], win=6)
        self.assertEqual(rows[0]["offset"], -2.0)             # sound 2 frames before the picture
        self.assertIsNone(rows[1]["offset"])
        self.assertEqual(summ["no_sound"], 1)
        lone = S.sounds_without_hit(on, [26], win=6, min_strength=1)
        self.assertEqual([o["t"] for o in lone], [3.0])

    def test_bake_events_from_npz(self):
        d = Path(tempfile.mkdtemp(prefix="bfs-bk-"))
        meta = {"shots": [{"n": 1, "f0": 0}, {"n": 2, "f0": 50}], "screen": [{"kind": "flash", "color": [1, 1, 1]}],
                "fx": [{"name": "burst_core"}, {"name": "burst_spike"}, {"name": "dust"}, {"name": "burst_spike"}]}
        with open(d / "bake.json", "w") as fh:
            json.dump(meta, fh)
        a = np.zeros(120, np.float32)
        a[30:34] = 1
        b = a.copy()
        c = np.zeros(120, np.float32)
        c[80:90] = 1
        dust = np.zeros(120, np.float32)
        dust[5:60] = 1
        np.savez(d / "bake.npz", scr0__alpha=c, fx0__alpha=a, fx1__alpha=np.roll(b, 1), fx2__alpha=dust, fx3__alpha=np.roll(a, 40))
        ev = S.bake_events(d)
        self.assertEqual(ev["shot_start"], [50])
        self.assertEqual(ev["flash"], [80])
        self.assertEqual(ev["burst"], [30, 70])               # 30/31 merge into one hit; dust is not a hit


if __name__ == "__main__":
    unittest.main()
