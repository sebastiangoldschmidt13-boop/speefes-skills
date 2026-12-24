"""Tests for bfs.livewatch: the localhost server (page, config, ranged media, notes, host check), frames-dir to mp4,
and the `watch` event timeline on a synthetic video with one hard cut and one flash."""

import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from _env import CODE_ROOT  # noqa: F401

from bfs import livewatch as lw


def write_video(path, frames, fps=24):
    h, w = frames[0].shape[:2]
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for f in frames:
        vw.write(f)
    vw.release()


def scene(n, seed, w=320, h=180):
    rng = np.random.default_rng(seed)
    base = cv2.GaussianBlur(rng.random((h, w, 3)).astype(np.float32), (0, 0), 3)
    base = ((base - base.min()) / (base.max() - base.min()) * 160 + 40).astype(np.uint8)
    base[..., seed % 3] = np.clip(base[..., seed % 3].astype(int) + 60, 0, 255)  # each seed gets its own colour cast
    return [np.roll(base, 2 * i, axis=1) for i in range(n)]


def get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, dict(r.headers), r.read()


class TestServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="livewatch-test-"))
        write_video(cls.tmp / "a.mp4", scene(48, 1))
        write_video(cls.tmp / "b.mp4", scene(48, 2))
        (cls.tmp / "m.json").write_text(json.dumps([{"frame": 10, "label": "cut", "type": "cut"}, {"frame": 30, "label": "hit", "type": "impact"}]))
        cls.httpd, cls.state = lw.make_server(cls.tmp / "a.mp4", cls.tmp / "b.mp4", cls.tmp / "m.json", cls.tmp / "notes.json", 0, cls.tmp / "cache", log=lambda *_: None)
        cls.port = cls.httpd.server_address[1]
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.th = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.th.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.th.join(5)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_binds_localhost_only(self):
        self.assertEqual(self.httpd.server_address[0], "127.0.0.1")

    def test_page_and_config(self):
        st, hd, body = get(self.base + "/")
        self.assertEqual(st, 200)
        html = body.decode()
        for needle in ("<video", "id=\"scrub\"", "aria-label", "/api/note", "playbackRate"):
            self.assertIn(needle, html)
        self.assertNotIn("http://", html.replace("http://127.0.0.1", ""))  # no CDN / external links
        self.assertNotIn("https://", html)
        cfg = json.loads(get(self.base + "/api/config")[2])
        self.assertEqual(len(cfg["markers"]), 2)
        self.assertAlmostEqual(cfg["a"]["duration"], 2.0, delta=0.1)
        self.assertNotIn("path", cfg["a"])  # server paths are not exposed

    def test_media_range(self):
        st, hd, body = get(self.base + "/media/a")
        self.assertEqual(st, 200)
        self.assertEqual(int(hd["Content-Length"]), len(body))
        self.assertEqual(hd["Accept-Ranges"], "bytes")
        st, hd, part = get(self.base + "/media/a", {"Range": "bytes=10-49"})
        self.assertEqual(st, 206)
        self.assertEqual(part, body[10:50])
        self.assertEqual(hd["Content-Range"], f"bytes 10-49/{len(body)}")
        st, hd, tail = get(self.base + "/media/b", {"Range": "bytes=-20"})
        self.assertEqual((st, len(tail)), (206, 20))
        with self.assertRaises(urllib.error.HTTPError) as e:
            get(self.base + "/media/a", {"Range": f"bytes={len(body) + 5}-"})
        self.assertEqual(e.exception.code, 416)

    def test_note_post(self):
        req = urllib.request.Request(self.base + "/api/note", data=json.dumps({"frame": 17, "text": "pose pops here"}).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            self.assertEqual(json.loads(r.read())["count"], 1)
        saved = json.loads((self.tmp / "notes.json").read_text())
        self.assertEqual((saved[0]["frame"], saved[0]["text"]), (17, "pose pops here"))
        self.assertEqual(json.loads(get(self.base + "/api/notes")[2])[0]["frame"], 17)
        for bad in ({"frame": "x", "text": "t"}, {"frame": -1, "text": "t"}, {"frame": 1, "text": "  "}, {"text": "no frame"}):
            r = urllib.request.Request(self.base + "/api/note", data=json.dumps(bad).encode(), method="POST")
            with self.assertRaises(urllib.error.HTTPError) as e:
                urllib.request.urlopen(r, timeout=10)
            self.assertEqual(e.exception.code, 400, bad)
        self.assertEqual(len(json.loads((self.tmp / "notes.json").read_text())), 1)

    def test_foreign_host_refused(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            get(self.base + "/api/config", {"Host": "evil.example"})
        self.assertEqual(e.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError) as e:
            get(self.base + "/nothing")
        self.assertEqual(e.exception.code, 404)


class TestFramesAndWatch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="livewatch-test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    @unittest.skipUnless(lw.find_ffmpeg(), "ffmpeg not available")
    def test_frames_dir_becomes_mp4(self):
        d = self.tmp / "fr"
        d.mkdir()
        for i, f in enumerate(scene(24, 5)):
            cv2.imwrite(str(d / f"frame_{i:05d}.jpg"), f)
        v = lw.prepare(d, self.tmp / "cache", log=lambda *_: None)
        self.assertTrue(v["path"].exists())
        self.assertAlmostEqual(v["duration"], 1.0, delta=0.1)
        self.assertEqual((v["width"], v["height"]), (320, 180))
        again = lw.prepare(d, self.tmp / "cache", log=lambda *_: None)  # cached, not re-encoded
        self.assertEqual(v["path"], again["path"])

    def test_watch_finds_cut_and_flash(self):
        a, b = scene(36, 1), scene(36, 2)
        frames = a[:36] + b[:36]  # hard cut at frame 36 (1.5 s)
        frames += [np.full_like(frames[0], 250)] + [f for f in scene(5, 3)][:0]  # not used, keeps the list simple
        frames = frames[:72]
        for i in (60, 61):  # a two-frame white flash
            frames[i] = np.full_like(frames[0], 255)
        write_video(self.tmp / "v.mp4", frames)
        out = self.tmp / "out"
        rc = lw.main(["watch", str(self.tmp / "v.mp4"), "--out", str(out), "--sheet-secs", "2"])
        self.assertEqual(rc, 0)
        tl = json.loads((out / "timeline.json").read_text())
        cuts = [c for s in tl["seconds"] for c in s["cuts"]]
        self.assertTrue(any(abs(c - 36) <= 2 for c in cuts), cuts)
        flashes = [c for s in tl["seconds"] for c in s["flashes"]]
        self.assertTrue(any(58 <= c <= 63 for c in flashes), (flashes, cuts))
        self.assertFalse(any(abs(c - 60) <= 3 for c in cuts), cuts)  # a flash is not a cut
        self.assertEqual(len(tl["seconds"]), 3)
        self.assertTrue(list(out.glob("sheet_*.jpg")))
        marks = json.loads((out / "markers.json").read_text())
        self.assertTrue(all({"frame", "label", "type"} <= set(m) for m in marks))


if __name__ == "__main__":
    unittest.main(verbosity=1)
