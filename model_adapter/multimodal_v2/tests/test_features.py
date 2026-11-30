import tempfile
import unittest
from pathlib import Path

import numpy as np

import main


class FeatureTests(unittest.TestCase):
    def test_electrical_features(self):
        values = np.asarray([1.0, 2.0, 3.0])
        result = main.electrical_features(values, "x")
        self.assertAlmostEqual(result["x_mean"], 2.0)
        self.assertAlmostEqual(result["x_peak_to_peak"], 2.0)
        self.assertAlmostEqual(result["x_rms"], np.sqrt(14.0 / 3.0))

    def test_sequence_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "valid.csv"
            path.write_text("Current,Voltage,Sound\n1,2,3\n4,5,6\n", encoding="utf-8")
            result = main.read_sequence(path)
            self.assertEqual(set(result), {"Current", "Voltage", "Sound"})
            self.assertEqual(len(result["Current"]), 2)

    def test_sound_features_are_finite(self):
        values = np.sin(2 * np.pi * 1000 * np.arange(2000) / 10000)
        result = main.sound_features(values, 10000.0)
        self.assertEqual(set(result), set(main.SOUND_FEATURES))
        self.assertTrue(all(np.isfinite(value) for value in result.values()))

    def test_discovers_arbitrary_single_names(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = root / "任意图片名称.jpg"
            sequence = root / "任意序列名称.csv"
            image.touch()
            sequence.touch()
            self.assertEqual(main.discover_inputs(root), (image, sequence))

    def test_prefers_unique_matching_stem(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("旧图.png", "218.png", "旧序列.csv", "218.csv"):
                (root / name).touch()
            self.assertEqual(main.discover_inputs(root), (root / "218.png", root / "218.csv"))


if __name__ == "__main__":
    unittest.main()
