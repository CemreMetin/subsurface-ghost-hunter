import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from gk2_fixtures import X0, Y0, utm_to_lonlat, write_scene, write_tif  # noqa: E402

from core.crypto import coord_hash, encrypt_coords  # noqa: E402
from triage import GhostTriageUI, corona_url, load_local25_json, stretch_gray, stretch_rgb  # noqa: E402


class TestCoronaUrl(unittest.TestCase):
    def test_web_mercator_centre_and_zoom(self):
        url = corona_url(0.0, 0.0)
        self.assertTrue(url.endswith("#center=0,0&zoom=15"))

    def test_known_point_round_trips(self):
        lat, lon = 37.9, 34.5
        x, y = (float(v) for v in corona_url(lat, lon).split("center=")[1].split("&")[0].split(","))
        r = 6378137.0
        self.assertAlmostEqual(math.degrees(x / r), lon, places=4)
        self.assertAlmostEqual(math.degrees(2 * math.atan(math.exp(y / r)) - math.pi / 2), lat, places=4)


class TestTriageLocal25m(unittest.TestCase):
    def test_stretch_helpers_handle_nodata(self):
        chip = np.zeros((4, 16, 16), dtype=np.float32)
        chip[:, 4:12, 4:12] = 100.0
        chip[0, 6:10, 6:10] = 200.0
        rgb = stretch_rgb(chip)
        self.assertEqual(rgb.shape, (16, 16, 3))
        self.assertGreaterEqual(float(rgb.min()), 0.0)
        self.assertLessEqual(float(rgb.max()), 1.0)

        gray = stretch_gray(np.array([[0, 50], [100, 200]], dtype=np.float32))
        self.assertEqual(gray.shape, (2, 2))
        self.assertGreaterEqual(float(gray.min()), 0.0)
        self.assertLessEqual(float(gray.max()), 1.0)

    def test_load_and_render_local25_json_with_hd_bundle(self):
        secret = "s" * 24
        lons, lats = utm_to_lonlat([X0 + 300.0], [Y0 + 300.0])
        lon, lat = lons[0], lats[0]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bundle = root / "bundle"
            write_scene(bundle, "GKT2_UI", "2022-07-10", X0, Y0, 240, 240)
            write_tif(bundle / "corona_test.tif", np.full((240, 240), 120, dtype=np.uint8), X0, Y0 + 600.0, px=(2.5, 2.5))
            jpath = root / "cands.json"
            rec = {
                "coord_hash": coord_hash(lat, lon, secret),
                "enc_coords": encrypt_coords(lat, lon, secret),
                "status": "UNLISTED",
                "priority_score": 7.5,
                "diam_m": 85.0,
                "circularity": 0.78,
                "persist_dates": 2,
                "n_epochs": 2,
                "med_abs_z": 2.9,
                "peak_abs_z": 3.8,
                "corona_abs_z": 1.4,
                "channel": "NDVI",
                "sign": -1,
            }
            jpath.write_text(json.dumps([rec]), encoding="utf-8")

            loaded = load_local25_json(jpath)
            self.assertEqual(len(loaded["hash_ids"]), 1)

            with (
                mock.patch.dict(os.environ, {"COORD_SECRET": secret}),
                mock.patch("pipeline.gokturk.DEFAULT_CACHE_DIR", root / "gk2_cache"),
            ):
                ui = GhostTriageUI(str(jpath), log_dir=str(root / "logs"), bundle_dir=bundle, hd_half_m=150.0)
                self.assertEqual(ui.mode, "local25")
                self.assertTrue(ui.hd_mode)
                self.assertIn("LOCAL 2.5m 1/1", ui.hud.get_text())
                ui.record_decision("verified")
                ui.save_decisions()
                plt.close(ui.fig)

            self.assertTrue((root / "logs" / "verified_local25.csv").exists())


if __name__ == "__main__":
    unittest.main()
