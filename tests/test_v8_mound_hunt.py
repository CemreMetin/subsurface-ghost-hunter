import contextlib
import io
import csv
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import matplotlib

matplotlib.use("Agg")

import numpy as np

from core.crypto import coord_hash
from tools import v8_mound_hunt as v8
from tools.v8_mound_hunt import core_ring_masks, run_mound_vetos, spectral_maps, spectral_metrics, zero_pu_vetos

SECRET = "unit-test-secret-0123456789abcdef"
LAT, LON = 38.123456, 34.654321  # synthetic, unlisted
KNOWN_LAT, KNOWN_LON = 38.2, 34.7
RURAL = {"built_frac": 0.0, "tree_frac": 0.02, "water_frac": 0.0, "rural_frac": 0.98}


def _no_network(*_a, **_k):
    raise AssertionError("network call in an offline test")


def _bands_to_7(b02, b03, b04, b08, b11):
    ndvi = (b08 - b04) / (b08 + b04)
    ndmi = (b08 - b11) / (b08 + b11)
    return np.stack([b04, b03, b02, ndvi, ndvi * 0.5, ndmi, -ndmi], axis=1).astype(np.float32)


def _mound_tile(t: int = 5, seed: int = 1) -> np.ndarray:
    """Drier, barer core (r <= 120 m) in a cropped plain, every year."""
    rng = np.random.default_rng(seed)
    shape = (t, v8.TILE_PX, v8.TILE_PX)
    core, _ = core_ring_masks()
    b02 = 0.07 + rng.normal(0, 0.004, shape)
    b03 = 0.09 + rng.normal(0, 0.004, shape)
    b04 = 0.10 + rng.normal(0, 0.005, shape)
    b08 = 0.30 + rng.normal(0, 0.01, shape)
    b11 = 0.22 + rng.normal(0, 0.01, shape)
    b04[:, core] += 0.05
    b08[:, core] -= 0.04
    b11[:, core] += 0.06
    return _bands_to_7(b02, b03, b04, b08, b11)


def _assert_layout(case, ui) -> None:
    """Shortcut line clear of the buttons and the year bars; HUD inside the figure."""
    ui.fig.canvas.draw()
    r = ui.fig.canvas.get_renderer()
    fig_box = ui.fig.bbox
    help_box = next(t for t in ui.fig.texts if t.get_text().startswith("[Right]")).get_window_extent(r)
    for btn in ui.buttons:
        case.assertFalse(help_box.overlaps(btn.ax.get_window_extent(r)))
    case.assertFalse(help_box.overlaps(ui.ax_years.get_tightbbox(r)))
    hud = ui.hud.get_window_extent(r)
    case.assertLessEqual(hud.x1, fig_box.x1)
    case.assertEqual(ui.hud.get_fontsize(), 9.5)
    case.assertEqual(len(ui.hud.get_text().splitlines()), 2)


def _mound(**kw):
    m = dict(lat=LAT, lon=LON, height_m=7.5, plain_sd_m=0.6, prominence_z=12.5, max_slope_deg=6.0,
             dome_px=40, elongation=1.3, fill_ratio=0.4, dem_patch=np.zeros((64, 64), np.float32))
    m.update(kw)
    return m


class TestSpectralMaths(unittest.TestCase):
    def setUp(self) -> None:
        for target in ("requests.get", "requests.post"):
            p = mock.patch(target, side_effect=_no_network)
            p.start()
            self.addCleanup(p.stop)

    def test_seven_band_rebuild_matches_direct_bsi(self) -> None:
        rng = np.random.default_rng(0)
        b = [rng.uniform(0.05, 0.4, (1, 8, 8)) for _ in range(5)]
        maps = spectral_maps(_bands_to_7(*b), 7)
        b02, b03, b04, b08, b11 = b
        direct = ((b11 + b04) - (b08 + b02)) / ((b11 + b04) + (b08 + b02))
        np.testing.assert_allclose(maps["BSI"], direct, atol=1e-5)
        np.testing.assert_allclose(maps["NDBI"], (b11 - b08) / (b11 + b08), atol=1e-5)
        np.testing.assert_allclose(maps["VIS"], (b02 + b03 + b04) / 3, atol=1e-6)

    def test_real_mound_signature_is_persistent(self) -> None:
        m, views = spectral_metrics(_mound_tile(), 7)
        self.assertLess(m["ndmi_z"], -1.0)
        self.assertGreater(m["bsi_z"], 1.0)
        self.assertEqual(m["persistence"], 1.0)
        self.assertEqual(views["rgb"].shape, (v8.TILE_PX, v8.TILE_PX, 3))
        mound = _mound(**m)
        self.assertEqual(run_mound_vetos(mound), (True, "PASSED"))

    def test_osm_settlement_core_overlap_is_built_up(self) -> None:
        core, _ = core_ring_masks()
        m, _ = spectral_metrics(_mound_tile(), 7, settlement=core.copy())
        self.assertEqual(run_mound_vetos(_mound(**m))[1], "BUILT_UP")


class TestVetos(unittest.TestCase):
    real = dict(ndmi_z=-1.4, ndmi_net=1.0, bsi_z=1.2, bsi_net=1.0, vis_z=0.4, ndbi_core=0.02, bright_core=0.17,
                tcb_z=0.3, tcw_z=-0.9, persistence=1.0, settlement_frac=0.0, infra_frac=0.0)

    def test_real_mound_passes_in_both_modes(self) -> None:
        self.assertEqual(run_mound_vetos(_mound(**self.real)), (True, "PASSED"))
        self.assertEqual(run_mound_vetos(_mound(**self.real), bands12=True), (True, "PASSED"))

    def test_factory_roof_is_built_up(self) -> None:
        factory = dict(self.real, ndbi_core=0.12, bright_core=0.34)
        self.assertEqual(run_mound_vetos(_mound(**factory))[1], "BUILT_UP")
        dry_soil = dict(self.real, ndbi_core=0.12, bright_core=0.20)  # bare soil also scores NDBI > 0.05
        self.assertEqual(run_mound_vetos(_mound(**dry_soil))[1], "PASSED")
        osb_roof = dict(self.real, ndbi_core=0.08, bright_core=0.22)  # V8.1 threshold 0.21, was 0.28
        self.assertEqual(run_mound_vetos(_mound(**osb_roof))[1], "BUILT_UP")

    def test_dark_basalt_hill_is_volcanic(self) -> None:
        basalt = dict(self.real, tcb_z=-2.80, tcw_z=1.16, ndmi_z=-2.20)
        self.assertEqual(run_mound_vetos(_mound(**basalt), bands12=True)[1], "VOLCANIC_ROCK")
        self.assertEqual(run_mound_vetos(_mound(**basalt), bands12=False)[1], "PASSED")  # TC needs 12 bands
        steep_dark = dict(self.real, vis_z=-2.0)
        self.assertEqual(run_mound_vetos(_mound(max_slope_deg=16.0, **steep_dark))[1], "VOLCANIC_ROCK")
        self.assertEqual(run_mound_vetos(_mound(height_m=23.0, **self.real))[1], "VOLCANIC_ROCK")
        self.assertEqual(run_mound_vetos(_mound(volcano={"name": "x"}, **self.real))[1], "VOLCANIC_ROCK")
        self.assertEqual(v8.VOLCANO_RADIUS_M, 1500.0)

    def test_tree_canopy_and_wet_core(self) -> None:
        canal = dict(self.real, ndmi_z=0.9, bsi_z=-0.8)  # tree-lined irrigation canal
        self.assertEqual(run_mound_vetos(_mound(**canal))[1], "TREE_CANOPY")
        green_edge = dict(self.real, ndmi_z=0.3, bsi_z=0.4)  # neither canopy nor a dry core
        self.assertEqual(run_mound_vetos(_mound(**green_edge))[1], "NOT_DRY_CORE")
        self.assertEqual(run_mound_vetos(_mound(**dict(self.real, bsi_z=-0.2)))[1], "NOT_DRY_CORE")

    def test_zero_pu_worldcover_and_tower(self) -> None:
        self.assertIsNone(zero_pu_vetos(_mound(wc_built=0.1, wc_tree=0.1, wc_water=0.1)))
        self.assertEqual(zero_pu_vetos(_mound(wc_built=0.15)), "BUILT_WC")
        self.assertEqual(zero_pu_vetos(_mound(wc_tree=0.2)), "TREE_WC")
        self.assertEqual(zero_pu_vetos(_mound(wc_water=0.25)), "WATER_WC")
        self.assertEqual(zero_pu_vetos(_mound(tower={"name": "pylon"})), "OSM_INFRA")
        self.assertIsNone(zero_pu_vetos(_mound(wc_built=float("nan"))))  # no WorldCover tile: no veto
        self.assertIsNone(zero_pu_vetos(_mound(wc_built=None, wc_tree=None, wc_water=None)))  # WorldCover down
        self.assertEqual(run_mound_vetos(_mound(wc_tree=0.5, **self.real))[1], "TREE_WC")

    def test_inventory_quarry_infra_ephemeral(self) -> None:
        self.assertEqual(run_mound_vetos(_mound(inventory={"name": "Kara Höyük"}, **self.real))[1], "KNOWN_INVENTORY")
        self.assertEqual(run_mound_vetos(_mound(quarry={"name": "q"}, **self.real))[1], "QUARRY")
        self.assertEqual(run_mound_vetos(_mound(**dict(self.real, infra_frac=0.2)))[1], "OSM_INFRA")
        self.assertEqual(run_mound_vetos(_mound(**dict(self.real, persistence=0.4)))[1], "EPHEMERAL")


class TestEndToEnd(unittest.TestCase):
    """Both stages and triage on mocked DEM / inventory / OSM with a pre-filled S2 cache: no network, 0 PU."""

    def setUp(self) -> None:
        for target in ("requests.get", "requests.post"):
            p = mock.patch(target, side_effect=_no_network)
            p.start()
            self.addCleanup(p.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        env = mock.patch.dict(os.environ, {"COORD_SECRET": SECRET, "IGNORE_SALT": ""})
        env.start()
        self.addCleanup(env.stop)

    def _mounds(self, *_a, **_k):
        patch = np.zeros((64, 64), np.float32)
        patch[28:36, 28:36] = 7.0
        return [_mound(dem_patch=patch.copy()), _mound(lat=KNOWN_LAT, lon=KNOWN_LON, height_m=11.0, dem_patch=patch.copy())]

    def _run(self, *extra, extra_sites=()):
        sites = [dict(name="Kara Höyük", lat=KNOWN_LAT + 0.001, lon=KNOWN_LON, source="wikidata", kind="site",
                      kulturenvanteri_id="777"), *extra_sites]
        with mock.patch.object(v8, "find_plain_mounds", side_effect=self._mounds) as finder, \
                mock.patch.object(v8, "fetch_inventory", return_value=(sites, {"wikidata": "ok", "osm": "ok"})), \
                mock.patch.object(v8, "landcover_fractions", return_value=RURAL), \
                mock.patch("pipeline.osm.fetch_osm_ways", return_value=([], "ok")), \
                mock.patch("pipeline.cdse.CdseAuth", side_effect=AssertionError("CDSE must not be called")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            v8.main(["--bbox", "34.5,38.0,34.8,38.3", "--out-dir", str(self.out), *extra])
        self.finder_kwargs = finder.call_args.kwargs
        return out.getvalue()

    def _rows(self):
        with open(self.out / "v8_mounds_report.csv", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))

    def test_stage_dem_reports_control_and_hides_coords(self) -> None:
        log = self._run("--stage", "dem")
        self.assertIn("1 of 1 inventory site records re-found", log)
        self.assertIn("1 KNOWN_INVENTORY, 1 clean UNLISTED", log)
        self.assertEqual({k: self.finder_kwargs[k] for k in ("min_height_m", "max_height_m", "max_plain_sd_m",
                                                             "max_slope_deg", "min_dome_px", "max_elongation")},
                         dict(min_height_m=3.5, max_height_m=25.0, max_plain_sd_m=3.0, max_slope_deg=18.5,
                              min_dome_px=6, max_elongation=2.5))
        self.assertNotIn("38.12", log)
        rows = self._rows()
        self.assertEqual(sorted(r["status"] for r in rows), ["KNOWN_INVENTORY", "UNLISTED"])
        self.assertTrue(all(r["encrypted_coords"].startswith("v1:") for r in rows))
        self.assertNotIn("38.12", (self.out / "v8_mounds_report.csv").read_text(encoding="utf-8"))
        self.assertIn("38.12346", self._run("--stage", "dem", "--show-local"))
        self._run("--stage", "dem", "--min-height", "5", "--max-elongation", "2.0")
        self.assertEqual((self.finder_kwargs["min_height_m"], self.finder_kwargs["max_elongation"]), (5.0, 2.0))

    def test_pylon_vetoed_before_sentinel2(self) -> None:
        tower = dict(name="osm node/9", lat=LAT + 0.0005, lon=LON, source="osm", kind="tower", kulturenvanteri_id="")
        log = self._run("--stage", "full", extra_sites=[tower])  # CdseAuth would raise if S2 were needed
        self.assertIn("0 UNLISTED to check", log)
        rows = self._rows()
        row = next(r for r in rows if not r["inventory_name"])
        self.assertEqual(row["status"], "OSM_INFRA")
        self.assertEqual((row["dome_px"], row["wc_rural"]), ("40", "0.980"))

    def test_stage_full_from_cache_then_triage(self) -> None:
        hid = coord_hash(LAT, LON, SECRET)[:16]
        path = v8.s2_cache_path(hid, 7, self.out)
        path.parent.mkdir(parents=True)
        np.savez_compressed(path, raw=_mound_tile().astype(np.float16), years=np.arange(2022, 2027))
        log = self._run("--stage", "full")
        self.assertIn("1 cached, 0 to fetch", log)
        self.assertNotIn("38.12", log)
        status = {r["inventory_name"] or "unlisted": r["status"] for r in self._rows()}
        self.assertEqual(status, {"Kara Höyük": "KNOWN_INVENTORY", "unlisted": "PASSED"})
        self.assertTrue((self.out / "v8_mounds_gallery.png").exists())

        import triage

        ui = triage.GhostTriageUI(str(self.out / "v8_mounds_batch.npz"), log_dir=str(self.out / "logs"))
        self.assertEqual(ui.mode, "mound")
        self.assertEqual(ui.ax_ghost.get_title(), "4. 30m DEM Local Relief")
        self.assertIn("DEM height: 7.5 m", ui.hud.get_text())
        self.assertIn(f"{LAT:.5f}", ui.hud.get_text())
        _assert_layout(self, ui)
        with mock.patch("triage.webbrowser.open") as browser, contextlib.redirect_stdout(io.StringIO()):
            ui.on_key(mock.Mock(key="k"))
            ui.on_key(mock.Mock(key="c"))
        self.assertEqual(browser.call_args_list[0].args[0],
                         f"https://kulturenvanteri.com/harita/#15/{LAT:.5f}/{LON:.5f}")
        self.assertEqual(browser.call_args_list[1].args[0], triage.corona_url(LAT, LON))
        with contextlib.redirect_stdout(io.StringIO()):
            ui.record_decision("verified")
            ui.save_decisions()
        self.assertTrue((self.out / "logs" / "verified_mounds.csv").exists())
        triage.plt.close("all")

    def test_legacy_v6_batch_view_unchanged(self) -> None:
        import triage

        n, s = 2, 96
        path = self.out / "ghost_batch_legacy.npz"
        np.savez_compressed(
            path, hash_ids=np.array(["a" * 16, "b" * 16]), encrypted_coords=np.array(["v1:x", "v1:y"]),
            rgb_patches=np.zeros((n, s, s, 3), np.float32), cropmark_patches=np.zeros((n, s, s), np.float32),
            ndmi_patches=np.zeros((n, s, s), np.float32), persistence_patches=np.zeros((n, s, s), np.float32),
            edge_overlays=np.zeros((n, s, s), np.uint8), yearly_profiles=np.ones((n, 5), np.float32),
            years=np.tile(np.arange(2022, 2027), (n, 1)), scalars=np.ones((n, 8), np.float32))
        ui = triage.GhostTriageUI(str(path), log_dir=str(self.out / "logs"))
        self.assertEqual(ui.mode, "ghost")
        self.assertEqual(ui.ax_ghost.get_title(), "4. Persistence + Detected Geometry")
        self.assertEqual(ui.ax_crop.get_title(), "2. 5-Year Crop-Mark (NDVI+RedEdge)")
        self.assertEqual(ui.ax_ndmi.get_title(), "3. 5-Year SWIR Moisture (NDMI)")
        self.assertTrue(ui.hud.get_text().startswith("CANDIDATE 1/2"))
        self.assertIn("ENCRYPTED", ui.hud.get_text())
        _assert_layout(self, ui)
        triage.plt.close("all")


if __name__ == "__main__":
    unittest.main()
