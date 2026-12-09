import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import rasterio
from rasterio.transform import from_origin

from pipeline.dem import DemError
from pipeline.worldcover import WC_URL, landcover_fractions, landcover_veto, nonrural_mask, tile_name

RES = 1.0 / 12000.0  # WorldCover pixel, ~9 m


def _no_network(*_a, **_k):
    raise AssertionError("network call in an offline test")


class TestWorldCover(unittest.TestCase):
    def setUp(self) -> None:
        for target in ("requests.get", "requests.post"):
            p = mock.patch(target, side_effect=_no_network)
            p.start()
            self.addCleanup(p.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name)

    def _tile(self, lat0: int, lon0: int, origin_lat: float, origin_lon: float, cls: np.ndarray) -> None:
        path = self.cache / tile_name(lat0 + 0.5, lon0 + 0.5)
        with rasterio.open(path, "w", driver="GTiff", width=cls.shape[1], height=cls.shape[0], count=1, dtype="uint8",
                           crs="EPSG:4326", transform=from_origin(origin_lon, origin_lat, RES, RES), nodata=0) as dst:
            dst.write(cls[None])

    def test_tile_names_use_three_degree_grid(self) -> None:
        self.assertEqual(tile_name(37.9, 34.6), "ESA_WorldCover_10m_2021_v200_N36E033_Map.tif")
        self.assertEqual(tile_name(-0.5, -70.2), "ESA_WorldCover_10m_2021_v200_S03W072_Map.tif")
        self.assertEqual(WC_URL.format(name=tile_name(37.9, 34.6)),
                         "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/"
                         "ESA_WorldCover_10m_2021_v200_N36E033_Map.tif")

    def test_core_fractions(self) -> None:
        # 200 x 200 px window of cropland with a built-up block in the west half of the centre and trees east.
        n = 200
        cls = np.full((n, n), 40, np.uint8)
        cls[:, :100] = np.where(np.abs(np.arange(n) - 100)[:, None] < 30, 50, 40)[:, :100]
        cls[80:120, 100:115] = 10
        top, left = 38.0 + n * RES / 2, 34.5 - n * RES / 2
        self._tile(36, 33, top, left, cls)
        f = landcover_fractions(38.0, 34.5, 120.0, self.cache)
        self.assertAlmostEqual(sum(f[k] for k in ("built_frac", "tree_frac", "rural_frac")), 1.0, places=6)
        self.assertGreater(f["built_frac"], 0.2)
        self.assertGreater(f["tree_frac"], 0.05)
        self.assertEqual(f["water_frac"], 0.0)
        # Shrinking the disc to 30 m keeps it inside the built-up/tree boundary columns only.
        small = landcover_fractions(38.0, 34.5 - 15 * RES, 30.0, self.cache)
        self.assertGreater(small["built_frac"], 0.9)

    def test_landcover_veto_fails_closed(self) -> None:
        rural = {"built_frac": 0.0, "tree_frac": 0.05, "water_frac": 0.0}
        self.assertIsNone(landcover_veto(rural, 0.15, 0.20, 0.25))
        self.assertEqual(landcover_veto({**rural, "built_frac": 0.4}, 0.15, 0.20, 0.25), "BUILT_WC")
        self.assertEqual(landcover_veto({**rural, "water_frac": 0.3}, 0.15, 0.20, 0.25), "WATER_WC")
        self.assertEqual(landcover_veto({**rural, "tree_frac": 0.3}, 0.15, 0.20, 0.25), "TREE_WC")
        # The old sweep read wc.get("built") and NaN compares False: both must now veto, not pass.
        self.assertEqual(landcover_veto({"built": 0.9}, 0.15, 0.20, 0.25), "WC_UNAVAILABLE")
        self.assertEqual(landcover_veto({**rural, "built_frac": float("nan")}, 0.15, 0.20, 0.25), "WC_UNAVAILABLE")

    def test_nonrural_mask_on_dem_grid(self) -> None:
        n = 360  # 0.03 deg of WorldCover: west third built-up, a lake in the south-east corner
        cls = np.full((n, n), 40, np.uint8)
        cls[:, :120] = 50
        cls[300:, 300:] = 80
        top, left = 38.0, 34.5
        self._tile(36, 33, top, left, cls)
        arc = 1.0 / 3600.0  # GLO-30 grid over the same 0.03 deg square
        tf = from_origin(left, top, arc, arc)
        mask = nonrural_mask(tf, (108, 108), cache_dir=self.cache)
        self.assertTrue(mask[:, :30].all())
        self.assertFalse(mask[:80, 50:].any())
        self.assertTrue(mask[95:, 95:].all())
        (self.cache / tile_name(0.5, 10.5)).with_suffix(".missing").touch()  # known-absent tile, no download
        with self.assertRaises(DemError):
            nonrural_mask(from_origin(10.5, 1.0, arc, arc), (10, 10), cache_dir=self.cache)

    def test_missing_tile_gives_nan(self) -> None:
        for lat0 in (36,):
            (self.cache / tile_name(lat0 + 0.5, 33.5)).with_suffix(".missing").touch()
        f = landcover_fractions(37.0, 34.0, 120.0, self.cache)
        self.assertTrue(all(math.isnan(v) for v in f.values()))


if __name__ == "__main__":
    unittest.main()
