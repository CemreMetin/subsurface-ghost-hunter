"""
GÖKTÜRK-2 L3B (2.5 m, 4-band R/G/B/NIR, orthorectified UTM) & 1968 CORONA KH-4B GeoTIFF reader.

Key design choices:
- GÖKTÜRK-2 L3B swaths are diagonally rotated; scene matching uses the exact KML outer
  polygon (ray-casting point-in-polygon) rather than the axis-aligned bounding box,
  avoiding black nodata corner false matches.
- Archives from gezgin.gov.tr use LZMA compression (ZIP_LZMA), which GDAL /vsizip/ cannot
  read directly; ensure_extracted() lazily unpacks scenes into a gitignored local cache.
- Band order verified empirically on L3B CBUG scenes: (0=Red, 1=Green, 2=Blue, 3=NIR).
"""
from __future__ import annotations

import math
import os
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from rasterio.transform import from_origin
from rasterio.warp import transform
from rasterio.windows import from_bounds

BAND_R, BAND_G, BAND_B, BAND_NIR = 0, 1, 2, 3
DEFAULT_CACHE_DIR = Path("data/gokturk2_cache")
GK2_PX_M = 2.5  # L3 product grid; geographic scenes are warped onto it


@dataclass(frozen=True)
class GokturkScene:
    stem: str
    date: str  # YYYY-MM-DD
    month: int
    cloud: float  # percent of the scene (KML 'cloud' field; values above 1 occur)
    polygon: Tuple[Tuple[float, float], ...]  # (lon, lat) ring
    bbox: Tuple[float, float, float, float]  # (min_lon, min_lat, max_lon, max_lat)
    zip_path: Path


def point_in_polygon(lon: float, lat: float, polygon: Sequence[Tuple[float, float]]) -> bool:
    """Standard even-odd ray-casting point-in-polygon test (pure Python, zero deps)."""
    n = len(polygon)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) + 1e-15) + xi
        ):
            inside = not inside
        j = i
    return inside


def parse_gokturk_kml(kml_path: Path) -> Optional[GokturkScene]:
    """Parse a GÖKTÜRK-2 L3B KML file into a GokturkScene with exact outer polygon."""
    text = kml_path.read_text(encoding="utf-8", errors="ignore")
    stem = kml_path.stem

    # Date: prefer SimpleData name="date", fall back to filename YYYYMMDD
    m_date = re.search(r'<SimpleData\s+name="date">\s*(\d{4}-\d{2}-\d{2})', text, re.I)
    if m_date:
        date_str = m_date.group(1)
    else:
        m_fn = re.search(r"(\d{4})(\d{2})(\d{2})UTM", stem)
        date_str = f"{m_fn.group(1)}-{m_fn.group(2)}-{m_fn.group(3)}" if m_fn else "0000-00-00"
    try:
        month = int(date_str.split("-")[1])
    except (IndexError, ValueError):
        month = 0

    m_cloud = re.search(r'<SimpleData\s+name="cloud">\s*([^<]+)</SimpleData>', text, re.I)
    try:
        cloud = float(m_cloud.group(1).strip()) if m_cloud else 0.0
    except ValueError:
        cloud = 0.0

    # Parse the largest outerBoundaryIs polygon ring
    best_ring: List[Tuple[float, float]] = []
    for m_poly in re.finditer(r"<coordinates>(.*?)</coordinates>", text, flags=re.S | re.I):
        ring: List[Tuple[float, float]] = []
        for tok in m_poly.group(1).strip().split():
            parts = tok.split(",")
            if len(parts) >= 2:
                try:
                    ring.append((float(parts[0]), float(parts[1])))
                except ValueError:
                    continue
        if len(ring) > len(best_ring):
            best_ring = ring

    if len(best_ring) < 3:
        return None

    lons = [p[0] for p in best_ring]
    lats = [p[1] for p in best_ring]
    bbox = (min(lons), min(lats), max(lons), max(lats))
    zip_path = kml_path.parent / f"{stem}-L3.zip"
    return GokturkScene(
        stem=stem,
        date=date_str,
        month=month,
        cloud=cloud,
        polygon=tuple(best_ring),
        bbox=bbox,
        zip_path=zip_path,
    )


def index_bundle(bundle_dir: Path | str) -> List[GokturkScene]:
    """Index all GÖKTÜRK-2 KML footprints recursively in a bundle directory (deduped by stem)."""
    root = Path(bundle_dir)
    if not root.exists():
        return []
    scenes: List[GokturkScene] = []
    seen: set[str] = set()
    for kml in sorted(root.rglob("*.kml")):
        sc = parse_gokturk_kml(kml)
        if sc is not None and sc.stem not in seen:
            seen.add(sc.stem)
            scenes.append(sc)
    return scenes


def scenes_covering(
    lon: float,
    lat: float,
    scenes: Sequence[GokturkScene],
    max_cloud_pct: float = 10.0,
    exclude_months: Sequence[int] = (12, 1, 2),
) -> List[GokturkScene]:
    """Return all scenes whose exact polygon covers (lon, lat), passing cloud/season filters."""
    hits: List[GokturkScene] = []
    for sc in scenes:
        if sc.cloud > max_cloud_pct:
            continue
        if sc.month in exclude_months:
            continue
        b = sc.bbox
        if not (b[0] <= lon <= b[2] and b[1] <= lat <= b[3]):
            continue
        if point_in_polygon(lon, lat, sc.polygon):
            hits.append(sc)
    # Prefer summer/early-autumn dry months (Aug, Jul, Sep, Oct) then newest date
    pref = {8: 0, 7: 1, 9: 2, 10: 3, 6: 4, 5: 5}
    hits.sort(key=lambda s: (pref.get(s.month, 9), -int(s.date.replace("-", "") or 0)))
    return hits


def ensure_extracted(scene: GokturkScene, cache_dir: Path = DEFAULT_CACHE_DIR) -> Path:
    """
    Lazily unpack the scene's .tif from its LZMA zip into cache_dir and return its path.

    The tif is written to '.part' and renamed only when complete, so an interrupted 750 MB
    extraction never leaves a truncated file that later runs would trust.
    """
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    tif = cache_dir / f"{scene.stem}.tif"
    if tif.exists():
        return tif
    if not scene.zip_path.exists():
        raise FileNotFoundError(f"GÖKTÜRK-2 archive missing: {scene.zip_path}")
    part = tif.with_name(tif.name + ".part")
    with zipfile.ZipFile(scene.zip_path) as zf:
        member = next((n for n in zf.namelist() if Path(n).name == tif.name), None)
        if member is None:
            raise FileNotFoundError(f"{tif.name} not found inside {scene.zip_path.name}")
        with zf.open(member) as src, open(part, "wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
    part.replace(tif)
    return tif


def read_gokturk_chip(
    tif_path: Path | str,
    lon: float,
    lat: float,
    half_m: float = 600.0,
) -> Tuple[np.ndarray, float]:
    """
    Read a (4, H, W) float32 chip centred on (lon, lat) and return (chip, valid_fraction).

    Geographic scenes (some 2019 tiles are EPSG:4326) are warped to the point's UTM zone first, so every
    chip has square metric pixels and the datum shift is handled by GDAL. A file without a CRS gives an
    empty chip and 0.0 instead of failing.
    """
    with rasterio.open(tif_path) as ds:
        if ds.crs is None:
            return np.zeros((4, 0, 0), dtype=np.float32), 0.0
        if ds.crs.is_geographic:
            utm = f"EPSG:{(32600 if lat >= 0 else 32700) + int((lon + 180.0) // 6.0) + 1}"
            xs, ys = transform("EPSG:4326", utm, [lon], [lat])
            n = int(round(2.0 * half_m / GK2_PX_M))
            dst = from_origin(xs[0] - half_m, ys[0] + half_m, GK2_PX_M, GK2_PX_M)
            with WarpedVRT(ds, crs=utm, transform=dst, width=n, height=n, nodata=0,
                           resampling=Resampling.bilinear) as vrt:
                arr = vrt.read().astype(np.float32)
        else:
            xs, ys = transform("EPSG:4326", ds.crs, [lon], [lat])
            cx, cy = xs[0], ys[0]
            win = from_bounds(cx - half_m, cy - half_m, cx + half_m, cy + half_m, ds.transform)
            arr = ds.read(window=win, boundless=True, fill_value=0).astype(np.float32)
    valid = (arr[0] > 0) & (arr[1] > 0) & (arr[2] > 0) & (arr[3] > 0)
    frac = float(np.mean(valid)) if valid.size else 0.0
    return arr, frac


def read_corona_chip(
    corona_paths: Sequence[Path | str],
    lon: float,
    lat: float,
    half_m: float = 600.0,
) -> Tuple[Optional[np.ndarray], float]:
    """
    Read a single-band float32 CORONA chip (2 * half_m on a side) from the first GeoTIFF covering
    (lon, lat). The point is moved into each file's own CRS, so geographic (CAST Atlas, EPSG:4326)
    and projected (UTM) files both match; files without a CRS are skipped.
    """
    dlat = half_m / 111320.0
    dlon = half_m / max(111320.0 * math.cos(math.radians(lat)), 1.0)
    for cp in corona_paths:
        p = Path(cp)
        if not p.exists():
            continue
        with rasterio.open(p) as ds:
            if ds.crs is None:
                continue
            xs, ys = transform("EPSG:4326", ds.crs, [lon], [lat])
            cx, cy = xs[0], ys[0]
            hx, hy = (dlon, dlat) if ds.crs.is_geographic else (half_m, half_m)
            b = ds.bounds
            if not (b.left <= cx <= b.right and b.bottom <= cy <= b.top):
                continue
            win = from_bounds(cx - hx, cy - hy, cx + hx, cy + hy, ds.transform)
            arr = ds.read(1, window=win, boundless=True, fill_value=0).astype(np.float32)
            frac = float(np.mean(arr > 0)) if arr.size else 0.0
            if frac >= 0.5:
                return arr, frac
    return None, 0.0


def compute_gokturk_indices(chip: np.ndarray) -> Dict[str, np.ndarray]:
    """
    Compute 2.5 m archaeological indices from a (4, H, W) R/G/B/NIR GÖKTÜRK-2 chip:
      - NDVI: (NIR - R) / (NIR + R), NaN on nodata
      - BRIGHT: visible luminance (0.30 R + 0.59 G + 0.11 B), NaN on nodata
      - HP_TEX: local high-pass texture magnitude |luma - blur(luma, sigma=8 px = 20 m)|
    """
    valid = (chip[BAND_R] > 0) & (chip[BAND_G] > 0) & (chip[BAND_B] > 0) & (chip[BAND_NIR] > 0)
    r = chip[BAND_R].astype(np.float32)
    g = chip[BAND_G].astype(np.float32)
    b = chip[BAND_B].astype(np.float32)
    nir = chip[BAND_NIR].astype(np.float32)

    with np.errstate(all="ignore"):
        ndvi = np.where(valid & ((nir + r) > 0), (nir - r) / (nir + r), np.nan).astype(np.float32)
    luma = 0.30 * r + 0.59 * g + 0.11 * b
    bright = np.where(valid, luma, np.nan).astype(np.float32)

    # Fill nodata with median before Gaussian blur to avoid edge ringing
    fill = float(np.nanmedian(bright)) if np.any(valid) else 0.0
    luma_filled = np.where(valid, luma, fill).astype(np.float32)
    hp = np.abs(luma_filled - cv2.GaussianBlur(luma_filled, (0, 0), 8.0))
    hp_tex = np.where(valid, hp, np.nan).astype(np.float32)

    return {"NDVI": ndvi, "BRIGHT": bright, "HP_TEX": hp_tex}
