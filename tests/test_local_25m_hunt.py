import unittest

import numpy as np

from tools.local_25m_hunt import (
    extract_compact_blobs,
    priority_rank_score,
    robust_local_z,
    unsigned_sign_pure_persistence,
)


class TestLocal25mHunt(unittest.TestCase):
    def test_unsigned_sign_pure_persistence_keeps_both_signs_rejects_flips(self):
        # 3 dates: pixel (1,1) is +3.0 all 3 dates (dry tell),
        # pixel (2,2) is -3.5 all 3 dates (Kizil Hoyuk green steppe ring),
        # pixel (3,3) flips +3.0 / -3.0 / +3.0 (crop rotation) -> net = 1 < 2.
        z1 = np.zeros((5, 5), dtype=np.float32)
        z2 = np.zeros((5, 5), dtype=np.float32)
        z3 = np.zeros((5, 5), dtype=np.float32)
        z1[1, 1], z2[1, 1], z3[1, 1] = 3.0, 3.2, 2.8
        z1[2, 2], z2[2, 2], z3[2, 2] = -3.5, -3.1, -3.4
        z1[3, 3], z2[3, 3], z3[3, 3] = 3.0, -3.0, 2.9

        net, mean_abs, sign = unsigned_sign_pure_persistence([z1, z2, z3], z_thresh=2.2)
        self.assertEqual(int(net[1, 1]), 3)
        self.assertEqual(int(sign[1, 1]), 1)
        self.assertEqual(int(net[2, 2]), 3)
        self.assertEqual(int(sign[2, 2]), -1)
        self.assertEqual(int(net[3, 3]), 1)
        self.assertGreater(float(mean_abs[2, 2]), 3.0)

    def test_mean_abs_z_not_diluted_by_quiet_dates(self):
        # +3, +3 on two dates and quiet on two more: still a persistent anomaly, mean over agreeing dates only.
        zs = [np.full((3, 3), v, dtype=np.float32) for v in (3.0, 3.0, 0.2, 0.1)]
        net, mean_abs, sign = unsigned_sign_pure_persistence(zs, z_thresh=2.2)
        self.assertEqual(int(net[1, 1]), 2)
        self.assertAlmostEqual(float(mean_abs[1, 1]), 3.0, places=4)
        # Opposite-sign date does not count towards the mean either.
        zs = [np.full((3, 3), v, dtype=np.float32) for v in (3.0, 3.0, 3.0, -4.0)]
        _, mean_abs, _ = unsigned_sign_pure_persistence(zs, z_thresh=2.2)
        self.assertAlmostEqual(float(mean_abs[1, 1]), 3.0, places=4)

    def test_extract_compact_blobs_detects_mound_rejects_long_canal(self):
        h, w = 120, 120  # 600m x 600m at 5 m/px
        net = np.zeros((h, w), dtype=np.int16)
        abs_z = np.zeros((h, w), dtype=np.float32)
        sign = np.zeros((h, w), dtype=np.int8)

        # Circular mound: radius 10 px = 100 m diameter
        yy, xx = np.mgrid[0:h, 0:w]
        mound = ((xx - 40) ** 2 + (yy - 40) ** 2) <= 10 ** 2
        net[mound] = 3
        abs_z[mound] = 3.2
        sign[mound] = -1

        # Long thin linear canal/road: 4 px wide x 90 px long (elongation >> 2.4)
        net[85:89, 10:100] = 3
        abs_z[85:89, 10:100] = 4.0
        sign[85:89, 10:100] = 1

        blobs = extract_compact_blobs(net, abs_z, sign, px_m=5.0, min_dates=2)
        self.assertEqual(len(blobs), 1)
        self.assertAlmostEqual(blobs[0]["cx"], 40.0, delta=1.5)
        self.assertAlmostEqual(blobs[0]["cy"], 40.0, delta=1.5)
        self.assertEqual(blobs[0]["sign"], -1)
        self.assertGreater(blobs[0]["circularity"], 0.7)

    def test_priority_rank_score_boosts_corona_road_and_station_window(self):
        base = priority_rank_score(2.8, 0.8, 2, None, 10.0, [], 1.0)
        boosted = priority_rank_score(2.8, 0.8, 2, 3.0, 0.5, ["Tracias"], 4.5)
        self.assertGreater(boosted, base + 2.0)

    def test_robust_local_z_highlights_isolated_disk(self):
        arr = np.full((128, 128), 0.2, dtype=np.float32)
        yy, xx = np.mgrid[0:128, 0:128]
        arr[((xx - 64) ** 2 + (yy - 64) ** 2) <= 8 ** 2] = 0.6
        z = robust_local_z(arr, blur_sigma_px=20.0)
        self.assertGreater(float(z[64, 64]), 3.0)


if __name__ == "__main__":
    unittest.main()
