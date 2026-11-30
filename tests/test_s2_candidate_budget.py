import unittest

import numpy as np

from benchmarks.s2_candidate_budget import peaks, recall, select, zmap


class TestS2(unittest.TestCase):
    def test_zmap_bright_disc_peaks_at_centre(self):
        rng = np.random.default_rng(0)
        img = 0.2 + 0.01 * rng.standard_normal((101, 101)).astype(np.float32)
        yy, xx = np.mgrid[0:101, 0:101]
        img[np.hypot(yy - 50, xx - 50) <= 4] += 0.1
        z = zmap(img)
        r, c, s = peaks(z)[0]
        self.assertLessEqual(abs(r - 50) + abs(c - 50), 2)
        self.assertGreater(s, 3)

    def test_zmap_ignores_nan_holes(self):
        img = np.full((81, 81), 0.2, np.float32)
        img[:, :10] = np.nan
        self.assertFalse(np.isfinite(zmap(img)[:, :3]).any())

    def test_select_alternates_and_dedupes(self):
        dem = [{"lat": 38.0, "lon": 34.0}, {"lat": 38.1, "lon": 34.0}]
        spec = [{"lat": 38.0, "lon": 34.0001}, {"lat": 38.2, "lon": 34.0}]
        out = select(dem, spec, 3)
        self.assertEqual(len(out), 3)
        self.assertEqual(recall(out, [{"lat": 38.2, "lon": 34.0}]), 1)


if __name__ == "__main__":
    unittest.main()
