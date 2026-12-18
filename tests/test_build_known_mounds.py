import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from tools.build_known_mounds import (
    build_known_mounds,
    deduplicate_mounds,
    is_mound_record,
    load_grid_cells,
    main,
)


class BuildKnownMoundsTests(unittest.TestCase):
    def test_is_mound_record_filters_non_mounds_and_non_sites(self):
        self.assertTrue(is_mound_record({"kind": "site", "name": "Kınık Höyük"}))
        self.assertTrue(is_mound_record({"kind": "site", "name": "Çiller Hüyüğü"}))
        self.assertTrue(is_mound_record({"kind": "site", "name": "Kovalı Tümülüsü"}))
        self.assertFalse(is_mound_record({"kind": "site", "name": "Tyana Su Kemeri"}))
        self.assertFalse(is_mound_record({"kind": "peak", "name": "Deve Höyük"}))
        self.assertTrue(is_mound_record({"kind": "site", "name": "Tyana Su Kemeri"}, all_sites=True))

    def test_deduplicate_prefers_wikidata_and_preserves_ke_id(self):
        recs = [
            {"province": "NIG", "name": "osm node/1", "source": "osm", "kulturenvanteri_id": "KE-99",
             "lat": 37.9000, "lon": 34.5000},
            {"province": "NIG", "name": "Kınık Höyük", "source": "wikidata", "kulturenvanteri_id": "",
             "lat": 37.9005, "lon": 34.5002},  # ~58 m away
            {"province": "NIG", "name": "Uzak Höyük", "source": "osm", "kulturenvanteri_id": "",
             "lat": 37.9500, "lon": 34.5500},  # > 5 km away
        ]
        out = deduplicate_mounds(recs, radius_m=300.0)
        self.assertEqual(len(out), 2)
        names = {r["name"] for r in out}
        self.assertIn("Uzak Höyük", names)
        merged = next(r for r in out if r["name"] != "Uzak Höyük")
        self.assertEqual(merged["kulturenvanteri_id"], "KE-99")

    def test_build_known_mounds_schema_and_built_tag(self):
        cells = [{"id": "NIG-A1", "bbox": [34.0, 37.5, 34.5, 38.0]}]

        def fake_fetch(bbox, cache_path=None):
            return [
                {"name": "Test Höyük", "lat": 37.75, "lon": 34.25, "source": "wikidata",
                 "kind": "site", "kulturenvanteri_id": "12345"},
                {"name": "Köprü", "lat": 37.76, "lon": 34.26, "source": "osm",
                 "kind": "site", "kulturenvanteri_id": ""},
                {"name": "Outside Höyük", "lat": 38.50, "lon": 34.25, "source": "wikidata",
                 "kind": "site", "kulturenvanteri_id": ""},
            ], {"wikidata": "ok", "osm": "ok"}

        payload = build_known_mounds(
            cells,
            fetch_fn=fake_fetch,
            built_checker=lambda lat, lon: True,
        )
        self.assertEqual(payload["count"], 1)
        site = payload["sites"][0]
        self.assertEqual(site["province"], "NIG")
        self.assertEqual(site["name"], "Test Höyük")
        self.assertTrue(site["built_on_mound"])
        for req_key in ("province", "lat", "lon", "built_on_mound"):
            self.assertIn(req_key, site)

    def test_cli_outputs_only_coordinate_free_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            grid = t / "grid.json"
            cache = t / "inv_cache.json"
            out = t / "known_mounds.json"

            grid.write_text(json.dumps({
                "cells": [{"id": "NEV-B2", "bbox": [34.5, 38.5, 35.0, 39.0]}]
            }), encoding="utf-8")
            # Pre-seed inventory_cache so zero network calls occur
            key = "34.5000,38.5000,35.0000,39.0000|v2"
            cache.write_text(json.dumps({
                key: {
                    "wikidata": [
                        {"name": "Örnek Höyük", "lat": 38.712345, "lon": 34.765432,
                         "source": "wikidata", "kind": "site", "kulturenvanteri_id": ""}
                    ],
                    "osm": [],
                    "vici": [],
                }
            }), encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["--grid", str(grid), "--cache", str(cache), "--out", str(out)])
            self.assertEqual(rc, 0)
            stdout = buf.getvalue()
            self.assertIn("[OZET]", stdout)
            self.assertIn("NEV:1", stdout)
            # Law No. 2863: coordinates must never leak to stdout
            self.assertNotIn("38.712", stdout)
            self.assertNotIn("34.765", stdout)

            written = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(written["count"], 1)


    def test_load_grid_cells_reads_real_province_schema(self):
        with tempfile.TemporaryDirectory() as td:
            grid = Path(td) / "grid.json"
            grid.write_text(json.dumps({"provinces": [
                {"prefix": "NIG", "cells": [{"code": "NIG-A1", "bbox": [34.0, 38.0, 34.2, 38.2]}]},
                {"prefix": "AKS", "cells": [{"code": "AKS-A1", "bbox": [33.0, 38.0, 33.2, 38.2]}]},
            ]}), encoding="utf-8")
            self.assertEqual(len(load_grid_cells(grid)), 2)
            self.assertEqual([c["code"] for c in load_grid_cells(grid, ["nig"])], ["NIG-A1"])


if __name__ == "__main__":
    unittest.main()
