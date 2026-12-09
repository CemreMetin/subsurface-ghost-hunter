import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import requests

from pipeline import inventory
from pipeline.inventory import distance_m, fetch_inventory, match_inventory, unlisted_status

BBOX = (34.0, 38.0, 34.2, 38.2)


def _no_network(*_a, **_k):
    raise AssertionError("network call in an offline test")


def _resp(payload):
    r = mock.Mock(ok=True, status_code=200)
    r.json.return_value = payload
    r.raise_for_status.return_value = None
    return r


WIKIDATA = {"results": {"bindings": [
    {"item": {"value": "http://www.wikidata.org/entity/Q1"}, "itemLabel": {"value": "Kara Höyük"},
     "coord": {"value": "Point(34.1 38.1)"}, "ke": {"value": "12345"}},
    {"item": {"value": "http://www.wikidata.org/entity/Q1"}, "itemLabel": {"value": "Kara Höyük"},
     "coord": {"value": "Point(34.1 38.1)"}},
    {"item": {"value": "http://www.wikidata.org/entity/Q2"}, "itemLabel": {"value": "Tumulus"},
     "coord": {"value": "Point(34.05 38.02)"}},
]}}
OVERPASS = {"elements": [
    {"type": "node", "id": 1, "lat": 38.15, "lon": 34.15, "tags": {"historic": "archaeological_site", "name": "Ören"}},
    {"type": "way", "id": 2, "center": {"lat": 38.12, "lon": 34.02}, "tags": {"landuse": "quarry"}},
    {"type": "node", "id": 3, "lat": 38.18, "lon": 34.18, "tags": {"natural": "peak", "name": "Ak Höyük"}},
    {"type": "node", "id": 4, "lat": 38.19, "lon": 34.19, "tags": {"natural": "peak", "name": "Kızıltepe"}},
    {"type": "node", "id": 5, "lat": 38.03, "lon": 34.19, "tags": {"natural": "volcano"}},
    {"type": "way", "id": 6, "tags": {"landuse": "industrial"}},  # no centre: skipped
    {"type": "node", "id": 7, "lat": 38.07, "lon": 34.07, "tags": {"power": "tower"}},
]}


class TestInventory(unittest.TestCase):
    def setUp(self) -> None:
        for target in ("requests.get", "requests.post"):
            p = mock.patch(target, side_effect=_no_network)
            p.start()
            self.addCleanup(p.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name) / "inventory_cache.json"

    def _get(self, url, **_kw):
        if url == inventory.WIKIDATA_URL:
            return _resp(WIKIDATA)
        raise requests.Timeout("vici slow")

    def _fetch(self):
        with mock.patch("pipeline.inventory.requests.get", side_effect=self._get) as get, \
                mock.patch("pipeline.osm.requests.post", return_value=_resp(OVERPASS)) as post, \
                contextlib.redirect_stdout(io.StringIO()) as out:
            sites, status = fetch_inventory(BBOX, self.cache)
        return sites, status, get, post, out.getvalue()

    def test_sources_merged_and_failed_source_skipped(self) -> None:
        sites, status, _, _, log = self._fetch()
        self.assertEqual(status["wikidata"], "ok")
        self.assertEqual(status["osm"], "ok")
        self.assertTrue(status["vici"].startswith("skipped"))
        wd = [s for s in sites if s["source"] == "wikidata"]
        self.assertEqual(len(wd), 2)  # duplicate binding rows collapse into one item
        self.assertEqual(next(s for s in wd if s["name"] == "Kara Höyük")["kulturenvanteri_id"], "12345")
        kinds = {s["name"]: s["kind"] for s in sites if s["source"] == "osm"}
        self.assertEqual(kinds["Ören"], "site")
        self.assertEqual(kinds["Ak Höyük"], "site")
        self.assertEqual(kinds["Kızıltepe"], "peak")
        self.assertIn("quarry", kinds.values())
        self.assertIn("volcano", kinds.values())
        self.assertNotIn("industrial", kinds.values())
        self.assertIn("tower", kinds.values())
        self.assertNotIn("38.1", log)  # no coordinates in the log
        self.assertIn("vici", log)

    def test_cache_reused_and_failed_source_retried(self) -> None:
        self._fetch()
        cached = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertEqual(set(next(iter(cached.values()))), {"wikidata", "osm"})
        sites, status, get, post, _ = self._fetch()
        self.assertEqual(status["wikidata"], "cached")
        self.assertEqual(post.call_count, 0)
        self.assertEqual(get.call_count, 1)  # only Vici, which failed last time
        self.assertTrue(sites)

    def test_wikidata_query_uses_requested_ids(self) -> None:
        q = inventory._wikidata_query(BBOX)
        for token in ("P11729", "Q839954", "Q575759", "Q15661340", "Q34023", "Point(34.0 38.0)", "Point(34.2 38.2)"):
            self.assertIn(token, q)

    def test_match_inventory_nearest_within_radius(self) -> None:
        sites, *_ = self._fetch()
        hit = match_inventory(38.1015, 34.1, sites)
        self.assertEqual(hit["name"], "Kara Höyük")
        self.assertEqual(hit["kulturenvanteri_id"], "12345")
        self.assertAlmostEqual(hit["dist_m"], 167.0, delta=2.0)
        self.assertIsNone(match_inventory(38.11, 34.1, sites))  # ~1.1 km away: UNLISTED
        self.assertIsNone(match_inventory(38.12, 34.02, sites))  # the quarry is not a site
        self.assertEqual(match_inventory(38.12, 34.02, sites, kinds=("quarry",))["source"], "osm")

    def test_osm_cell_retried_as_quarters_and_deduplicated(self) -> None:
        bbox = (34.0, 38.0, 34.2, 38.2)
        shared = dict(name="Deneme Höyük", lat=38.1, lon=34.1, source="osm", kind="site", kulturenvanteri_id="")

        def once(b, _t):
            if b == bbox:
                return None, "HTTP 502"
            return [shared, dict(shared, name=f"q{b[0]:.1f}{b[1]:.1f}", lat=b[1] + 0.01)], "ok"

        with mock.patch.object(inventory, "_osm_inventory_once", side_effect=once):
            recs, status = inventory.fetch_osm_inventory(bbox)
            self.assertEqual(status, "ok")
            self.assertEqual(len(recs), 5)  # 4 quarter-only records + the shared way once
            self.assertEqual(inventory.fetch_osm_inventory(bbox, splits=0), (None, "HTTP 502"))

        def quarter_down(b, _t):
            return (None, "HTTP 504") if b != bbox and b[:2] == (34.0, 38.0) else once(b, _t)

        with mock.patch.object(inventory, "_osm_inventory_once", side_effect=quarter_down):
            recs, status = inventory.fetch_osm_inventory(bbox)
            self.assertIsNone(recs)
            self.assertIn("HTTP 502", status)

    def test_unlisted_only_when_required_sources_answered(self) -> None:
        self.assertEqual(unlisted_status({"wikidata": "ok", "osm": "cached", "vici": "skipped"}), "UNLISTED")
        self.assertEqual(unlisted_status({"wikidata": "ok", "osm": "HTTP 502"}), "INVENTORY_INCOMPLETE")
        self.assertEqual(unlisted_status({"wikidata": "cached"}), "INVENTORY_INCOMPLETE")
        self.assertEqual(unlisted_status({}), "INVENTORY_INCOMPLETE")

    def test_distance_is_metric(self) -> None:
        self.assertAlmostEqual(distance_m(38.0, 34.0, 38.0, 34.01), 877.3, delta=1.0)


if __name__ == "__main__":
    unittest.main()
