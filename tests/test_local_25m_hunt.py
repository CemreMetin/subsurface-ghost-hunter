import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
from rasterio.transform import Affine

sys.path.insert(0, str(Path(__file__).parent))
from gk2_fixtures import X0, Y0, UTM, bbox_lonlat, utm_to_lonlat, write_scene  # noqa: E402

import tools.local_25m_hunt as hunt  # noqa: E402
from pipeline.dem import DemError  # noqa: E402
from core.crypto import decrypt_coords  # noqa: E402
from pipeline.gokturk import ensure_extracted, index_bundle  # noqa: E402
from tools.local_25m_hunt import (  # noqa: E402
    HuntError,
    extract_compact_blobs,
    independent_epochs,
    merge_channel_blobs,
    mosaic_date,
    priority_rank_score,
    robust_local_z,
    scan_bbox,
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

        # allowed_sign=-1 keeps dry/negative mound, allowed_sign=+1 rejects it
        self.assertEqual(len(extract_compact_blobs(net, abs_z, sign, px_m=5.0, min_dates=2, allowed_sign=-1)), 1)
        self.assertEqual(len(extract_compact_blobs(net, abs_z, sign, px_m=5.0, min_dates=2, allowed_sign=1)), 0)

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

    def test_robust_local_z_no_false_edge_band_at_swath_nodata(self):
        # Regional gradient + noise + a rotated nodata wedge, as on a diagonal GÖKTÜRK-2 swath edge.
        rng = np.random.default_rng(0)
        yy, xx = np.mgrid[0:600, 0:600].astype(np.float32)
        arr = 0.30 + 0.0004 * xx + rng.normal(0, 0.01, (600, 600)).astype(np.float32)
        arr[xx + 0.6 * yy > 700] = np.nan
        z = robust_local_z(arr, 30.0)
        dist = cv2.distanceTransform(np.isfinite(arr).astype(np.uint8), cv2.DIST_L2, 5)
        band = (dist > 0) & (dist <= 60) & np.isfinite(z)
        interior = dist > 150
        self.assertLess(float(np.mean(np.abs(z[band]) >= 2.2)), 0.08)  # was 0.28 with median filling
        self.assertLess(float(np.mean(np.abs(z[interior]) >= 2.2)), 0.05)
        self.assertTrue(np.all(np.isnan(z[(dist > 0) & (dist <= 10)])))  # one-sided background masked

    def test_merge_channel_blobs_keeps_channels_apart(self):
        dry_tell_ndvi = dict(cx=40.0, cy=40.0, diam_m=100.0, persist_dates=3, med_abs_z=3.0, circularity=0.9, sign=-1)
        dry_tell_bright = dict(cx=41.0, cy=39.0, diam_m=90.0, persist_dates=2, med_abs_z=2.5, circularity=0.8, sign=1)
        bright_only = dict(cx=100.0, cy=10.0, diam_m=60.0, persist_dates=2, med_abs_z=2.4, circularity=0.7, sign=1)
        out = merge_channel_blobs({"NDVI": [dry_tell_ndvi], "BRIGHT": [dry_tell_bright, bright_only]}, px_m=5.0)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["channel"], "NDVI+BRIGHT")
        self.assertEqual(out[0]["sign"], -1)  # sign of the listed-first (strongest) channel, never a sum
        self.assertEqual(out[1]["channel"], "BRIGHT")


class TestLocal25mDates(unittest.TestCase):
    def test_independent_epochs_need_180_days(self):
        dates = ["2022-08-12", "2022-07-10", "2018-10-18", "2022-07-17", "2021-10-30"]
        groups = [sorted(dates[i] for i in ep) for ep in independent_epochs(dates, 180)]
        self.assertEqual(groups, [["2018-10-18"], ["2021-10-30"], ["2022-07-10", "2022-07-17", "2022-08-12"]])
        self.assertEqual(len(independent_epochs(["2022-07-10", "2022-08-15"], 30)), 2)
        self.assertEqual(len(independent_epochs(["2022-07-10", "2022-08-15"], 180)), 1)

    def test_mosaic_date_fills_from_adjacent_tile(self):
        with tempfile.TemporaryDirectory() as td:
            b, cache = Path(td) / "bundle", Path(td) / "cache"
            write_scene(b, "GKT2_A", "2022-07-10", X0, Y0, 40, 40)
            write_scene(b, "GKT2_B", "2022-07-10", X0 + 100.0, Y0, 40, 40)
            tifs = [ensure_extracted(sc, cache) for sc in index_bundle(b)]
            tf = Affine(5.0, 0.0, X0, 0.0, -5.0, Y0 + 100.0)
            one = mosaic_date(tifs[:1], UTM, tf, (20, 40))
            both = mosaic_date(tifs, UTM, tf, (20, 40))
            self.assertLess(float(np.mean(np.all(one > 0, axis=0))), 0.6)
            self.assertGreater(float(np.mean(np.all(both > 0, axis=0))), 0.95)

    def test_scan_stops_when_only_one_season(self):
        with tempfile.TemporaryDirectory() as td:
            b, cache = Path(td) / "bundle", Path(td) / "cache"
            # A week apart: same crop season, one independent epoch only. An undated scene never counts.
            write_scene(b, "GKT2_A", "2022-07-10", X0, Y0, 80, 80)
            write_scene(b, "GKT2_B", "2022-07-17", X0, Y0, 80, 80)
            write_scene(b, "GKT2_C", None, X0, Y0, 80, 80)
            bbox = bbox_lonlat(X0 + 20, Y0 + 20, X0 + 180, Y0 + 180)
            with self.assertRaises(HuntError):
                scan_bbox(bbox, b, cache_dir=cache)
            with self.assertRaises(HuntError):
                scan_bbox(bbox, Path(td) / "empty", cache_dir=cache)


def _mound_field(seed: int, size: int = 240) -> np.ndarray:
    """Noisy field (2.5 m px) with a bright 120 m disc in the middle, the same on every date."""
    rng = np.random.default_rng(seed)
    f = rng.normal(200.0, 4.0, (size, size))
    yy, xx = np.mgrid[0:size, 0:size]
    f[np.hypot(xx - size / 2, yy - size / 2) <= 24] += 40.0
    return f


class TestLocal25mScan(unittest.TestCase):
    def _bundle(self, td: str) -> Path:
        b = Path(td) / "bundle"
        write_scene(b, "GKT2_A", "2018-10-18", X0, Y0, 240, 240, field=_mound_field(1))
        write_scene(b, "GKT2_B", "2022-07-10", X0, Y0, 240, 240, field=_mound_field(2))
        return b

    BBOX_M = (X0 + 10, Y0 + 10, X0 + 590, Y0 + 590)

    def test_scan_stops_when_both_inventories_fail(self):
        down = {"wikidata": "network error (ConnectionError)", "osm": "HTTP 504", "vici": "skipped"}
        with (
            tempfile.TemporaryDirectory() as td,
            mock.patch.object(hunt, "fetch_inventory", return_value=([], down)),
        ):
            with self.assertRaises(HuntError):
                scan_bbox(bbox_lonlat(*self.BBOX_M), self._bundle(td), cache_dir=Path(td) / "c",
                          roads_path=Path(td) / "none.geojson")

    def test_scan_survives_worldcover_outage_and_finds_disc(self):
        ok = {"wikidata": "ok", "osm": "cached", "vici": "skipped"}
        lons, lats = utm_to_lonlat([X0 + 300.0, X0 + 5000.0], [Y0 + 300.0, Y0 + 5000.0])
        sites = [dict(name="disc", lat=lats[0], lon=lons[0], source="wikidata", kind="site"),
                 dict(name="off-swath", lat=lats[1], lon=lons[1], source="osm", kind="site")]
        out = io.StringIO()
        with (
            tempfile.TemporaryDirectory() as td,
            contextlib.redirect_stdout(out),
            mock.patch.object(hunt, "fetch_inventory", return_value=(sites, ok)),
            mock.patch.object(hunt, "landcover_fractions", side_effect=DemError("offline")),
        ):
            cands = scan_bbox(bbox_lonlat(*self.BBOX_M), self._bundle(td), cache_dir=Path(td) / "c",
                              roads_path=Path(td) / "none.geojson")
        self.assertTrue(cands)
        top = cands[0]
        self.assertIn("BRIGHT", top["channel"])
        self.assertEqual(top["n_epochs"], 2)
        self.assertGreater(top["diam_m"], 60.0)
        self.assertTrue(top["status"].startswith("KNOWN"))
        self.assertIn("bilinen 1 yerden 1 tanesi kör bulundu", out.getvalue())
        self.assertIn("1 yer yığın kapsamı dışında", out.getvalue())


class TestLocal25mMain(unittest.TestCase):
    ARGS = ["--bundle", "b", "--bbox", "1,2,3,4"]

    def test_main_stops_before_scanning_without_secret(self):
        env = {k: v for k, v in os.environ.items() if k != "COORD_SECRET"}
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(hunt, "_load_dotenv"),
            mock.patch.object(hunt, "scan_bbox") as scan,
        ):
            with self.assertRaises(SystemExit):
                hunt.main(self.ARGS)
            os.environ["COORD_SECRET"] = "short"
            with self.assertRaises(SystemExit):
                hunt.main(self.ARGS)
            scan.assert_not_called()

    def test_saved_json_has_no_location_fields(self):
        secret = "s" * 24
        cand = dict(lat=1.5, lon=2.5, cx=10.0, cy=20.0, status="UNLISTED", priority_score=3.0, diam_m=80.0,
                    circularity=0.8, persist_dates=2, sign=1, channel="NDVI", corona_abs_z=None, road_dist_km=None,
                    station_windows=[])
        with (
            tempfile.TemporaryDirectory() as td,
            mock.patch.dict(os.environ, {"COORD_SECRET": secret}),
            mock.patch.object(hunt, "_load_dotenv"),
            mock.patch.object(hunt, "scan_bbox", return_value=[cand]),
            mock.patch.object(hunt, "OUT_DIR", Path(td)),
        ):
            hunt.main(self.ARGS)
            rec = json.loads((Path(td) / "latest_candidates.json").read_text(encoding="utf-8"))[0]
        for key in ("lat", "lon", "cx", "cy"):
            self.assertNotIn(key, rec)
        self.assertEqual(decrypt_coords(rec["enc_coords"], secret), (1.5, 2.5))


if __name__ == "__main__":
    unittest.main()
