"""Run from the application folder with python -m unittest engine.test_engine."""

import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from . import media, solver
from .__main__ import commit

ROOT = Path(__file__).resolve().parents[1]


def cli(*args, success=True, **env):
    result = subprocess.run([sys.executable, "-m", "engine", *args], cwd=ROOT,
                            capture_output=True, text=True, env={**os.environ, **env})
    events = [json.loads(line) for line in result.stdout.splitlines()]
    if success:
        if result.returncode != 0 or events[-1]["progress"] != 100:
            raise AssertionError(result.stderr)
        progress = [e["progress"] for e in events]
        if sorted(progress) != progress:
            raise AssertionError(progress)
    elif result.returncode == 0 or events[-1].get("error") is not True:
        raise AssertionError(result.stdout)
    return events[-1]["message"]


class EngineTest(unittest.TestCase):
    def test_rotation_wrap_and_gap(self):
        rot = np.zeros((2, 4, 3), np.float32)
        rot[:, 0, 0] = np.deg2rad([179, -179])
        raw = dict(ids=np.array([0, 2]), fps=30., K=np.eye(3), size=[100, 200],
                   identity=np.array([[1.], [3.]]), expression=np.array([[0.], [1.]]),
                   translation=np.array([[1.], [3.]]), rotations=rot)
        result = solver.refine(raw, 3, .85, 1.5, "stable")
        np.testing.assert_allclose(result["identity"], 2.)
        np.testing.assert_allclose(result["expression"][1], .75, atol=1e-5)
        self.assertAlmostEqual(abs(result["rotations"][1, 0, 0]), np.pi, places=5)
        with self.assertRaises(ValueError):
            solver.check_gaps(raw["ids"], 50, 30)

    def test_invalid_settings(self):
        with tempfile.TemporaryDirectory() as path:
            self.assertIn("smooth", cli("--reprocess", "--output", path,
                                        "--smooth", "nan", success=False))
            self.assertIn("model", cli("--reprocess", "--output", path, success=False,
                                       GNM_CACHE_DIR=path, ZURA_FACE_OFFLINE="1"))

    def test_failed_commit_keeps_previous_take(self):
        with tempfile.TemporaryDirectory() as path:
            take = Path(path)
            stage = take / "stage"
            stage.mkdir()
            (take / "capture.json").mkdir()
            (stage / "capture.json").write_text("{}")
            (take / "motion.npz").write_bytes(b"original")
            (stage / "motion.npz").write_bytes(b"replacement")
            with self.assertRaises(ValueError):
                commit(stage, take)
            self.assertEqual((take / "motion.npz").read_bytes(), b"original")

    def test_fractional_rate_audio_and_trim(self):
        with tempfile.TemporaryDirectory() as path:
            clip = Path(path) / "fractional rate.mp4"
            media.run("ffmpeg", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30000/1001:duration=2",
                      "-f", "lavfi", "-i", "sine=duration=2", "-c:v", "libx264", "-c:a", "aac", clip)
            v = media.prepare(clip, Path(path) / "trim.mp4", .1001, 1.001)
            self.assertEqual(str(v.fps), "30000/1001")
            self.assertTrue(v.audio)
            self.assertEqual(v.count, 30)
            self.assertEqual(len(list(media.FrameStream(v, None))), 30)

    @unittest.skipUnless(os.getenv("ZURA_TEST_CAPTURE"), "Set ZURA_TEST_CAPTURE=1 for a real solve")
    def test_capture(self):
        with tempfile.TemporaryDirectory() as path:
            take = Path(path) / "Test capture"
            cli("--input", ROOT / "Example" / "source.mp4", "--output", take,
                "--start", "1.1", "--duration", ".8", ZURA_FACE_OFFLINE="1")
            with np.load(take / "geometry.npz") as mesh:
                self.assertEqual(mesh["verts"].shape, (8, 17821, 3))
                self.assertEqual(mesh["cornea"].shape, (772,))
                self.assertTrue(np.isfinite(mesh["verts"]).all())
            with (take / "OpenXR.csv").open(newline="") as f:
                rows = list(csv.reader(f))
                self.assertEqual(len(rows), 9)
                self.assertTrue(all(len(r) == 70 for r in rows))
            with (take / "speech.csv").open(newline="") as f:
                self.assertEqual(next(csv.reader(f)), ["Seconds", "Opening", "Width"])
            original = (take / "raw_motion.npz").read_bytes()
            cli("--output", take, "--reprocess", "--identity", "dynamic", "--smooth", "0",
                "--intensity", ".5", ZURA_FACE_OFFLINE="1")
            self.assertEqual((take / "raw_motion.npz").read_bytes(), original)
            with np.load(take / "motion.npz") as motion, np.load(take / "raw_motion.npz") as raw:
                np.testing.assert_allclose(motion["expression"], raw["expression"] * .5)
                np.testing.assert_allclose(motion["identity"], raw["identity"])


if __name__ == "__main__":
    unittest.main()
