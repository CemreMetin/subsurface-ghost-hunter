import unittest

import numpy as np

from benchmarks.injection_recovery import (
    fp_per_100km2,
    run_completeness,
    run_false_positive,
    structure_coverage,
    synthetic_background,
)


class TestInjectionRecoveryBenchmark(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Single-field control backgrounds isolate the detector's own sensitivity from clutter vetos.
        cls.backgrounds = [synthetic_background(seed, clutter=False) for seed in range(3)]
        cls.fp = run_false_positive(cls.backgrounds, tile_km=2.0)

    def test_fp_per_100km2_normalisation(self) -> None:
        self.assertAlmostEqual(fp_per_100km2(3, 8, 2.0), 9.375)  # 3 FP over 32 km²
        self.assertEqual(fp_per_100km2(0, 0, 2.0), 0.0)
        self.assertAlmostEqual(self.fp.fp_per_100km2, fp_per_100km2(self.fp.n_fp, 3, 2.0))
        self.assertEqual(self.fp.n_fp, sum(len(c) for c in self.fp.baseline_centers))

    def test_structure_coverage_is_fractional_and_sized(self) -> None:
        cov = structure_coverage((256, 256), (128.3, 127.6), size_px=18.0, angle_deg=33.0, wall_px=1.5)
        self.assertTrue(np.all((cov >= 0.0) & (cov <= 1.0)))
        self.assertTrue(np.any((cov > 0.0) & (cov < 1.0)))  # anti-aliased sub-pixel edges
        ys, xs = np.nonzero(cov > 0.0)
        self.assertLessEqual(np.hypot(xs - 128.3, ys - 127.6).max(), 18.0 * 0.75 + 2.0)

    def test_small_weak_structures_missed_large_strong_recovered(self) -> None:
        recovery, counts = run_completeness(
            self.backgrounds, self.fp, sizes_m=[30.0, 140.0], contrasts=[0.04, 0.25],
            trials=6, active_years=4, tile_km=2.0, seed=1,
        )
        self.assertTrue(np.all(counts == 6))
        self.assertLessEqual(recovery[0, 0], 0.2)  # 30 m at dNDVI 0.04: below the detection limit
        self.assertGreaterEqual(recovery[1, 1], 0.6)  # 140 m at dNDVI 0.25: clearly recovered


if __name__ == "__main__":
    unittest.main()
