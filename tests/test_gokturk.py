import tempfile
import unittest
from pathlib import Path

import numpy as np

from pipeline.gokturk import (
    compute_gokturk_indices,
    parse_gokturk_kml,
    point_in_polygon,
    scenes_covering,
)

SAMPLE_KML = """<?xml version="1.0" encoding="utf-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <Placemark>
      <ExtendedData>
        <SchemaData schemaUrl="#TEST">
          <SimpleData name="name">GKT2_L3B_21_TEST_0HGM250CBUG20220812UTM</SimpleData>
          <SimpleData name="date">2022-08-12 00:00:00</SimpleData>
          <SimpleData name="cloud">0.02</SimpleData>
        </SchemaData>
      </ExtendedData>
      <MultiGeometry><Polygon><outerBoundaryIs><LinearRing><coordinates>
        34.0,37.0 34.2,37.0 34.3,37.2 34.1,37.2 34.0,37.0
      </coordinates></LinearRing></outerBoundaryIs></Polygon></MultiGeometry>
    </Placemark>
  </Document>
</kml>
"""


class TestGokturk(unittest.TestCase):
    def test_point_in_rotated_polygon_rejects_bbox_corner(self):
        poly = [(34.0, 37.0), (34.2, 37.0), (34.3, 37.2), (34.1, 37.2)]
        self.assertTrue(point_in_polygon(34.15, 37.10, poly))
        self.assertFalse(point_in_polygon(34.01, 37.19, poly))
        self.assertFalse(point_in_polygon(34.29, 37.01, poly))

    def test_parse_kml_and_scenes_covering(self):
        with tempfile.TemporaryDirectory() as td:
            kml = Path(td) / "GKT2_L3B_21_TEST_0HGM250CBUG20220812UTM.kml"
            kml.write_text(SAMPLE_KML, encoding="utf-8")
            sc = parse_gokturk_kml(kml)
            self.assertIsNotNone(sc)
            self.assertEqual(sc.date, "2022-08-12")
            self.assertEqual(sc.month, 8)
            self.assertAlmostEqual(sc.cloud, 0.02)

            self.assertEqual(len(scenes_covering(34.15, 37.10, [sc])), 1)
            self.assertEqual(len(scenes_covering(34.01, 37.19, [sc])), 0)
            self.assertEqual(len(scenes_covering(34.15, 37.10, [sc], max_cloud_pct=0.01)), 0)
            self.assertEqual(len(scenes_covering(34.15, 37.10, [sc], exclude_months=(8,))), 0)

    def test_cloud_is_percent_not_fraction(self):
        # Real L3B KMLs carry values like 1.67 (percent); the 10 % default must keep them.
        with tempfile.TemporaryDirectory() as td:
            kml = Path(td) / "GKT2_L3B_21_TEST_0HGM250CBUG20220812UTM.kml"
            kml.write_text(SAMPLE_KML.replace(">0.02<", ">1.67<"), encoding="utf-8")
            sc = parse_gokturk_kml(kml)
            self.assertEqual(len(scenes_covering(34.15, 37.10, [sc])), 1)
            self.assertEqual(len(scenes_covering(34.15, 37.10, [sc], max_cloud_pct=1.0)), 0)

    def test_compute_gokturk_indices_ndvi_and_nodata(self):
        chip = np.zeros((4, 64, 64), dtype=np.float32)
        chip[0, :, :] = 100.0
        chip[1, :, :] = 150.0
        chip[2, :, :] = 120.0
        chip[3, :, :] = 300.0
        chip[:, :4, :4] = 0.0

        idx = compute_gokturk_indices(chip)
        self.assertTrue(np.isnan(idx["NDVI"][0, 0]))
        self.assertTrue(np.isclose(idx["NDVI"][32, 32], 0.5, atol=1e-4))
        self.assertTrue(np.isnan(idx["BRIGHT"][0, 0]))
        self.assertTrue(np.isfinite(idx["HP_TEX"][32, 32]))


if __name__ == "__main__":
    unittest.main()
