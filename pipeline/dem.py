"""
0-PU plain-mound finder on the Copernicus GLO-30 DEM (30 m, free on AWS Open Data).

A tell or tumulus on a flat plain is a compact local high (2.5-25 m) inside a ring of ground that
barely varies. Mountains and slopes fail either the slope mask or the ring flatness test.
"""
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
import rasterio
import requests
from rasterio.merge import merge

from pipeline.osm import USER_AGENT

DEM_URL = (
    "https://copernicus-dem-30m.s3.eu-central-1.amazonaws.com/"
    "Copernicus_DSM_COG_10_{tile}_DEM/Copernicus_DSM_COG_10_{tile}_DEM.tif"
)
DEM_CACHE = Path("data/dem_cache")
M_PER_DEG = 111320.0
CORE_M = 120.0
RING_M = (240.0, 480.0)
PATCH_HALF_M = 750.0
PATCH_PX = 64
# Wider than the ring plus the patch half-width, so every candidate inside the bbox has full context.
BBOX_PAD_M = 800.0
DOME_M = 300.0

Bbox = Tuple[float, float, float, float]


class DemError(RuntimeError):
    pass


def tile_name(lat_i: int, lon_i: int) -> str:
    ns = "N" if lat_i >= 0 else "S"
    ew = "E" if lon_i >= 0 else "W"
    return f"{ns}{abs(lat_i):02d}_00_{ew}{abs(lon_i):03d}_00"


def tile_url(lat_i: int, lon_i: int) -> str:
    return DEM_URL.format(tile=tile_name(lat_i, lon_i))


def cached_download(url: str, path: Path) -> Optional[Path]:
    """Download url to path once; None (remembered) where the public bucket has no such key."""
    path = Path(path)
    missing = path.with_suffix(".missing")
    if path.exists():
        return path
    if missing.exists():
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, stream=True, timeout=120)
    except requests.RequestException as err:
        raise DemError(f"tile download failed ({err.__class__.__name__})") from None
    # Public S3 buckets answer 403 (not 404) for keys that do not exist, e.g. open sea.
    if resp.status_code in (403, 404):
        missing.touch()
        return None
    if not resp.ok:
        raise DemError(f"tile download failed (HTTP {resp.status_code})")
    part = path.with_suffix(".part")
    with open(part, "wb") as fh:
        for chunk in resp.iter_content(1 << 20):
            fh.write(chunk)
    part.replace(path)
    return path


def fetch_tile(lat_i: int, lon_i: int, cache_dir: Path = DEM_CACHE) -> Optional[Path]:
    """Cached path of one 1x1 degree GLO-30 tile, or None where there is none (open sea)."""
    return cached_download(tile_url(lat_i, lon_i), Path(cache_dir) / f"{tile_name(lat_i, lon_i)}.tif")


def pad_bbox(bbox: Bbox, pad_m: float) -> Bbox:
    min_lon, min_lat, max_lon, max_lat = bbox
    dlat = pad_m / M_PER_DEG
    dlon = pad_m / (M_PER_DEG * math.cos(math.radians((min_lat + max_lat) / 2.0)))
    return (min_lon - dlon, min_lat - dlat, max_lon + dlon, max_lat + dlat)


def load_dem(bbox: Bbox, cache_dir: Path = DEM_CACHE) -> Tuple[np.ndarray, rasterio.Affine]:
    """Mosaic every GLO-30 tile the bbox touches and crop to it: (H, W) float32 metres + transform."""
    min_lon, min_lat, max_lon, max_lat = bbox
    paths = [
        p
        for lat_i in range(math.floor(min_lat), math.floor(max_lat) + 1)
        for lon_i in range(math.floor(min_lon), math.floor(max_lon) + 1)
        if (p := fetch_tile(lat_i, lon_i, cache_dir)) is not None
    ]
    if not paths:
        raise DemError("no GLO-30 coverage for this bbox")
    srcs = [rasterio.open(p) for p in paths]
    try:
        arr, transform = merge(srcs, bounds=bbox, nodata=np.nan, dtype="float32")
    finally:
        for s in srcs:
            s.close()
    return arr[0], transform


def _disc_mask(r_in: float, r_out: float, dx: float, dy: float) -> np.ndarray:
    rx, ry = math.ceil(r_out / dx), math.ceil(r_out / dy)
    yy, xx = np.mgrid[-ry : ry + 1, -rx : rx + 1]
    d = np.hypot(xx * dx, yy * dy)
    return (d >= r_in) & (d <= r_out)


def _window(arr: np.ndarray, r: int, c: int, hy: int, hx: int) -> np.ndarray:
    """arr[r-hy:r+hy+1, c-hx:c+hx+1], NaN-padded where it runs off the array."""
    out = np.full((2 * hy + 1, 2 * hx + 1), np.nan, dtype=np.float64)
    r0, r1 = max(r - hy, 0), min(r + hy + 1, arr.shape[0])
    c0, c1 = max(c - hx, 0), min(c + hx + 1, arr.shape[1])
    out[r0 - (r - hy) : r1 - (r - hy), c0 - (c - hx) : c1 - (c - hx)] = arr[r0:r1, c0:c1]
    return out


def dome_geometry(relief: np.ndarray, height: float, dx: float, dy: float) -> Tuple[int, float, float]:
    """
    Shape of the dome around the window centre (relief = DEM - plain, centred on the peak, r <= 300 m):
    (dome_px, elongation, fill_ratio). The dome is the connected component of relief >= max(1.5 m,
    0.35 x height) holding the peak. Pylons and single trees are 1-4 px, canal banks and road
    embankments are long and thin, sharp spikes leave most of the core near the plain.
    """
    cy, cx = relief.shape[0] // 2, relief.shape[1] // 2
    yy, xx = np.mgrid[0 : relief.shape[0], 0 : relief.shape[1]]
    d = np.hypot((xx - cx) * dx, (yy - cy) * dy)
    above = (np.nan_to_num(relief, nan=-np.inf) >= max(1.5, 0.35 * height)) & (d <= DOME_M)
    _, labels = cv2.connectedComponents(above.astype(np.uint8), connectivity=8)
    dome = (labels == labels[cy, cx]) & above
    n = int(dome.sum())
    if n >= 3:
        # Metric coordinates: GLO-30 pixels are ~24 x 31 m at 38 N, so pixel space would stretch every dome.
        pts = np.stack([xx[dome] * dx, yy[dome] * dy])
        lam = np.sort(np.linalg.eigvalsh(np.cov(pts)))
        elongation = float(math.sqrt(lam[1] / max(lam[0], 1e-9)))
    else:
        elongation = float("nan")  # undefined for 1-2 px; dome_px rejects those
    core_relief = relief[(d <= CORE_M) & np.isfinite(relief)]
    fill = float(np.median(core_relief) / height) if core_relief.size and height > 0 else 0.0
    return n, elongation, fill


def _ring_plane(win: np.ndarray, ring: np.ndarray, dx: float, dy: float) -> Tuple[float, float, float, float]:
    """Least-squares plane z = c + a*x + b*y over the ring (x, y in metres from the centre) ->
    (value at centre, a, b, SD of the residuals)."""
    h, w = win.shape
    yy, xx = np.mgrid[0:h, 0:w]
    x, y = (xx - w // 2) * dx, (yy - h // 2) * dy
    m = ring & np.isfinite(win)
    A = np.stack([np.ones(m.sum()), x[m], y[m]], axis=1)
    coef, *_ = np.linalg.lstsq(A, win[m], rcond=None)
    resid = win[m] - A @ coef
    return float(coef[0]), float(coef[1]), float(coef[2]), float(np.std(resid))


def _plane_surface(plane, shape, dx: float, dy: float, plain: float):
    """Plane over a window centred like _window, or the flat plain level when not detrending."""
    if plane is None:
        return plain
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w]
    return plane[0] + plane[1] * (xx - w // 2) * dx + plane[2] * (yy - h // 2) * dy


def find_mounds_in_array(
    dem: np.ndarray,
    transform: rasterio.Affine,
    bbox: Optional[Bbox] = None,
    min_height_m: float = 2.5,
    max_height_m: float = 25.0,
    max_plain_sd_m: float = 2.0,
    max_slope_deg: float = 17.0,
    min_sep_m: float = 450.0,
    top_n: Optional[int] = 60,
    min_dome_px: int = 6,
    max_elongation: float = 2.5,
    min_fill_ratio: float = 0.08,
    detrend: bool = False,
    exclude: Optional[np.ndarray] = None,
) -> List[Dict]:
    """
    Isolated plain mounds in a geographic (EPSG:4326) DEM array, strongest prominence first.
    exclude (same shape as dem) marks pixels that may not hold a peak, e.g. built-up or water land cover.
    """
    dem = dem.astype(np.float64)
    h, w = dem.shape
    lat0 = transform.f + transform.e * h / 2.0
    dx = abs(transform.a) * M_PER_DEG * math.cos(math.radians(lat0))
    dy = abs(transform.e) * M_PER_DEG

    filled = np.where(np.isfinite(dem), dem, np.nanmedian(dem))
    gy, gx = np.gradient(filled, dy, dx)
    slope = np.degrees(np.arctan(np.hypot(gx, gy)))

    core = _disc_mask(0.0, CORE_M, dx, dy)
    ring = _disc_mask(*RING_M, dx, dy)
    # Local maxima of the core disc; the ring mean/SD by convolution is only a cheap prefilter.
    peaks = (filled >= cv2.dilate(filled, core.astype(np.uint8))) & np.isfinite(dem)
    k = ring / ring.sum()
    centred = filled - np.median(filled)  # keeps E[z^2] - E[z]^2 well conditioned
    ring_mean = cv2.filter2D(centred, cv2.CV_64F, k, borderType=cv2.BORDER_REFLECT)
    ring_sq = cv2.filter2D(centred * centred, cv2.CV_64F, k, borderType=cv2.BORDER_REFLECT)
    ring_sd_approx = np.sqrt(np.maximum(ring_sq - ring_mean**2, 0.0))
    relief_approx = centred - ring_mean
    shortlist = peaks & (relief_approx >= 0.5 * min_height_m) & (relief_approx <= 1.5 * max_height_m)
    if not detrend:  # on a tilted fan the raw ring SD is the slope, not roughness
        shortlist &= ring_sd_approx <= 1.5 * max_plain_sd_m
    if exclude is not None:
        shortlist &= ~exclude

    ry, rx = (s // 2 for s in ring.shape)
    cy, cx = (s // 2 for s in core.shape)
    py, px = math.ceil(PATCH_HALF_M / dy), math.ceil(PATCH_HALF_M / dx)
    gy_, gx_ = math.ceil(DOME_M / dy), math.ceil(DOME_M / dx)
    found = []
    for r, c in zip(*np.nonzero(shortlist)):
        ring_win = _window(dem, r, c, ry, rx)
        ring_vals = ring_win[ring]
        if np.isnan(ring_vals).mean() > 0.1:
            continue
        plane = None
        if detrend:
            plane = _ring_plane(ring_win, ring, dx, dy)
            plain, plain_sd = plane[0], plane[3]
        else:
            ring_vals = ring_vals[np.isfinite(ring_vals)]
            plain = float(np.median(ring_vals))
            plain_sd = float(np.std(ring_vals))
        height = float(dem[r, c] - plain)
        core_slope = float(np.nanmax(_window(slope, r, c, cy, cx)[core]))
        if not (min_height_m <= height <= max_height_m and plain_sd <= max_plain_sd_m and core_slope <= max_slope_deg):
            continue
        lon, lat = transform @ (c + 0.5, r + 0.5)
        if bbox is not None and not (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]):
            continue
        dome_win = _window(dem, r, c, gy_, gx_)
        dome_px, elongation, fill = dome_geometry(dome_win - _plane_surface(plane, dome_win.shape, dx, dy, plain), height, dx, dy)
        if dome_px < min_dome_px or elongation > max_elongation or fill < min_fill_ratio:
            continue
        patch = cv2.resize((_window(dem, r, c, py, px) - plain).astype(np.float32), (PATCH_PX, PATCH_PX),
                           interpolation=cv2.INTER_LINEAR)
        found.append(dict(lat=float(lat), lon=float(lon), height_m=round(height, 2), plain_sd_m=round(plain_sd, 2),
                          prominence_z=round(height / max(plain_sd, 0.3), 2), max_slope_deg=round(core_slope, 1),
                          dome_px=dome_px, elongation=round(elongation, 2), fill_ratio=round(fill, 3),
                          dem_patch=patch, _rc=(r, c)))

    found.sort(key=lambda m: -m["prominence_z"])
    kept: List[Dict] = []
    for m in found:
        r, c = m["_rc"]
        if all(math.hypot((r - k_["_rc"][0]) * dy, (c - k_["_rc"][1]) * dx) >= min_sep_m for k_ in kept):
            kept.append(m)
    for m in kept:
        del m["_rc"]
    return kept if top_n is None else kept[:top_n]


def find_plain_mounds(
    bbox: Bbox,
    min_height_m: float = 2.5,
    max_height_m: float = 25.0,
    max_plain_sd_m: float = 2.0,
    max_slope_deg: float = 17.0,
    min_sep_m: float = 450.0,
    top_n: Optional[int] = 60,
    cache_dir: Path = DEM_CACHE,
    min_dome_px: int = 6,
    max_elongation: float = 2.5,
    min_fill_ratio: float = 0.08,
    detrend: bool = False,
    mask_landcover: bool = False,
) -> List[Dict]:
    """
    Download (once) the GLO-30 tiles under bbox and return isolated plain mounds inside it.
    mask_landcover drops peaks on WorldCover built-up or water before the search (GLO-30 is a surface model).
    """
    dem, transform = load_dem(pad_bbox(bbox, BBOX_PAD_M), cache_dir)
    exclude = None
    if mask_landcover:
        from pipeline.worldcover import nonrural_mask  # worldcover imports this module

        exclude = nonrural_mask(transform, dem.shape)
    return find_mounds_in_array(
        dem, transform, bbox, min_height_m=min_height_m, max_height_m=max_height_m, max_plain_sd_m=max_plain_sd_m,
        max_slope_deg=max_slope_deg, min_sep_m=min_sep_m, top_n=top_n, min_dome_px=min_dome_px,
        max_elongation=max_elongation, min_fill_ratio=min_fill_ratio, detrend=detrend, exclude=exclude)
