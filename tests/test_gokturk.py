import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np
import rasterio

sys.path.insert(0, str(Path(__file__).parent))
from gk2_fixtures import X0, Y0, utm_to_lonlat, write_scene, write_tif  # noqa: E402

from pipeline.gokturk import (  # noqa: E402
    compute_gokturk_indices,
    ensure_extracted,
    index_bundle,
    parse_gokturk_kml,
    point_in_polygon,
    read_corona_chip,
    read_gokturk_chip,
    scenes_covering,
)
from tools.local_25m_hunt import corona_contrast_at  # noqa: E402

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


class TestGokturkFiles(unittest.TestCase):
    def test_ensure_extracted_is_atomic_and_finds_member(self):
        with tempfile.TemporaryDirectory() as td:
            b, cache = Path(td) / "bundle", Path(td) / "cache"
            write_scene(b, "GKT2_A", "2022-07-10", X0, Y0, 20, 20)
            sc = index_bundle(b)[0]
            with mock.patch("pipeline.gokturk.shutil.copyfileobj", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    ensure_extracted(sc, cache)
            self.assertFalse((cache / "GKT2_A.tif").exists())  # an interrupted run leaves no trusted tif
            tif = ensure_extracted(sc, cache)
            self.assertTrue(tif.exists() and tif.stat().st_size > 0)

            with zipfile.ZipFile(sc.zip_path, "w") as zf:
                zf.writestr("other_name.tif", b"x")
            sc2 = sc.__class__(**{**sc.__dict__, "stem": "GKT2_B", "zip_path": sc.zip_path})
            with self.assertRaises(FileNotFoundError):
                ensure_extracted(sc2, cache)

    def test_read_corona_chip_matches_projected_and_geographic_files(self):
        lons, lats = utm_to_lonlat([X0 + 600.0], [Y0 + 600.0])
        lon, lat = lons[0], lats[0]
        with tempfile.TemporaryDirectory() as td:
            utm = write_tif(Path(td) / "corona_utm.tif", np.full((480, 480), 120, dtype=np.uint8), X0, Y0 + 1200.0,
                            px=(2.5, 2.5))
            chip, frac = read_corona_chip([utm], lon, lat, half_m=500.0)
            self.assertIsNotNone(chip)
            self.assertEqual(chip.shape, (400, 400))
            self.assertGreater(frac, 0.99)

            # Geographic, non-square in metres like the CAST Atlas files; bright 180 m disc on a dark field.
            d = 2.4e-5
            n = 1000
            ys, xs = np.mgrid[0:n, 0:n]
            plon = lon - n / 2 * d + (xs + 0.5) * d
            plat = lat + n / 2 * d - (ys + 0.5) * d
            dist = np.hypot((plon - lon) * 111320.0 * np.cos(np.radians(lat)), (plat - lat) * 111320.0)
            rng = np.random.default_rng(1)
            img = np.clip(rng.normal(80, 5, (n, n)), 1, 255).astype(np.uint8)
            img[dist <= 90.0] = 160
            geo = write_tif(Path(td) / "corona_geo.tif", img, lon - n / 2 * d, lat + n / 2 * d, crs="EPSG:4326",
                            px=(d, d))
            chip, _ = read_corona_chip([geo], lon, lat, half_m=500.0)
            self.assertNotEqual(chip.shape[0], chip.shape[1])
            _, z = corona_contrast_at([geo], lon, lat)
            self.assertIsNotNone(z)
            self.assertGreater(z, 3.0)

    def test_read_gokturk_chip_warps_geographic_scene_to_square_metric_pixels(self):
        lons, lats = utm_to_lonlat([X0 + 600.0], [Y0 + 600.0])
        lon, lat = lons[0], lats[0]
        d = 2.1e-5  # like the 2019 EPSG:4326 tiles: about 1.8 m E-W but 2.3 m N-S
        n = 1000
        ys, xs = np.mgrid[0:n, 0:n]
        plon = lon - n / 2 * d + (xs + 0.5) * d
        plat = lat + n / 2 * d - (ys + 0.5) * d
        dist = np.hypot((plon - lon) * 111320.0 * np.cos(np.radians(lat)), (plat - lat) * 111320.0)
        band = np.where(dist <= 90.0, 900, 300).astype(np.int16)
        with tempfile.TemporaryDirectory() as td:
            geo = write_tif(Path(td) / "gk2_geo.tif", np.stack([band] * 4), lon - n / 2 * d, lat + n / 2 * d,
                            crs="EPSG:4326", px=(d, d))
            chip, frac = read_gokturk_chip(geo, lon, lat, half_m=500.0)
            self.assertEqual(chip.shape, (4, 400, 400))
            self.assertGreater(frac, 0.99)
            disc = chip[0] > 600
            rows, cols = np.nonzero(disc)
            # A 90 m disc stays round on the 2.5 m grid: equal extent both ways, centred, right area.
            self.assertLessEqual(abs((rows.max() - rows.min()) - (cols.max() - cols.min())), 2)
            self.assertLessEqual(abs(rows.mean() - 199.5), 2.0)
            self.assertLessEqual(abs(cols.mean() - 199.5), 2.0)
            self.assertAlmostEqual(disc.sum() * 2.5 ** 2 / (np.pi * 90.0 ** 2), 1.0, delta=0.1)

            utm = write_tif(Path(td) / "gk2_utm.tif", np.full((4, 480, 480), 300, dtype=np.int16), X0, Y0 + 1200.0)
            self.assertEqual(read_gokturk_chip(utm, lon, lat, half_m=500.0)[0].shape, (4, 400, 400))

            bare = Path(td) / "no_crs.tif"
            with rasterio.open(bare, "w", driver="GTiff", width=8, height=8, count=4, dtype="int16") as ds:
                ds.write(np.full((4, 8, 8), 300, dtype=np.int16))
            chip, frac = read_gokturk_chip(bare, lon, lat)
            self.assertEqual(frac, 0.0)
            self.assertEqual(chip.size, 0)

    def test_index_bundle_recurses_and_deduplicates_stems(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_scene(root / "bundle_a", "GKT2_DUP", "2022-07-10", X0, Y0, 20, 20)
            write_scene(root / "bundle_b", "GKT2_DUP", "2022-07-10", X0, Y0, 20, 20)
            write_scene(root / "bundle_b", "GKT2_NEW", "2023-08-15", X0, Y0, 20, 20)
            scenes = index_bundle(root)
            self.assertEqual([s.stem for s in scenes], ["GKT2_DUP", "GKT2_NEW"])


if __name__ == "__main__":
    unittest.main()
