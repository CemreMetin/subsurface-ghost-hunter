import unittest

import numpy as np

from benchmarks.a3_real_sites import B, RAW_BANDS, metric_maps
from benchmarks.v7_prototype import (
    MIN_PARCEL_PX,
    boundary_pixels,
    dry_candidates,
    inject_blob,
    nearest_parcel,
    parcel_z,
    segment_parcels,
    v7_detect,
)


def _fields(seed: int = 0, t: int = 5, size: int = 256) -> np.ndarray:
    """Two fields split at x = 128 whose crops swap every year, plus pixel noise."""
    rng = np.random.default_rng(seed)
    raw = np.empty((t, len(RAW_BANDS), size, size), np.float32)
    base = {"B01": 0.08, "B02": 0.09, "B03": 0.12, "B04": 0.12, "B05": 0.16, "B06": 0.25, "B07": 0.28,
            "B08": 0.30, "B8A": 0.31, "B09": 0.30, "B11": 0.28, "B12": 0.20}
    for y in range(t):
        for name, v in base.items():
            raw[y, B[name]] = v * (1 + rng.normal(0, 0.02, (size, size)))
        green_side = slice(0, 128) if y % 2 else slice(128, size)
        raw[y, B["B08"], :, green_side] *= 1.4
        raw[y, B["B04"], :, green_side] *= 0.7
    return raw


class TestV7Prototype(unittest.TestCase):
    def test_parcels_split_fields_and_drop_tiny_islands(self) -> None:
        ndvi = metric_maps(_fields())["NDVI"]
        ndvi[:, 40:50, 40:50] += 0.3  # 100 px island, far below MIN_PARCEL_PX
        labels = segment_parcels(ndvi, None)
        self.assertGreaterEqual(len([i for i in np.unique(labels) if i > 0]), 2)
        self.assertNotEqual(labels[20, 60], labels[20, 200])
        # The island never becomes a parcel of its own: unassigned or part of the field around it.
        self.assertTrue(set(np.unique(labels[42:48, 42:48])) <= {0, int(labels[70, 30])})
        self.assertLess(100, MIN_PARCEL_PX)

    def test_parcel_z_cancels_crop_differences_between_fields(self) -> None:
        raw = _fields()
        maps = metric_maps(raw)
        labels = segment_parcels(maps["NDVI"], None)
        z = parcel_z(maps["NDVI"], labels, np.ones((256, 256), bool))
        self.assertLess(abs(float(np.median(z[:, 60:200, 20:100]))), 0.3)
        self.assertLess(abs(float(np.median(z[:, 60:200, 160:240]))), 0.3)

    def test_injection_is_rgb_invisible_and_dry(self) -> None:
        raw = _fields()
        inj = inject_blob(raw, np.random.default_rng(1), (128.0, 128.0), 20.0, 0.2, active_years=5)
        for band in ("B02", "B03", "B04"):
            np.testing.assert_array_equal(inj[:, B[band]], raw[:, B[band]])
        dndmi = metric_maps(inj)["NDMI"][:, 128, 128] - metric_maps(raw)["NDMI"][:, 128, 128]
        self.assertTrue((dndmi < -0.05).all())

    def test_buried_blob_across_a_field_edge_is_found_and_clean_tile_is_quiet(self) -> None:
        raw = _fields()
        clean, _ = v7_detect(raw, None, None)
        self.assertEqual(dry_candidates(clean, True), [])

        labels = segment_parcels(metric_maps(raw)["NDVI"], None)
        self.assertGreater(len(boundary_pixels(labels, 30)), 0)
        inj = inject_blob(raw, np.random.default_rng(2), (128.0, 128.0), 160 / 7.8125, 0.15, active_years=5)
        blobs, _ = v7_detect(inj, None, None)
        top = dry_candidates(blobs, True)
        self.assertTrue(top)
        self.assertLess(abs(top[0].x - 128) + abs(top[0].y - 128), 20)
        self.assertEqual(top[0].sign, -1)
        self.assertGreaterEqual(top[0].crossing, 2)
        self.assertLess(abs(top[0].rgb_z), 1.2)  # invisible in RGB, so the veto keeps it

        edge = inject_blob(raw, np.random.default_rng(3), (10.0, 128.0), 160 / 7.8125, 0.15, active_years=5)
        self.assertTrue(all(b.edge for b in v7_detect(edge, None, None)[0] if b.sign == -1))

    def test_nearest_parcel_fills_strips_from_the_closest_field(self) -> None:
        labels = np.zeros((20, 20), np.int32)
        labels[:, :8] = 7
        labels[:, 12:] = 3
        owner = nearest_parcel(labels)
        self.assertTrue((owner[:, 8] == 7).all())
        self.assertTrue((owner[:, 11] == 3).all())
        self.assertTrue((owner > 0).all())


if __name__ == "__main__":
    unittest.main()
