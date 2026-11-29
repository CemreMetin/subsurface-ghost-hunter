"""0-PU land cover around a candidate from ESA WorldCover 2021 v200 (10 m, free on AWS Open Data)."""
import math
from pathlib import Path
from typing import Dict

import numpy as np
import rasterio
from rasterio.merge import merge

from pipeline.dem import cached_download, pad_bbox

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
