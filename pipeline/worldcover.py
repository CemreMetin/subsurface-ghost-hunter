"""0-PU land cover around a candidate from ESA WorldCover 2021 v200 (10 m, free on AWS Open Data)."""
import math
from pathlib import Path
from typing import Dict, Optional, Sequence, Tuple

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.merge import merge
from rasterio.warp import reproject

from pipeline.dem import DemError, cached_download, pad_bbox

WC_URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/{name}"
WC_CACHE = Path("data/worldcover_cache")
CLASSES = {"built_frac": (50,), "tree_frac": (10,), "water_frac": (80, 90), "rural_frac": (30, 40)}


def tile_name(lat: float, lon: float) -> str:
    """WorldCover tiles are 3x3 degrees, named after their south-west corner."""
    lat0, lon0 = math.floor(lat / 3) * 3, math.floor(lon / 3) * 3
    ns, ew = ("N" if lat0 >= 0 else "S"), ("E" if lon0 >= 0 else "W")
    return f"ESA_WorldCover_10m_2021_v200_{ns}{abs(lat0):02d}{ew}{abs(lon0):03d}_Map.tif"


def landcover_fractions(lat: float, lon: float, r_core_m: float = 120.0, cache_dir: Path = WC_CACHE) -> Dict[str, float]:
    """Share of built (50), tree (10), water (80, 90) and crop/grass (30, 40) pixels in the core disc; NaN off-map."""
    bbox = pad_bbox((lon, lat, lon, lat), r_core_m)
    names = {tile_name(y, x) for y in (bbox[1], bbox[3]) for x in (bbox[0], bbox[2])}
    paths = [p for n in sorted(names) if (p := cached_download(WC_URL.format(name=n), Path(cache_dir) / n))]
    if not paths:
        return {k: float("nan") for k in CLASSES}
    srcs = [rasterio.open(p) for p in paths]
    try:
        arr, tf = merge(srcs, bounds=bbox, nodata=0)
    finally:
        for s in srcs:
            s.close()
    cls = arr[0]
    rows, cols = np.mgrid[0 : cls.shape[0], 0 : cls.shape[1]]
    px_lon, px_lat = tf.c + (cols + 0.5) * tf.a, tf.f + (rows + 0.5) * tf.e
    d = np.hypot((px_lat - lat) * 111320.0, (px_lon - lon) * 111320.0 * math.cos(math.radians(lat)))
    vals = cls[(d <= r_core_m) & (cls > 0)]
    if vals.size == 0:
        return {k: float("nan") for k in CLASSES}
    return {k: float(np.isin(vals, v).mean()) for k, v in CLASSES.items()}


def landcover_veto(wc: Dict[str, float], built_max: float, tree_max: float, water_max: float) -> Optional[str]:
    """Reason a candidate fails the land-cover screen, or None. Missing or NaN fractions fail closed."""
    for key, limit, reason in (("built_frac", built_max, "BUILT_WC"), ("water_frac", water_max, "WATER_WC"),
                               ("tree_frac", tree_max, "TREE_WC")):
        v = wc.get(key)
        if v is None or not math.isfinite(v):
            return "WC_UNAVAILABLE"
        if v >= limit:
            return reason
    return None


def nonrural_mask(transform: rasterio.Affine, shape: Tuple[int, int], classes: Sequence[int] = (50, 80, 90),
                  min_share: float = 0.5, cache_dir: Path = WC_CACHE) -> np.ndarray:
    """
    True where at least min_share of a geographic grid cell (e.g. a GLO-30 pixel) is WorldCover built-up or
    water. GLO-30 is a surface model, so roofs and shore steps look like mounds; masking them before the
    peak search keeps them out of the candidate list. Raises DemError when a WorldCover tile is missing.
    """
    h, w = shape
    west, north = transform.c, transform.f
    east, south = west + transform.a * w, north + transform.e * h
    names = {tile_name(y, x) for y in (south, north) for x in (west, east)}
    paths = [cached_download(WC_URL.format(name=n), Path(cache_dir) / n) for n in sorted(names)]
    if not all(paths):
        raise DemError("WorldCover tile unavailable for the land-cover mask")
    srcs = [rasterio.open(p) for p in paths]
    try:
        arr, tf = merge(srcs, bounds=(west, south, east, north), nodata=0)
    finally:
        for s in srcs:
            s.close()
    hit = np.isin(arr[0], classes).astype(np.float32)
    share = np.zeros(shape, dtype=np.float32)
    reproject(hit, share, src_transform=tf, src_crs="EPSG:4326", dst_transform=transform, dst_crs="EPSG:4326",
              resampling=Resampling.average)
    return share >= min_share
