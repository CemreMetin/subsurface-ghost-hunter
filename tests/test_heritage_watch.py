import contextlib
import datetime
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from rasterio.transform import from_origin

from benchmarks import heritage_watch_backtest as bt
from pipeline import heritage_watch as hw
from pipeline.dem import M_PER_DEG
from pipeline.spectral import band_scale_offset

FWHM = 150.0
CORE, SECTOR_MASKS = hw.site_masks(FWHM)
LAT, LON = 38.0, 34.0  # arbitrary synthetic point
BARE, GREEN = (0.15, 0.25, 0.25), (0.06, 0.45, 0.18)  # (red, nir, swir16)


def scene(date, *, core=BARE, green_sectors=(), seed=0, cloud_core=0.0):
    rng = np.random.default_rng(seed)
    bands = {k: np.full((hw.N, hw.N), v, np.float32) for k, v in zip(("red", "nir", "swir16"), BARE)}
    bands["blue"] = np.full((hw.N, hw.N), 0.08, np.float32)
    bands["green"] = bands["blue"].copy()
    for mask, values in [(SECTOR_MASKS[i], GREEN) for i in green_sectors] + [(CORE, core)]:
        for key, value in zip(("red", "nir", "swir16"), values):
            bands[key][mask] = value
    for key in ("red", "nir", "swir16", "blue"):
        bands[key] += rng.normal(0.0, 0.004, bands[key].shape).astype(np.float32)
    scl = np.full((hw.N, hw.N), 4, np.float32)
    rows, cols = np.nonzero(CORE)
    n = int(cloud_core * rows.size)
    scl[rows[:n], cols[:n]] = 9
    return {**bands, "scl": scl, "date": date, "id": f"syn-{date}"}


def previous(**kwargs):
    return {y: [scene(f"{y}-08-10", seed=y, **kwargs), scene(f"{y}-09-10", seed=y + 100, **kwargs)]
            for y in range(2021, 2026)}


LEVELLED = (0.30, 0.34, 0.45)  # bright, bare, freshly graded core


def dome(lat, lon, offset_m=0.0):
    """30 m DEM around (lat, lon) with an 8 m mound offset_m north of the pin."""
    mx = M_PER_DEG * np.cos(np.radians(lat))
    dlon, dlat = 30.0 / mx, 30.0 / M_PER_DEG
    transform = from_origin(lon - 40 * dlon, lat + 40 * dlat, dlon, dlat)
    rows, cols = np.mgrid[0:80, 0:80]
    east, north = (cols + 0.5 - 40) * 30.0, (40 - rows - 0.5) * 30.0
    d2 = east**2 + (north - offset_m) ** 2
    return (1000.0 + 8.0 * np.exp(-d2 / (2 * 80.0**2))).astype(np.float32), transform


class EvaluateTest(unittest.TestCase):
    def test_a_rotating_ring_parcels_do_not_alert(self):
        rotation = {2021: (), 2022: (0, 1, 2), 2023: (5,), 2024: (3, 4, 6), 2025: (1, 7)}
        prev = {y: [scene(f"{y}-08-10", green_sectors=s, seed=y), scene(f"{y}-09-10", green_sectors=s, seed=y + 1)]
                for y, s in rotation.items()}
        cur = [scene("2026-08-10", green_sectors=(2, 5, 7), seed=1), scene("2026-09-10", green_sectors=(2, 5, 7), seed=2)]
        result = hw.evaluate(cur, prev, FWHM)
        self.assertEqual(result["status"], "NO_CHANGE")

    def test_b_levelled_core_alerts(self):
        cur = [scene("2026-08-10", core=LEVELLED, seed=1), scene("2026-09-10", core=LEVELLED, seed=2)]
        result = hw.evaluate(cur, previous(), FWHM)
        self.assertTrue(result["alert"])
        self.assertGreater(result["z_bsi"], hw.Z_THRESHOLD)

    def test_c_single_scene_residue_does_not_alert(self):
        bad = scene("2026-08-10", core=LEVELLED, seed=1)
        twin = {**bad, "id": "syn-overlapping-tile"}  # same pass, second MGRS tile
        cur = [bad, twin, scene("2026-08-25", seed=2), scene("2026-09-10", seed=3)]
        result = hw.evaluate(cur, previous(), FWHM)
        self.assertEqual(result["status"], "NO_CHANGE")

    def test_within_season_swing_of_an_unchanged_site_does_not_alert(self):
        high, low = (0.17, 0.23, 0.28), (0.13, 0.27, 0.22)  # early / late scene, same every year
        prev = {y: [scene(f"{y}-08-10", core=high, seed=y), scene(f"{y}-09-10", core=low, seed=y + 100)]
                for y in range(2021, 2026)}
        cur = [scene("2026-08-05", core=high, seed=1), scene("2026-08-15", core=high, seed=2),
               scene("2026-09-10", core=low, seed=3)]
        self.assertEqual(hw.evaluate(cur, prev, FWHM)["status"], "NO_CHANGE")

    def test_e_scene_with_cloudy_core_is_skipped(self):
        cur = [scene("2026-08-10", core=LEVELLED, cloud_core=0.4, seed=1), scene("2026-08-25", seed=2),
               scene("2026-09-10", seed=3)]
        result = hw.evaluate(cur, previous(), FWHM)
        self.assertEqual(result["n_current"], 2)
        self.assertNotIn("syn-2026-08-10", result["scene_ids"])

    def test_greening_only_does_not_alert(self):
        cur = [scene("2026-08-10", core=GREEN, seed=1), scene("2026-09-10", core=GREEN, seed=2)]
        result = hw.evaluate(cur, previous(), FWHM)
        self.assertFalse(result["alert"])
        self.assertEqual(result["status"], "NO_CHANGE")
        self.assertGreater(result["z_ndvi"], hw.Z_THRESHOLD)
        self.assertEqual(result["score"], 0.0)

    def test_water_pixels_are_masked_out(self):
        s = scene("2026-08-10", seed=1)
        s["scl"][CORE] = 6  # SCL class 6 = water (reservoir shoreline)
        maps = hw.index_maps(s)
        self.assertTrue(np.isnan(maps["BSI"][CORE]).all())
        self.assertIsNone(hw.scene_contrast(s, CORE, SECTOR_MASKS))


class RunWatchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        site = {"province": "Testil", "lat": LAT, "lon": LON}
        (self.repo / "known_mounds.json").write_text(json.dumps({"sites": [site]}), encoding="utf-8")

    def run_once(self, dem_fn, fetch_fn):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(hw, "send_telegram_summary", return_value=True) as send:
            summary = hw.run_watch(self.repo, salt="s" * 32, today=datetime.date(2026, 12, 14),
                                   dem_fn=dem_fn, fetch_fn=fetch_fn)
        self.assertTrue(all(line.startswith("[OZET]") for line in out.getvalue().splitlines()))
        self.assertNotIn(str(int(LAT)) + ".", out.getvalue())
        return summary, send

    def test_d_pin_600m_off_is_not_verified_or_scored(self):
        fetch = mock.Mock()
        summary, send = self.run_once(lambda lat, lon: dome(lat, lon, offset_m=600.0), fetch)
        self.assertEqual((summary["b2"], summary["scored"]), (1, 0))
        fetch.assert_not_called()
        send.assert_not_called()
        status = json.loads((self.repo / "heritage" / "status.json").read_text(encoding="utf-8"))
        self.assertFalse(next(iter(status.values()))["center_verified"])

    def test_pin_shift_beyond_150m_is_rejected_as_b2(self):
        fetch = mock.Mock()
        summary, send = self.run_once(lambda lat, lon: dome(lat, lon, offset_m=220.0), fetch)
        self.assertEqual((summary["b2"], summary["scored"]), (1, 0))
        fetch.assert_not_called()
        send.assert_not_called()

    def test_f_same_site_alerts_once_per_year(self):
        def fetch(lat, lon, start, end):
            core = LEVELLED if start.startswith("2026") else BARE
            return [scene(start, core=core, seed=1), scene(end, core=core, seed=int(start[:4]))]

        first, send = self.run_once(dome, fetch)
        self.assertEqual(first["alerts"], 1)
        send.assert_called_once()
        self.assertNotIn(str(int(LAT)) + ".", send.call_args[0][0])
        drafts = json.loads((self.repo / "heritage" / "eamena_drafts.json").read_text(encoding="utf-8"))
        draft = next(iter(drafts.values()))
        self.assertIsNone(draft["damage_cause"])
        self.assertIsNone(draft["severity"])
        self.assertEqual(len(list((self.repo / "heritage" / "png").glob("*.png"))), 1)

        second, send = self.run_once(dome, fetch)
        self.assertEqual((second["alerts"], second["locked"]), (0, 1))
        send.assert_not_called()

class CheckpointTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        sites = [{"province": "Testil", "lat": LAT, "lon": LON}, {"province": "Testil", "lat": LAT + 0.5, "lon": LON}]
        (self.repo / "known_mounds.json").write_text(json.dumps({"sites": sites}), encoding="utf-8")

    def run_once(self, fetch, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(hw, "send_telegram_summary", return_value=True):
            return hw.run_watch(self.repo, salt="s" * 32, today=datetime.date(2026, 12, 14),
                                dem_fn=dome, fetch_fn=fetch, **kwargs)

    def status(self):
        return json.loads((self.repo / "heritage" / "status.json").read_text(encoding="utf-8"))

    @staticmethod
    def levelled(lat, lon, start, end):
        core = LEVELLED if start.startswith("2026") else BARE
        return [scene(start, core=core, seed=1), scene(end, core=core, seed=int(start[:4]))]

    def test_killed_run_keeps_finished_sites_and_resume_skips_them(self):
        calls = []

        def dies_on_second_site(lat, lon, start, end):
            calls.append(lat)
            if abs(lat - (LAT + 0.5)) < 0.1:
                raise KeyboardInterrupt  # the runner timeout, not an Exception
            return self.levelled(lat, lon, start, end)

        with self.assertRaises(KeyboardInterrupt):
            self.run_once(dies_on_second_site)
        done = [r for r in self.status().values() if r.get("status") == "ALERT"]
        self.assertEqual(len(done), 1)  # status.json survived the kill
        self.assertEqual(len(list((self.repo / "heritage" / "png").glob("*.png"))), 1)

        calls.clear()
        summary = self.run_once(lambda *a: (calls.append(a[0]), self.levelled(*a))[1])
        self.assertEqual(summary["resumed"], 1)
        self.assertTrue(calls and all(abs(lat - (LAT + 0.5)) < 0.1 for lat in calls))  # only the unfinished site
        self.assertEqual(summary["alerts"], 2)  # the resumed alert is still ranked and sent

    def test_max_sites_limits_one_run(self):
        summary = self.run_once(self.levelled, max_sites=1)
        self.assertEqual(summary["scored"], 1)
        self.assertEqual(len(self.status()), 1)


class BacktestTest(unittest.TestCase):
    def test_report_and_threshold_sweep(self):
        def fetch(lat, lon, start, end):
            core = LEVELLED if lat > LAT + 0.05 and start.startswith("2023") else BARE
            return [scene(start, core=core, seed=1), scene(end, core=core, seed=int(start[:4]))]

        events = [dict(label=name, lat=lat, lon=LON, damaged=hit, event_year=2023)
                  for name, lat, hit in (("hit", LAT + 0.1, True), ("calm", LAT, False))]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "results.json"
            text = io.StringIO()
            with contextlib.redirect_stdout(text):
                rows = bt.run(events, out, fetch_fn=fetch, dem_fn=dome)
            self.assertEqual(len(json.loads(out.read_text(encoding="utf-8"))["results"]), 2)
        sweep = bt.sweep(rows)
        self.assertEqual([r["z"] for r in sweep], [2.0, 2.5, 3.0, 3.5])
        at3 = sweep[2]
        self.assertEqual((at3["tp_k"], at3["fp_k"], at3["passes"]), (1, 0, True))
        self.assertNotIn(str(int(LAT)) + ".", text.getvalue())

    def test_offset_already_applied_is_not_subtracted_again(self):
        asset = {"raster:bands": [{"scale": 0.0001, "offset": -0.1}]}
        read = lambda applied: band_scale_offset({"properties": {"earthsearch:boa_offset_applied": applied}}, asset)
        self.assertEqual((read(True), read(False)), ((0.0001, 0.0), (0.0001, -0.1)))
        self.assertEqual(band_scale_offset({}, {}), (1.0, 0.0))


if __name__ == "__main__":
    unittest.main()
