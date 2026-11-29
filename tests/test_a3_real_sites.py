import math
import unittest
from datetime import datetime, timezone

import numpy as np

from benchmarks.a3_real_sites import (
    B,
    RAW_BANDS,
    TC_COEFFS,
    cohens_d,
    contrast_summary,
    metric_maps,
    ring_masks,
    ring_z,
    season_years,
    site_bbox,
    v6_stack,
)


def _raw(t: int = 5, h: int = 64, w: int = 64) -> np.ndarray:
    raw = np.full((t, len(RAW_BANDS), h, w), 0.15, dtype=np.float32)
    raw[:, B["B08"]] = 0.35
    raw[:, B["B04"]] = 0.10
    return raw


class TestA3RealSites(unittest.TestCase):
    def test_site_bbox_is_two_km_square(self) -> None:
        min_lon, min_lat, max_lon, max_lat = site_bbox(38.0, 34.0)
        height_km = (max_lat - min_lat) * 111.32
        width_km = (max_lon - min_lon) * 111.32 * math.cos(math.radians(38.0))
        self.assertAlmostEqual(height_km, 2.0, places=3)
        self.assertAlmostEqual(width_km, 2.0, places=3)

    def test_season_years_wait_for_window_to_close(self) -> None:
        autumn = ("09-15", "11-10")
        self.assertEqual(season_years(autumn, 5, datetime(2026, 11, 29, tzinfo=timezone.utc)), [2022, 2023, 2024, 2025, 2026])
        self.assertEqual(season_years(autumn, 5, datetime(2026, 10, 1, tzinfo=timezone.utc))[-1], 2025)

    def test_tasseled_cap_covers_every_band(self) -> None:
        for coeffs in TC_COEFFS.values():
            self.assertEqual(coeffs.shape, (len(RAW_BANDS),))
        self.assertAlmostEqual(TC_COEFFS["TCW"][B["B11"]], -0.7701)

    def test_metric_and_v6_stack_formulas(self) -> None:
        raw = _raw()
        raw[0, :, 0, 0] = np.nan
        maps = metric_maps(raw)
        self.assertAlmostEqual(float(maps["NDVI"][1, 5, 5]), (0.35 - 0.10) / 0.45, places=5)
        self.assertTrue(np.isnan(maps["TCB"][0, 0, 0]))
        stack = v6_stack(raw)
        self.assertEqual(stack.shape, (5, 7, 64, 64))
        self.assertAlmostEqual(float(stack[1, 3, 5, 5]), (0.35 - 0.10) / 0.45, places=5)
        self.assertEqual(float(stack[0, 3, 0, 0]), -9999.0)

    def test_contrast_sign_and_net_persistence(self) -> None:
        raw = _raw(h=128, w=128) + np.random.default_rng(0).normal(0, 0.01, (5, len(RAW_BANDS), 128, 128))
        core, ring = ring_masks(10.0, (128, 128))
        for t in range(4):  # NDVI drop over the core in 4 of 5 years
            raw[t, B["B08"]][core] -= 0.08
        r = contrast_summary(metric_maps(raw.astype(np.float32)), core, ring)["NDVI"]
        self.assertLess(r["d"], -1.0)
        self.assertLess(r["z"], -1.0)
        self.assertAlmostEqual(r["d_net"], 0.8)
        self.assertAlmostEqual(r["z_net"], 0.8)
        self.assertEqual(len(r["yearly_z"]), 5)

    def test_ring_z_ignores_an_odd_parcel_that_inflates_cohens_d(self) -> None:
        rng = np.random.default_rng(1)
        core = rng.normal(0.30, 0.01, 400)
        ring = rng.normal(0.40, 0.01, 2000)
        ring[:300] = 0.90  # one bright irrigated field in the ring
        self.assertGreater(abs(ring_z(core, ring)), 5.0 * abs(cohens_d(core, ring)))


if __name__ == "__main__":
    unittest.main()
