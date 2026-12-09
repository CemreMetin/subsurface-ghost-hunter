import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import rasterio
import requests
from rasterio.transform import from_origin

from pipeline import dem
from pipeline.dem import find_mounds_in_array, load_dem, pad_bbox, tile_name, tile_url

ARCSEC = 1.0 / 3600.0
LAT0, LON0 = 38.05, 34.0  # north-west corner of the synthetic scene


def _no_network(*_a, **_k):
    raise AssertionError("network call in an offline test")


def _scene(h: int = 220, w: int = 300, seed: int = 0):
    """Flat plain with a gentle tilt and 0.3 m noise, a 6 m tell, a steep 24 m cone and a 25 deg ridge."""
    rng = np.random.default_rng(seed)
    tf = from_origin(LON0, LAT0, ARCSEC, ARCSEC)
    dx = ARCSEC * dem.M_PER_DEG * math.cos(math.radians(LAT0 - h * ARCSEC / 2))
    dy = ARCSEC * dem.M_PER_DEG
    yy, xx = np.mgrid[0:h, 0:w]
    xm, ym = xx * dx, yy * dy
    z = 1000.0 + 0.002 * xm + rng.normal(0.0, 0.3, (h, w))

    def at(r, c):
        return np.hypot(xm - c * dx, ym - r * dy)

    tell = (60, 60)
    z += 6.0 * np.exp(-0.5 * (at(*tell) / 60.0) ** 2)
    cone = (160, 60)
    z += np.maximum(0.0, 24.0 - 0.6 * at(*cone))
    ridge_c = 240
    z += np.maximum(0.0, 300.0 - math.tan(math.radians(25)) * np.abs(xm - ridge_c * dx))
    return z.astype(np.float32), tf, dict(tell=tell, cone=cone), (dx, dy)


def _latlon(tf, rc):
    lon, lat = tf @ (rc[1] + 0.5, rc[0] + 0.5)
    return lat, lon


class TestDemMounds(unittest.TestCase):
    def setUp(self) -> None:
        for target in ("requests.get", "requests.post"):
            p = mock.patch(target, side_effect=_no_network)
            p.start()
            self.addCleanup(p.stop)

    def test_detrend_finds_tell_on_tilted_fan(self) -> None:
        h, w = 160, 160
        tf = from_origin(LON0, LAT0, ARCSEC, ARCSEC)
        dx = ARCSEC * dem.M_PER_DEG * math.cos(math.radians(LAT0 - h * ARCSEC / 2))
        dy = ARCSEC * dem.M_PER_DEG
        yy, xx = np.mgrid[0:h, 0:w]
        xm, ym = xx * dx, yy * dy
        rng = np.random.default_rng(1)
        z = 1000.0 + 0.03 * xm + rng.normal(0.0, 0.3, (h, w))  # 3% fan slope: raw ring SD ~7 m
        z += 6.0 * np.exp(-0.5 * (np.hypot(xm - 80 * dx, ym - 80 * dy) / 60.0) ** 2)
        z = z.astype(np.float32)
        tlat, tlon = _latlon(tf, (80, 80))

        def near(ms):
            return [m for m in ms if math.hypot((m["lat"] - tlat) * dem.M_PER_DEG, (m["lon"] - tlon) * dx / ARCSEC) < 90]

        self.assertFalse(near(find_mounds_in_array(z, tf)))
        found = near(find_mounds_in_array(z, tf, detrend=True))
        self.assertTrue(found)
        self.assertLess(found[0]["plain_sd_m"], 1.0)
        self.assertGreater(found[0]["height_m"], 4.0)

    def test_exclude_mask_drops_peak_on_masked_pixels(self) -> None:
        z, tf, where, _ = _scene()
        tlat, tlon = _latlon(tf, where["tell"])

        def has_tell(ms):
            return any(abs(m["lat"] - tlat) < 3 * ARCSEC and abs(m["lon"] - tlon) < 3 * ARCSEC for m in ms)

        self.assertTrue(has_tell(find_mounds_in_array(z, tf)))
        roof = np.zeros(z.shape, bool)
        r, c = where["tell"]
        roof[r - 4 : r + 5, c - 4 : c + 5] = True  # a built-up block over the top of the tell
        self.assertFalse(has_tell(find_mounds_in_array(z, tf, exclude=roof)))

    def test_tile_names_follow_glo30_convention(self) -> None:
        self.assertEqual(tile_name(38, 34), "N38_00_E034_00")
        self.assertEqual(tile_name(-1, -71), "S01_00_W071_00")
        self.assertEqual(
            tile_url(38, 34),
            "https://copernicus-dem-30m.s3.eu-central-1.amazonaws.com/Copernicus_DSM_COG_10_N38_00_E034_00_DEM/"
            "Copernicus_DSM_COG_10_N38_00_E034_00_DEM.tif",
        )

    def test_plain_tell_found_cone_and_ridge_rejected(self) -> None:
        z, tf, feats, (dx, dy) = _scene()
        found = find_mounds_in_array(z, tf)
        tlat, tlon = _latlon(tf, feats["tell"])
        clat, clon = _latlon(tf, feats["cone"])

        def dist(m, lat, lon):
            return math.hypot((m["lat"] - lat) * dem.M_PER_DEG, (m["lon"] - lon) * dx / ARCSEC)

        tells = [m for m in found if dist(m, tlat, tlon) < 60]
        self.assertEqual(len(tells), 1, found)
        t = tells[0]
        self.assertAlmostEqual(t["height_m"], 6.0, delta=1.2)
        self.assertLess(t["plain_sd_m"], 2.0)
        self.assertLess(t["max_slope_deg"], 17.0)
        self.assertGreater(t["prominence_z"], 2.0)
        self.assertEqual(t["dem_patch"].shape, (dem.PATCH_PX, dem.PATCH_PX))
        self.assertTrue({"lat", "lon", "height_m", "plain_sd_m", "prominence_z", "max_slope_deg", "dem_patch",
                         "dome_px", "elongation", "fill_ratio"} <= set(t))
        self.assertGreaterEqual(t["dome_px"], 14)
        self.assertLess(t["elongation"], 1.6)
        self.assertGreater(t["fill_ratio"], 0.1)
        # The cone is 24 m high on a flat ring; with the dome filters off only the slope mask rejects it.
        self.assertFalse([m for m in found if dist(m, clat, clon) < 120])
        no_dome = dict(min_dome_px=1, min_fill_ratio=-1.0, max_elongation=1e9)
        self.assertFalse([m for m in find_mounds_in_array(z, tf, **no_dome) if dist(m, clat, clon) < 120])
        loose = find_mounds_in_array(z, tf, max_slope_deg=60.0, **no_dome)
        self.assertTrue([m for m in loose if dist(m, clat, clon) < 120])
        # Nothing on the 25 deg ridge.
        ridge_lon = (tf @ (240.5, 0))[0]
        self.assertFalse([m for m in found if abs(m["lon"] - ridge_lon) * dx / ARCSEC < 700])

    def test_dome_geometry_rejects_pylon_and_canal_bank(self) -> None:
        rng = np.random.default_rng(3)
        h, w = 200, 200
        tf = from_origin(LON0, LAT0, ARCSEC, ARCSEC)
        dx = ARCSEC * dem.M_PER_DEG * math.cos(math.radians(LAT0 - h * ARCSEC / 2))
        z = 1000.0 + rng.normal(0.0, 0.2, (h, w))
        z[50, 50] += 10.0  # pylon: one 30 m pixel
        z[140:142, 20:180] += 5.0  # canal bank: ~60 m wide, ~3.9 km long, crosses the 300 m dome disc
        z = z.astype(np.float32)
        no_dome = dict(min_dome_px=1, min_fill_ratio=-1.0, max_elongation=1e9)

        def near(found, r, c, tol_m=100):
            lat, lon = _latlon(tf, (r, c))
            return [m for m in found if math.hypot((m["lat"] - lat) * dem.M_PER_DEG, (m["lon"] - lon) * dx / ARCSEC) < tol_m]

        def on_bank(found):
            lat, _ = _latlon(tf, (140.5, 0))
            return [m for m in found if abs(m["lat"] - lat) * dem.M_PER_DEG < 60]

        loose = find_mounds_in_array(z, tf, **no_dome)
        self.assertTrue(near(loose, 50, 50))
        self.assertTrue(on_bank(loose))
        self.assertGreater(on_bank(loose)[0]["elongation"], 2.5)
        self.assertLessEqual(near(loose, 50, 50)[0]["dome_px"], 4)
        strict = find_mounds_in_array(z, tf)
        self.assertFalse(near(strict, 50, 50))
        self.assertFalse(on_bank(strict))
        self.assertFalse(on_bank(find_mounds_in_array(z, tf, min_dome_px=1, min_fill_ratio=-1.0)))  # elongation alone

    def test_bbox_filter_and_min_separation(self) -> None:
        z, tf, feats, _ = _scene()
        tlat, tlon = _latlon(tf, feats["tell"])
        outside = (tlon + 0.01, tlat - 0.01, tlon + 0.02, tlat + 0.01)
        self.assertFalse([m for m in find_mounds_in_array(z, tf, bbox=outside) if abs(m["lat"] - tlat) < 0.001
                          and abs(m["lon"] - tlon) < 0.001])
        found = find_mounds_in_array(z, tf, min_height_m=0.5)
        for i, a in enumerate(found):
            for b in found[i + 1:]:
                d = math.hypot((a["lat"] - b["lat"]) * dem.M_PER_DEG,
                               (a["lon"] - b["lon"]) * dem.M_PER_DEG * math.cos(math.radians(a["lat"])))
                self.assertGreaterEqual(d, 449.0)

    def test_load_dem_mosaics_tiles_across_a_degree_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            n = 60  # coarse 1-degree tiles are enough to check the mosaic
            for lon_i, value in ((33, 100.0), (34, 200.0)):
                path = cache / f"{tile_name(38, lon_i)}.tif"
                with rasterio.open(path, "w", driver="GTiff", width=n, height=n, count=1, dtype="float32",
                                   crs="EPSG:4326", transform=from_origin(lon_i, 39, 1.0 / n, 1.0 / n)) as dst:
                    dst.write(np.full((1, n, n), value, np.float32))
            (cache / f"{tile_name(37, 33)}.missing").touch()
            (cache / f"{tile_name(37, 34)}.missing").touch()
            arr, tf = load_dem((33.9, 38.4, 34.1, 38.6), cache)
            self.assertEqual(arr.shape, (12, 12))
            self.assertTrue(np.all(arr[:, :6] == 100.0) and np.all(arr[:, 6:] == 200.0))
            self.assertAlmostEqual(tf.c, 33.9, places=6)
            self.assertRaises(dem.DemError, load_dem, (33.1, 37.1, 33.2, 37.2), cache)

    def test_missing_tile_403_is_cached_as_sea(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            resp = mock.Mock(status_code=403, ok=False)
            with mock.patch("pipeline.dem.requests.get", return_value=resp) as get:
                self.assertIsNone(dem.fetch_tile(40, 10, Path(tmp)))
                self.assertIsNone(dem.fetch_tile(40, 10, Path(tmp)))
            self.assertEqual(get.call_count, 1)

    def test_pad_bbox_is_metric(self) -> None:
        b = pad_bbox((34.0, 38.0, 34.1, 38.1), 800.0)
        self.assertAlmostEqual((38.0 - b[1]) * dem.M_PER_DEG, 800.0, places=3)
        self.assertAlmostEqual((34.0 - b[0]) * dem.M_PER_DEG * math.cos(math.radians(38.05)), 800.0, places=3)


if __name__ == "__main__":
    unittest.main()
