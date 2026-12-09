import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.crypto import encrypt_coords
from tools import aksaray_sweep as sw
from tools.champions_audit import pers_dry, volcanic_flag

SECRET = "test-secret-not-real-0123456789abcdef"
RURAL = {"built_frac": 0.0, "tree_frac": 0.02, "water_frac": 0.0, "rural_frac": 0.98}


class TestAuditRules(unittest.TestCase):
    def test_pers_dry_and_volcanic_flag_reproduce_logged_audit(self):
        # 2026-12-09 audit values: A049 was 2/5 dry, not 5/5; A11 tripped the flag on VIS alone.
        self.assertEqual(pers_dry([-0.4, -0.36, -0.31, -0.78, -0.83], [0.26, 0.28, 0.27, 0.64, 0.73]), 2)
        self.assertEqual(pers_dry([-2.26, -3.37, None, -2.82, -2.32], [2.05, 2.36, 1.67, 2.76, 2.21]), 4)
        self.assertTrue(volcanic_flag(-1.52, 0.0, -1.96))
        self.assertTrue(volcanic_flag(-1.6, 0.6, 0.0))
        self.assertTrue(volcanic_flag(-1.85, 2.93, -0.97))  # Niğde F06, dropped as a volcanic hill
        self.assertFalse(volcanic_flag(0.74, -0.57, 0.53))

    def test_mound_names_exclude_monuments(self):
        for n in ("Alkan Höyüğü", "Topakhöyük", "Tuvağın Tömeği Höyük 1", "Koçaş Tepesi", "Varavan Höyük"):
            self.assertTrue(sw.is_mound_name(n), n)
        for n in ("Sultan Hanı", "Eskil Ulu Camii", "Aksaray Karasu Köprüsü", "Külhani Ali Baba Türbesi", "Yeşiltepe Ulu Cami",
                  "osm way/1"):
            self.assertFalse(sw.is_mound_name(n), n)
        s = sw.summarise_controls([dict(name="Dedeli Höyük"), dict(name="Dedeli Höyük"), dict(name="Sultan Hanı"),
                                   dict(name="osm way/7")])
        self.assertEqual((s["hits"], s["unique"], s["mounds"], s["other"], s["unnamed"]),
                         (4, 3, ["Dedeli Höyük"], ["Sultan Hanı"], ["osm way/7"]))

    def test_finalist_gate(self):
        base = dict(s2_dry_score=1.0, dem_iso_frac=0.9, s2_bright_core=0.1, prominence_z=4.0, road_dist_km=1.0)
        self.assertEqual(sw.finalist_score(base), round(1.0 + 1.4 + 0.5, 2))
        self.assertIsNone(sw.finalist_score({**base, "s2_dry_score": 0.3}))
        self.assertIsNone(sw.finalist_score({**base, "dem_iso_frac": 0.5}))
        self.assertIsNone(sw.finalist_score({**base, "s2_bright_core": 0.25}))
        self.assertIsNone(sw.finalist_score({**base, "s2_dry_score": None}))


class TestRecheck(unittest.TestCase):
    def test_known_veto_incomplete_and_clean(self):
        pts = {"known": (38.10, 34.10), "city": (38.20, 34.20), "gap": (38.30, 34.30), "clean": (38.40, 34.40)}
        cells = [dict(code="AKS-X1", bbox=[34.0, 38.0, 34.25, 38.25]), dict(code="AKS-X2", bbox=[34.25, 38.25, 34.5, 38.5])]
        finalists = [dict(coord_hash=k * 8, enc_coords=encrypt_coords(*p, SECRET), cell="AKS-X1" if p[0] < 38.25 else "AKS-X2")
                     for k, p in pts.items()]
        sites = [dict(name="Deneme Höyük", lat=38.1001, lon=34.10, source="osm", kind="site")]
        inv = {"AKS-X1": (sites, {"wikidata": "ok", "osm": "ok"}), "AKS-X2": ([], {"wikidata": "cached", "osm": "HTTP 502"})}

        def wc(lat, lon):
            return {**RURAL, "built_frac": 0.9} if abs(lat - 38.20) < 1e-6 else RURAL

        def fetch(bbox):
            return inv["AKS-X1" if bbox[1] < 38.25 else "AKS-X2"]

        with tempfile.TemporaryDirectory() as td:
            short, out = Path(td) / "short.json", Path(td) / "out.json"
            short.write_text(json.dumps(finalists), encoding="utf-8")
            with mock.patch.object(sw, "SHORTLIST", short), mock.patch.object(sw, "RECHECKED", out), \
                    mock.patch.object(sw, "aks_cells", return_value=cells), \
                    mock.patch.object(sw, "fetch_inventory", side_effect=fetch), \
                    mock.patch.object(sw, "landcover_fractions", side_effect=wc), \
                    mock.patch("builtins.print") as printed:
                rows = sw.recheck(SECRET)
            self.assertEqual([r["recheck"] for r in rows], ["KNOWN", "BUILT_WC", "INVENTORY_INCOMPLETE", "INVENTORY_INCOMPLETE"])
            self.assertEqual(rows[0]["known_name"], "Deneme Höyük")
            saved = out.read_text(encoding="utf-8")
            logged = " ".join(str(a) for c in printed.call_args_list for a in c.args)
            for text in (saved, logged):
                for raw in ("38.1", "38.2", "38.3", "38.4", "34.4"):
                    self.assertNotIn(raw, text)


class TestProvinceSweep(unittest.TestCase):
    def test_out_stem(self):
        self.assertEqual(sw.out_stem("AKS", "Aksaray"), "aksaray_v2")
        self.assertEqual(sw.out_stem("NEV", "Nevşehir"), "nevsehir")
        self.assertEqual(sw.out_stem("NIG", "Niğde"), "nigde")

    def test_nev_sweep_writes_province_files_without_raw_coords(self):
        grid = dict(provinces=[dict(prefix="AKS", province="Aksaray", cells=[]),
                               dict(prefix="NEV", province="Nevşehir", cells=[dict(code="NEV-A1", bbox=[34.5, 38.5, 34.75, 38.75])])])
        mound = dict(height_m=5.0, plain_sd_m=1.0, prominence_z=4.0, max_slope_deg=6.0, dome_px=40, elongation=1.2)
        mounds = [dict(lat=38.61, lon=34.61, **mound), dict(lat=38.62, lon=34.62, **mound), dict(lat=38.63, lon=34.63, **mound)]
        sites = [dict(name="Deneme Höyük", lat=38.6201, lon=34.62, source="osm", kind="site")]
        wc = lambda lat, lon: {**RURAL, "built_frac": 0.9} if abs(lat - 38.63) < 1e-6 else RURAL
        s2 = dict(s2_n=8, s2_bsi_z=1.5, s2_ndmi_z=-1.0, s2_dry_score=1.25, s2_bright_core=0.15)
        with tempfile.TemporaryDirectory() as td:
            gpath = Path(td) / "grid.json"
            gpath.write_text(json.dumps(grid), encoding="utf-8")
            with mock.patch.object(sw, "GRID", gpath), mock.patch.object(sw, "OUT_DIR", Path(td)), \
                    mock.patch.object(sw, "load_roads", return_value=[]), \
                    mock.patch.object(sw, "find_plain_mounds", return_value=mounds), \
                    mock.patch.object(sw, "fetch_inventory", return_value=(sites, {"wikidata": "ok", "osm": "ok"})), \
                    mock.patch.object(sw, "landcover_fractions", side_effect=wc), \
                    mock.patch.object(sw, "annotate_point", return_value={"road_dist_km": 1.0}), \
                    mock.patch.object(sw, "dem_isolation", return_value=0.9), \
                    mock.patch.object(sw, "s2_dry_screen", return_value=s2), \
                    mock.patch("builtins.print") as printed:
                summary = sw.sweep(None, SECRET, "NEV")
            self.assertEqual((summary["cells"], summary["clean_rural"], summary["finalists"]), (1, 1, 1))
            self.assertEqual(summary["positive_controls"]["mounds"], ["Deneme Höyük"])
            names = sorted(p.name for p in Path(td).glob("nevsehir_*.json"))
            self.assertEqual(names, ["nevsehir_all_hd_triage.json", "nevsehir_finalists_shortlist.json",
                                     "nevsehir_sweep_summary.json"])
            logged = " ".join(str(a) for c in printed.call_args_list for a in c.args)
            for text in [logged] + [(Path(td) / n).read_text(encoding="utf-8") for n in names]:
                for raw in ("38.61", "34.61", "38.62"):
                    self.assertNotIn(raw, text)


if __name__ == "__main__":
    unittest.main()
