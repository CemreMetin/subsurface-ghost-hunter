import json
import tempfile
import unittest
from pathlib import Path

from pipeline.roads import (
    LOST_STATION_WINDOWS,
    annotate_point,
    load_roads,
    matching_station_windows,
    nearest_road,
)


class TestRoads(unittest.TestCase):
    def test_load_and_nearest_road_distance(self):
        fc = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "properties": {"id": "seg1", "type": "Main Road", "certainty": "Certain"},
                    "geometry": {"type": "LineString", "coordinates": [[34.50, 37.80], [34.70, 37.80]]},
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "roads.geojson"
            p.write_text(json.dumps(fc), encoding="utf-8")
            segs = load_roads(p)
            self.assertEqual(len(segs), 1)
            # Point right on segment -> ~0 km
            hit = nearest_road(34.60, 37.80, segs)
            self.assertIsNotNone(hit)
            self.assertLess(hit["road_dist_km"], 0.05)
            self.assertEqual(hit["road_type"], "Main Road")
            # Point 0.05 deg (~5.56 km) north of segment
            hit2 = nearest_road(34.60, 37.85, segs)
            self.assertAlmostEqual(hit2["road_dist_km"], 5.56, delta=0.15)

    def test_station_window_matches_scolla_and_tracias(self):
        # ~22 km NE of Eski Andaval (34.717, 38.017) -> Scolla
        hits = matching_station_windows(34.86, 38.18, LOST_STATION_WINDOWS)
        self.assertIn("Scolla", hits)
        # ~23 km NW of Tyana (34.570, 37.826) -> Tracias (near Kinik Hoyuk)
        hits2 = matching_station_windows(34.38, 37.96, LOST_STATION_WINDOWS)
        self.assertIn("Tracias", hits2)
        # Far away point -> no window
        self.assertEqual(matching_station_windows(32.0, 39.5, LOST_STATION_WINDOWS), [])

    def test_annotate_point_never_drops_when_empty(self):
        ann = annotate_point(34.5, 37.8, [])
        self.assertIsNone(ann["road_dist_km"])
        self.assertEqual(ann["station_windows"], [])


if __name__ == "__main__":
    unittest.main()
