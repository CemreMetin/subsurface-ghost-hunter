import unittest
from unittest import mock

import cv2
import numpy as np
from rasterio.transform import from_bounds

from core.crypto import coord_hash, decrypt_coords, encrypt_coords
from pipeline.cdse import CdseApiError, fetch_yearly_composite
from pipeline.ghost_math import _count_roman_geometry, analyze_multiyear_tile
from pipeline.grid import generate_grid_tiles, parse_bbox


def _make_5year_stack(
    *,
    buried_roman_villa: bool = False,
    visible_in_rgb: bool = False,
    only_one_year: bool = False,
    modern_concrete: bool = False,
    add_paleochannel: bool = False,
    add_spring: bool = False,
):
    """Build a synthetic 5-year (5, 7, 256, 256) Sentinel-2 L2A stack for testing."""
    rng = np.random.default_rng(2026)
    h, w = 256, 256
    stack = np.zeros((5, 7, h, w), dtype=np.float32)

    for y in range(5):
        # Uniform Anatolian wheat field background
        stack[y, 0] = rng.uniform(0.11, 0.13, (h, w))  # R
        stack[y, 1] = rng.uniform(0.13, 0.15, (h, w))  # G
        stack[y, 2] = rng.uniform(0.08, 0.10, (h, w))  # B
        stack[y, 3] = rng.uniform(0.42, 0.46, (h, w))  # NDVI
        stack[y, 4] = rng.uniform(0.32, 0.36, (h, w))  # NDRE
        stack[y, 5] = rng.uniform(0.12, 0.16, (h, w))  # NDMI
        stack[y, 6] = rng.uniform(-0.18, -0.14, (h, w))  # NDBI

        if modern_concrete:
            stack[y, 6] = 0.22

        apply_structure = buried_roman_villa and (not only_one_year or y == 2)
        if apply_structure:
            # Buried rectangular Roman foundation with interior walls
            walls = np.zeros((h, w), dtype=bool)
            walls[20:23, 20:84] = True
            walls[81:84, 20:84] = True
            walls[20:84, 20:23] = True
            walls[20:84, 81:84] = True
            walls[50:53, 20:84] = True
            walls[20:84, 50:53] = True

            # Buried stone starves roots -> persistent NDVI/NDRE/NDMI drop
            stack[y, 3][walls] -= 0.18
            stack[y, 4][walls] -= 0.16
            stack[y, 5][walls] -= 0.12

            if visible_in_rgb:
                # Modern road/wall clearly visible on Google Earth RGB
                stack[y, 0][walls] = 0.32
                stack[y, 1][walls] = 0.32
                stack[y, 2][walls] = 0.32

        if add_paleochannel:
            # Sinuous buried ancient riverbed (persistent high SWIR moisture)
            for col in range(130, 240):
                row = int(170 + 18 * np.sin((col - 130) / 14.0))
                stack[y, 5][row - 1 : row + 2, col] += 0.20

        if add_spring:
            # Compact drought-resistant wet spot (ancient cistern/spring)
            stack[y, 5][200:203, 40:43] += 0.35

    transform = from_bounds(34.50, 37.80, 34.523, 37.818, w, h)
    return [2022, 2023, 2024, 2025, 2026], stack, transform


def _add_parcel_grid(stack: np.ndarray, seed: int = 3) -> None:
    """Modern 4x4 field grid: neighbouring crops differ in NDVI/NDRE every year, RGB stays identical."""
    offsets = np.random.default_rng(seed).choice([-0.06, 0.0, 0.06], size=(4, 4))
    for y in range(stack.shape[0]):
        for r in range(4):
            for c in range(4):
                block = (slice(r * 64, (r + 1) * 64), slice(c * 64, (c + 1) * 64))
                stack[y, 3][block] += offsets[r, c]
                stack[y, 4][block] += 0.8 * offsets[r, c]


class TestGhostPipeline(unittest.TestCase):
    def test_encrypted_coords_roundtrip_and_tamper(self) -> None:
        secret = "nigde-secret-key-2026"
        token = encrypt_coords(37.87543, 34.61234, secret)
        self.assertTrue(token.startswith("v1:"))
        lat, lon = decrypt_coords(token, secret)
        self.assertAlmostEqual(lat, 37.87543, places=5)
        self.assertAlmostEqual(lon, 34.61234, places=5)

        with self.assertRaises(ValueError):
            decrypt_coords(token, "wrong-secret")

        h1 = coord_hash(37.87543, 34.61234, secret)
        self.assertEqual(len(h1), 64)

    def test_grid_tiles_generation(self) -> None:
        bbox = parse_bbox("34.50, 37.80, 34.62, 37.90")
        tiles = generate_grid_tiles(bbox, tile_km=2.0, overlap_ratio=0.10)
        self.assertGreater(len(tiles), 15)
        self.assertEqual(tiles[0].index, 0)
        self.assertEqual(tiles[-1].index, len(tiles) - 1)

    def test_buried_roman_villa_detected(self) -> None:
        years, stack, tf = _make_5year_stack(buried_roman_villa=True, visible_in_rgb=False)
        cands, _, _ = analyze_multiyear_tile(0, years, stack, tf)
        self.assertGreaterEqual(len(cands), 1)
        top = cands[0]
        self.assertGreater(top.ghost_index, 1.5)
        self.assertGreaterEqual(top.temporal_persistence, 0.80)
        self.assertLess(top.rgb_visibility, 0.30)
        self.assertGreater(top.ortho_pairs, 0)

    def test_visible_modern_road_vetoed(self) -> None:
        years, stack, tf = _make_5year_stack(buried_roman_villa=True, visible_in_rgb=True)
        cands, _, vetos = analyze_multiyear_tile(1, years, stack, tf)
        self.assertEqual(len(cands), 0)
        self.assertGreater(vetos.get("SURFACE_VISIBLE", 0), 0)

    def test_single_year_tractor_track_erased(self) -> None:
        years, stack, tf = _make_5year_stack(buried_roman_villa=True, only_one_year=True)
        cands, _, _ = analyze_multiyear_tile(2, years, stack, tf)
        self.assertEqual(len(cands), 0)

    def test_modern_concrete_vetoed(self) -> None:
        years, stack, tf = _make_5year_stack(buried_roman_villa=True, modern_concrete=True)
        cands, _, vetos = analyze_multiyear_tile(3, years, stack, tf)
        self.assertEqual(len(cands), 0)
        self.assertGreater(vetos.get("BUILT_UP", 0), 0)

    def test_scientific_byproducts_extracted(self) -> None:
        years, stack, tf = _make_5year_stack(add_paleochannel=True, add_spring=True)
        _, bps, _ = analyze_multiyear_tile(4, years, stack, tf)
        kinds = {bp.kind for bp in bps}
        self.assertIn("paleochannel", kinds)
        self.assertIn("subsurface_spring", kinds)

    def test_broken_single_line_is_not_a_parallel_pair(self) -> None:
        collinear = np.array([[[10, 50, 40, 50]], [[44, 50, 80, 50]]], dtype=np.int32)
        _, _, parallel = _count_roman_geometry(collinear)
        self.assertEqual(parallel, 0)

        side_by_side = np.array([[[10, 50, 40, 50]], [[10, 60, 40, 60]]], dtype=np.int32)
        _, _, parallel = _count_roman_geometry(side_by_side)
        self.assertEqual(parallel, 1)

    def test_rgb_invisible_parcel_edges_rejected(self) -> None:
        years, stack, tf = _make_5year_stack()
        _add_parcel_grid(stack)
        cands, _, vetos = analyze_multiyear_tile(5, years, stack, tf)
        self.assertEqual(len(cands), 0)
        self.assertGreater(vetos.get("CADASTRE_ALIGNED", 0), 0)

    def test_rotated_villa_survives_inside_parcel_grid(self) -> None:
        years, stack, tf = _make_5year_stack()
        _add_parcel_grid(stack)
        walls = np.zeros((256, 256), np.uint8)
        cv2.polylines(walls, [cv2.boxPoints(((150, 110), (60, 60), 30)).astype(np.int32)], True, 1, 3)
        for y in range(5):
            stack[y, 3][walls > 0] -= 0.18
            stack[y, 4][walls > 0] -= 0.16
        cands, _, _ = analyze_multiyear_tile(6, years, stack, tf)
        self.assertGreaterEqual(len(cands), 1)

    def test_cdse_refreshes_token_on_401_and_stops_on_403(self) -> None:
        auth = mock.Mock(token="old")
        auth.refresh.side_effect = lambda: setattr(auth, "token", "new")
        expired, quota = mock.Mock(ok=False, status_code=401), mock.Mock(ok=False, status_code=403)
        with mock.patch("pipeline.cdse.requests.post", side_effect=[expired, quota]) as post:
            with self.assertRaises(CdseApiError) as ctx:
                fetch_yearly_composite(auth, (34.5, 37.8, 34.52, 37.82), 2024)
        auth.refresh.assert_called_once()
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer new")
        self.assertIn("403", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
