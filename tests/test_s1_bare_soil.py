import unittest

import numpy as np

from benchmarks.s1_bare_soil import N, auc, composites, masks, recall_at_fpr, score


def scene(bare_core: bool, veg: float = 0.4) -> dict:
    """Vegetated field everywhere; optionally a bare, dry core disc (a ploughed mound)."""
    core, _ = masks()
    red = np.full((N, N), 0.08, np.float32)
    nir = np.full((N, N), 0.08 * (1 + veg) / (1 - veg), np.float32)
    swir = np.full((N, N), 0.20, np.float32)
    blue = np.full((N, N), 0.06, np.float32)
    if bare_core:
        red[core], nir[core], swir[core], blue[core] = 0.20, 0.24, 0.34, 0.12
    rng = np.random.default_rng(0)
    noise = lambda a: a * (1 + 0.01 * rng.standard_normal(a.shape))  # noqa: E731
    return {"blue": noise(blue), "red": noise(red), "nir": noise(nir), "swir16": noise(swir),
            "scl": np.full((N, N), 4.0, np.float32)}


class TestS1(unittest.TestCase):
    def test_bare_dry_core_scores_positive(self):
        comp = composites([scene(True), scene(True)])
        self.assertGreater(score(comp["all"]), 2.0)

    def test_uniform_field_scores_near_zero(self):
        comp = composites([scene(False), scene(False)])
        self.assertLess(abs(score(comp["all"])), 1.0)

    def test_bare_composite_drops_vegetated_pixels(self):
        comp = composites([scene(False)])
        core, ring = masks()
        self.assertTrue(np.isnan(comp["bare"]["BSI"][ring]).all())

    def test_cloud_pixels_are_ignored(self):
        s = scene(True)
        s["scl"][:] = 9.0
        comp = composites([s])
        self.assertTrue(np.isnan(comp["all"]["BSI"]).all())

    def test_auc_and_recall(self):
        self.assertEqual(auc([3, 4], [1, 2]), 1.0)
        self.assertEqual(auc([1], [1]), 0.5)
        self.assertEqual(recall_at_fpr([5, 6], list(range(100))), 0.0)
        self.assertEqual(recall_at_fpr([200], list(range(100))), 1.0)


if __name__ == "__main__":
    unittest.main()
