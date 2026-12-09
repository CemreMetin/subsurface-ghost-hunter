"""
Local 2.5 m Multi-Temporal Discovery Engine (GÖKTÜRK-2 L3B + 1968 CORONA + Itiner-e 2025).

Unifies the 4 local high-resolution methods beyond the 10 m / 30 m global cloud ceiling:
  1. 1968->2022 Erased Mound score: strong circular/compact contrast in 1968 CORONA (~2.2 m)
     even where modern deep ploughing has flattened the relief.
  2. Sign-pure unsigned multi-date persistence (Kızıl Höyük lesson): detects compact anomalies
     staying strongly anomalous in the SAME sign (+ OR -) across >= 2 GÖKTÜRK-2 dates.
  3. Intra-parcel island geometry: filters out straight rectangular farm parcels via circularity
     and elongation bounds (40–300 m diameter).
  4. Settlement-gap x Itiner-e 2025 Roman road priority ranking (NEVER vetos): surfaces
     unlisted candidates near Roman roads (<= 3 km) / lost station windows (Scolla, Tracias,
     Caena, Salaberina) and inside unexpected gaps between known mounds.

All coordinates are HMAC-SHA256 encrypted in saved outputs; zero raw coordinates are printed
unless --show-local is explicitly passed.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from datetime import date as _date
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import rasterio
from rasterio.transform import Affine
from rasterio.warp import Resampling, reproject, transform, transform_bounds

from benchmarks.a3_real_sites import ring_z
from benchmarks.injection_recovery import _load_dotenv
from core.crypto import coord_hash, encrypt_coords, require_secret
from pipeline.gokturk import (
    BAND_B,
    BAND_G,
    BAND_NIR,
    BAND_R,
    GokturkScene,
    compute_gokturk_indices,
    DEFAULT_CACHE_DIR,
    ensure_extracted,
    index_bundle,
    read_corona_chip,
    read_gokturk_chip,
    scenes_covering,
)
from pipeline.dem import DemError
from pipeline.inventory import distance_m, fetch_inventory, match_inventory, unlisted_status
from pipeline.roads import DEFAULT_CACHE as ROADS_CACHE
from pipeline.roads import annotate_point, load_roads
from pipeline.worldcover import landcover_fractions

OUT_DIR = Path("data/local_25m_hunt")
# Grid offsets plus the CLI bbox give the location back, so they never reach the saved file.
PRIVATE_KEYS = ("lat", "lon", "cx", "cy")
SCAN_PX_M = 5.0  # 5 m working grid for fast multi-scene stacking (40-300 m features = 8-60 px)
MIN_DIAM_M = 40.0
MAX_DIAM_M = 320.0
MIN_CIRCULARITY = 0.35
MAX_ELONGATION = 2.4
Z_THRESHOLD = 2.2
MAX_CLOUD_PCT = 10.0  # GÖKTÜRK-2 KML 'cloud' is a percentage
# Scenes closer than this belong to the same crop/stubble season and are not independent evidence.
MIN_GAP_DAYS = 180
REFOUND_RADIUS_M = 350.0  # positive control: a known site counts as re-found if a blob centre is this close


class HuntError(RuntimeError):
    """A stop the user must see (too few independent dates, inventory down, no COORD_SECRET)."""


def robust_local_z(arr: np.ndarray, blur_sigma_px: float = 30.0, min_support: float = 0.9) -> np.ndarray:
    """
    Subtract the local background and normalize by robust MAD.

    The background is a normalized convolution, blur(arr * valid) / blur(valid), so nodata never
    pulls it toward a global value. Pixels whose blur window is less than min_support valid
    (rotated swath edges) are NaN: their background is too one-sided to trust.
    """
    valid = np.isfinite(arr)
    if not np.any(valid):
        return np.full_like(arr, np.nan, dtype=np.float32)
    filled = np.where(valid, arr, 0.0).astype(np.float32)
    support = cv2.GaussianBlur(valid.astype(np.float32), (0, 0), blur_sigma_px)
    bg = cv2.GaussianBlur(filled, (0, 0), blur_sigma_px) / np.maximum(support, 1e-6)
    keep = valid & (support >= min_support)
    hp = np.where(keep, arr - bg, np.nan).astype(np.float32)
    vals = hp[keep]
    if vals.size == 0:
        return np.full_like(arr, np.nan, dtype=np.float32)
    med = float(np.median(vals))
    mad = float(np.median(np.abs(vals - med)))
    scale = max(1.4826 * mad, 1e-5)
    return ((hp - med) / scale).astype(np.float32)


def unsigned_sign_pure_persistence(
    z_stack: Sequence[np.ndarray],
    z_thresh: float = Z_THRESHOLD,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Compute sign-pure unsigned persistence across multi-date z-maps.

    A pixel scores high if it exceeds |z| >= z_thresh in the SAME direction (+ OR -)
    across multiple dates, suppressing crop-rotation sign flips while keeping both dry
    tells (+) and moist/green steppe rings (-, like Kızıl Höyük).

    Returns:
      - net_count: integer array of |count(z >= thr) - count(z <= -thr)|
      - mean_abs_z: mean |z| over the dates anomalous in the dominant sign only, so quiet dates
        do not dilute it and adding scenes never makes the gate stricter (0 where no such date)
      - dom_sign: +1 if predominantly positive, -1 if predominantly negative, 0 if tied
    """
    if not z_stack:
        empty = np.zeros((1, 1), dtype=np.float32)
        return empty.astype(np.int16), empty, empty.astype(np.int8)
    st = np.stack([np.asarray(z, dtype=np.float32) for z in z_stack], axis=0)
    pos = np.sum(st >= z_thresh, axis=0)
    neg = np.sum(st <= -z_thresh, axis=0)
    net = np.abs(pos - neg).astype(np.int16)
    dom_sign = np.where(pos > neg, 1, np.where(neg > pos, -1, 0)).astype(np.int8)
    agree = (st * dom_sign) >= z_thresh  # NaN compares False; dom_sign 0 never agrees
    n_agree = agree.sum(axis=0)
    sum_abs = np.where(agree, np.abs(st), 0.0).sum(axis=0)
    mean_abs = np.where(n_agree > 0, sum_abs / np.maximum(n_agree, 1), 0.0).astype(np.float32)
    return net, mean_abs, dom_sign


def extract_compact_blobs(
    net_count: np.ndarray,
    mean_abs_z: np.ndarray,
    dom_sign: np.ndarray,
    px_m: float = SCAN_PX_M,
    min_dates: int = 2,
    min_diam_m: float = MIN_DIAM_M,
    max_diam_m: float = MAX_DIAM_M,
    min_circ: float = MIN_CIRCULARITY,
    max_elong: float = MAX_ELONGATION,
    allowed_sign: Optional[int] = None,
) -> List[Dict[str, float]]:
    """Extract compact circular/oval multi-date persistent blobs (rejecting linear/rectangular fields)."""
    cond = (net_count >= min_dates) & (mean_abs_z >= Z_THRESHOLD)
    if allowed_sign in (-1, 1):
        cond &= dom_sign == allowed_sign
    mask = cond.astype(np.uint8)
    # Clean 1-px noise without merging distinct mounds
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    min_area_px = math.pi * (min_diam_m / (2.0 * px_m)) ** 2
    max_area_px = math.pi * (max_diam_m / (2.0 * px_m)) ** 2

    blobs: List[Dict[str, float]] = []
    for lbl in range(1, num_labels):
        area = float(stats[lbl, cv2.CC_STAT_AREA])
        if area < min_area_px or area > max_area_px:
            continue
        x0_b = int(stats[lbl, cv2.CC_STAT_LEFT])
        y0_b = int(stats[lbl, cv2.CC_STAT_TOP])
        w_b = int(stats[lbl, cv2.CC_STAT_WIDTH])
        h_b = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        sub_lbl = labels[y0_b : y0_b + h_b, x0_b : x0_b + w_b]
        comp = (sub_lbl == lbl).astype(np.uint8)
        contours, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            continue
        cnt = max(contours, key=cv2.contourArea)
        perim = float(cv2.arcLength(cnt, True))
        if perim <= 1e-3:
            continue
        circ = 4.0 * math.pi * area / (perim * perim)
        if circ < min_circ:
            continue
        # Elongation from minAreaRect
        (_, _), (rw, rh), _ = cv2.minAreaRect(cnt)
        elong = max(rw, rh) / max(min(rw, rh), 1.0)
        if elong > max_elong:
            continue

        cx, cy = float(centroids[lbl][0]), float(centroids[lbl][1])
        ys_l, xs_l = np.where(sub_lbl == lbl)
        ys, xs = ys_l + y0_b, xs_l + x0_b
        peak_z = float(np.max(mean_abs_z[ys, xs]))
        med_z = float(np.median(mean_abs_z[ys, xs]))
        max_dates = int(np.max(net_count[ys, xs]))
        sign_val = int(np.sign(np.sum(dom_sign[ys, xs])))
        diam_m = 2.0 * math.sqrt(area / math.pi) * px_m

        blobs.append({
            "cx": cx,
            "cy": cy,
            "diam_m": round(diam_m, 1),
            "circularity": round(circ, 3),
            "elongation": round(elong, 2),
            "persist_dates": max_dates,
            "med_abs_z": round(med_z, 2),
            "peak_abs_z": round(peak_z, 2),
            "sign": sign_val,
        })

    blobs.sort(key=_blob_rank, reverse=True)
    return blobs


def _blob_rank(b: Dict) -> Tuple[float, float]:
    return b["persist_dates"], b["med_abs_z"] * b["circularity"]


def merge_channel_blobs(per_channel: Dict[str, List[Dict]], px_m: float = SCAN_PX_M) -> List[Dict]:
    """
    Merge blobs found separately per index channel. NDVI and brightness signs mean opposite things
    (a dry tell is NDVI- but BRIGHT+), so channels are never mixed pixel by pixel. Blobs whose centres
    lie within half the larger diameter are one place: the strongest blob is kept, its 'sign' belongs to
    its own channel (listed first), and 'channel' lists every channel that saw it.
    """
    tagged = sorted(
        (dict(b, channel=name) for name, blobs in per_channel.items() for b in blobs), key=_blob_rank, reverse=True
    )
    kept: List[Dict] = []
    for b in tagged:
        for k in kept:
            if math.hypot(b["cx"] - k["cx"], b["cy"] - k["cy"]) * px_m <= max(b["diam_m"], k["diam_m"]) / 2.0:
                if b["channel"] not in k["channel"].split("+"):
                    k["channel"] += "+" + b["channel"]
                break
        else:
            kept.append(b)
    return kept


def priority_rank_score(
    med_abs_z: float,
    circularity: float,
    persist_dates: int,
    corona_abs_z: Optional[float],
    road_dist_km: Optional[float],
    station_windows: Sequence[str],
    nearest_known_km: Optional[float],
) -> float:
    """
    Non-vetoing priority score combining signal strength, 1968 CORONA confirmation,
    Roman road proximity, lost-station window bonus, and settlement-gap bonus.
    """
    base = med_abs_z * (0.6 + 0.4 * circularity) * (1.0 + 0.25 * max(persist_dates - 1, 0))
    if corona_abs_z is not None and np.isfinite(corona_abs_z):
        base += 0.5 * min(abs(corona_abs_z), 4.0)
    if road_dist_km is not None and road_dist_km <= 3.0:
        base += 0.6 * (1.0 - road_dist_km / 3.0)
    if station_windows:
        base += 0.75
    if nearest_known_km is not None and nearest_known_km >= 3.0:
        base += 0.35
    return round(float(base), 3)


def corona_contrast_at(corona_paths: Sequence[Path], lon: float, lat: float) -> Tuple[Optional[np.ndarray], Optional[float]]:
    """Return (1968 CORONA chip, |ring_z| contrast) if covered by a local CORONA GeoTIFF."""
    half_m = 500.0
    chip, frac = read_corona_chip(corona_paths, lon, lat, half_m=half_m)
    if chip is None or frac < 0.6:
        return None, None
    h, w = chip.shape
    # CAST Atlas pixels are not square in metres (about 2.1 x 2.65 m at 38 N), so each axis gets its own size.
    px_x, px_y = 2.0 * half_m / max(w, 1), 2.0 * half_m / max(h, 1)
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot((xx - (w - 1) / 2.0) * px_x, (yy - (h - 1) / 2.0) * px_y)
    core = (r <= 100.0) & (chip > 0)
    ring = (r >= 220.0) & (r <= 480.0) & (chip > 0)
    if not np.any(core) or not np.any(ring):
        return chip, None
    z = ring_z(chip[core], chip[ring])
    return chip, (round(abs(float(z)), 2) if np.isfinite(z) else None)


def independent_epochs(dates: Sequence[str], min_gap_days: int = MIN_GAP_DAYS) -> List[List[int]]:
    """Group date indices into independent epochs: a date within min_gap_days of its epoch's first date joins it."""
    order = sorted(range(len(dates)), key=lambda i: dates[i])
    epochs: List[List[int]] = []
    anchor: Optional[_date] = None
    for i in order:
        d = _date.fromisoformat(dates[i])
        if anchor is None or (d - anchor).days >= min_gap_days:
            epochs.append([i])
            anchor = d
        else:
            epochs[-1].append(i)
    return epochs


def nanmean_maps(maps: Sequence[np.ndarray]) -> np.ndarray:
    """Pixel-wise mean of the finite values; NaN where no map has data."""
    st = np.stack(maps, axis=0)
    ok = np.isfinite(st)
    n = ok.sum(axis=0)
    total = np.where(ok, st, 0.0).sum(axis=0)
    return np.where(n > 0, total / np.maximum(n, 1), np.nan).astype(np.float32)


def reproject_bbox_window(
    tif_path: Path,
    dst_crs: str,
    dst_transform: Affine,
    dst_shape: Tuple[int, int],
) -> np.ndarray:
    """Reproject a 4-band GÖKTÜRK-2 GeoTIFF onto a common target grid (4, H, W)."""
    h, w = dst_shape
    dst = np.zeros((4, h, w), dtype=np.float32)
    with rasterio.open(tif_path) as src:
        for b in range(4):
            reproject(
                source=rasterio.band(src, b + 1),
                destination=dst[b],
                src_transform=src.transform,
                src_crs=src.crs,
                dst_transform=dst_transform,
                dst_crs=dst_crs,
                resampling=Resampling.average,  # 2.5 -> 5 m: average, bilinear would alias
                src_nodata=0,
                dst_nodata=0,
            )
    return dst


def mosaic_date(
    tif_paths: Sequence[Path],
    dst_crs: str,
    dst_transform: Affine,
    dst_shape: Tuple[int, int],
) -> np.ndarray:
    """Reproject every tile of one acquisition date onto the grid; later tiles fill pixels still empty."""
    out: Optional[np.ndarray] = None
    for tif in tif_paths:
        arr = reproject_bbox_window(tif, dst_crs, dst_transform, dst_shape)
        if out is None:
            out = arr
            continue
        fill = ~np.all(out > 0, axis=0) & np.all(arr > 0, axis=0)
        out[:, fill] = arr[:, fill]
    return out


def scan_bbox(
    bbox: Tuple[float, float, float, float],
    bundle_dir: Path,
    corona_dir: Optional[Path] = None,
    roads_path: Path = ROADS_CACHE,
    max_candidates: int = 30,
    min_dates: int = 2,
    max_cloud_pct: float = MAX_CLOUD_PCT,
    min_gap_days: int = MIN_GAP_DAYS,
    cache_dir: Path = DEFAULT_CACHE_DIR,
    dry_only: bool = True,
) -> List[Dict]:
    """Scan a WGS84 bbox across all overlapping non-winter GÖKTÜRK-2 scenes + CORONA + Itiner-e."""
    scenes = index_bundle(bundle_dir)
    min_lon, min_lat, max_lon, max_lat = bbox
    # Keep non-winter, low-cloud scenes intersecting bbox
    overlapping = [
        s for s in scenes
        if s.month not in (12, 1, 2)
        and not (s.bbox[2] < min_lon or s.bbox[0] > max_lon or s.bbox[3] < min_lat or s.bbox[1] > max_lat)
    ]
    relevant = [s for s in overlapping if s.cloud <= max_cloud_pct]
    print(f"Scenes: {len(overlapping)} non-winter overlap the bbox, {len(overlapping) - len(relevant)} dropped "
          f"for cloud > {max_cloud_pct:g}%.")

    dst_crs = "EPSG:32636"
    x0, y0, x1, y1 = transform_bounds("EPSG:4326", dst_crs, min_lon, min_lat, max_lon, max_lat)
    w = max(1, int(math.ceil((x1 - x0) / SCAN_PX_M)))
    h = max(1, int(math.ceil((y1 - y0) / SCAN_PX_M)))
    dst_tf = Affine(SCAN_PX_M, 0.0, x0, 0.0, -SCAN_PX_M, y1)

    by_date: Dict[str, List[GokturkScene]] = {}
    undated = 0
    for sc in relevant:
        if sc.month == 0:
            undated += 1
            continue
        by_date.setdefault(sc.date, []).append(sc)
    if undated:
        print(f"Scenes: {undated} without a readable date skipped (cannot be placed in an epoch).")

    # One mosaic per acquisition date, so adjacent tiles of the same pass all count.
    dates: List[str] = []
    z_ndvi_by_date: List[np.ndarray] = []
    z_luma_by_date: List[np.ndarray] = []
    for d in sorted(by_date):
        tifs = [ensure_extracted(sc, cache_dir) for sc in by_date[d]]
        arr = mosaic_date(tifs, dst_crs, dst_tf, (h, w))
        if float(np.mean(np.all(arr > 0, axis=0))) < 0.05:
            continue
        idx = compute_gokturk_indices(arr)
        z_ndvi_by_date.append(robust_local_z(idx["NDVI"], blur_sigma_px=30.0))
        z_luma_by_date.append(robust_local_z(idx["BRIGHT"], blur_sigma_px=30.0))
        dates.append(d)

    epochs = independent_epochs(dates, min_gap_days)
    need = max(2, min_dates)
    print(f"Dates: {len(dates)} usable, {len(epochs)} independent epochs (min gap {min_gap_days} d).")
    if len(epochs) < need:
        raise HuntError(
            f"Only {len(epochs)} independent date epoch(s) cover this bbox (need >= {need}, min gap "
            f"{min_gap_days} days). Single-season scoring was rejected in S7; add scenes from another year."
        )
    z_ndvi_stack = [nanmean_maps([z_ndvi_by_date[i] for i in ep]) for ep in epochs]
    z_luma_stack = [nanmean_maps([z_luma_by_date[i] for i in ep]) for ep in epochs]

    per_channel = {}
    channel_signs = {"NDVI": -1, "BRIGHT": 1} if dry_only else {"NDVI": None, "BRIGHT": None}
    for name, stack in (("NDVI", z_ndvi_stack), ("BRIGHT", z_luma_stack)):
        net, mean_abs, dom_sign = unsigned_sign_pure_persistence(stack)
        per_channel[name] = extract_compact_blobs(
            net, mean_abs, dom_sign, px_m=SCAN_PX_M, min_dates=need, allowed_sign=channel_signs[name]
        )
    blobs = merge_channel_blobs(per_channel, SCAN_PX_M)
    area_km2 = max((w * SCAN_PX_M * h * SCAN_PX_M) / 1e6, 1e-6)
    print(f"Blobs ({'dry-only' if dry_only else 'all-sign'}): {len(blobs)} merged "
          f"({len(blobs) / area_km2 * 100.0:.1f} / 100 km² across {area_km2:.1f} km²).")

    # Load spatial filters (Wikidata P11729 / OSM / Vici + Itiner-e 2025 + CORONA)
    inv_sites, statuses = fetch_inventory(bbox)
    if all(statuses.get(src) not in ("ok", "cached") for src in ("wikidata", "osm")):
        raise HuntError(
            f"Wikidata ({statuses.get('wikidata')}) and OSM ({statuses.get('osm')}) inventories both failed; "
            "every candidate would look UNLISTED. Retry when the network is back."
        )
    known_sites = [s for s in inv_sites if s.get("kind") == "site"]

    # Blind positive control: every merged blob, before land-cover filtering and the top-N cut, against the
    # known sites the stack covers on >= need epochs (a site off the swaths cannot be found).
    blob_x = [x0 + (b["cx"] + 0.5) * SCAN_PX_M for b in blobs]
    blob_y = [y1 - (b["cy"] + 0.5) * SCAN_PX_M for b in blobs]
    blob_lon, blob_lat = transform(dst_crs, "EPSG:4326", blob_x, blob_y) if blobs else ([], [])
    covered = []
    if known_sites:
        sx, sy = transform("EPSG:4326", dst_crs, [k["lon"] for k in known_sites], [k["lat"] for k in known_sites])
        for site, x, y in zip(known_sites, sx, sy):
            r, c = int((y1 - y) // SCAN_PX_M), int((x - x0) // SCAN_PX_M)
            if 0 <= r < h and 0 <= c < w and sum(bool(np.isfinite(z[r, c])) for z in z_luma_stack) >= need:
                covered.append(site)
    refound = sum(
        any(distance_m(k["lat"], k["lon"], la, lo) <= REFOUND_RADIUS_M for lo, la in zip(blob_lon, blob_lat))
        for k in covered
    )
    print(f"Pozitif kontrol: bilinen {len(covered)} yerden {refound} tanesi kör bulundu "
          f"(blob {REFOUND_RADIUS_M:.0f} m içinde; {len(known_sites) - len(covered)} yer yığın kapsamı dışında).")
    road_segs = load_roads(roads_path)
    corona_paths = sorted(corona_dir.glob("*.tif")) if (corona_dir and corona_dir.exists()) else []

    candidates: List[Dict] = []
    wc_skipped = 0
    for b, lon, lat in list(zip(blobs, blob_lon, blob_lat))[: max_candidates * 4]:
        lon, lat = float(lon), float(lat)

        try:
            wc = landcover_fractions(lat, lon)
        except DemError:
            wc_skipped += 1
            wc = {}
        if wc.get("built_frac", 0.0) >= 0.25 or wc.get("water_frac", 0.0) >= 0.20 or wc.get("tree_frac", 0.0) >= 0.40:
            continue

        inv_match = match_inventory(lat, lon, known_sites, radius_m=350.0)
        nearest_known_km = None
        if known_sites:
            dists = [
                math.hypot((lat - s["lat"]) * 111.32, (lon - s["lon"]) * 111.32 * math.cos(math.radians(lat)))
                for s in known_sites
            ]
            nearest_known_km = round(min(dists), 2)

        road_ann = annotate_point(lon, lat, road_segs)
        _, cor_z = corona_contrast_at(corona_paths, lon, lat)

        score = priority_rank_score(
            med_abs_z=b["med_abs_z"],
            circularity=b["circularity"],
            persist_dates=b["persist_dates"],
            corona_abs_z=cor_z,
            road_dist_km=road_ann["road_dist_km"],
            station_windows=road_ann["station_windows"],
            nearest_known_km=nearest_known_km,
        )
        candidates.append({
            "lat": lat,
            "lon": lon,
            "status": f"KNOWN:{inv_match['name']}" if inv_match else unlisted_status(statuses),
            "priority_score": score,
            "corona_abs_z": cor_z,
            "nearest_known_km": nearest_known_km,
            "n_epochs": len(epochs),
            **b,
            **road_ann,
        })

    if wc_skipped:
        print(f"WorldCover unavailable for {wc_skipped} candidates; land-cover filter skipped for them.")
    candidates.sort(key=lambda c: c["priority_score"], reverse=True)
    top_cands = candidates[:max_candidates]

    # L1 budget-capped rural positive control (rural WorldCover-clean covered sites found inside final top_cands)
    rural_covered = []
    for k in covered:
        try:
            kwc = landcover_fractions(k["lat"], k["lon"])
        except DemError:
            kwc = {}
        if kwc.get("built_frac", 0.0) < 0.25 and kwc.get("water_frac", 0.0) < 0.20 and kwc.get("tree_frac", 0.0) < 0.40:
            rural_covered.append(k)
    budget_refound = sum(
        any(distance_m(k["lat"], k["lon"], c["lat"], c["lon"]) <= REFOUND_RADIUS_M for c in top_cands)
        for k in rural_covered
    )
    cand_density = len(top_cands) / area_km2 * 100.0
    print(f"L1 bütçe içi pozitif kontrol (kırsal): {budget_refound}/{len(rural_covered)} "
          f"(aday yoğunluğu {cand_density:.1f} / 100 km², n={len(top_cands)}).")
    return top_cands


def main(argv: Optional[Sequence[str]] = None) -> None:
    ap = argparse.ArgumentParser(description="Local 2.5 m GÖKTÜRK-2 + 1968 CORONA + Itiner-e hunter")
    ap.add_argument("--bundle", type=Path, required=True, help="Directory of GÖKTÜRK-2 KML + LZMA zip scenes")
    ap.add_argument("--corona-dir", type=Path, default=None, help="Directory of 1968 CORONA GeoTIFFs")
    ap.add_argument("--bbox", type=str, required=True, help="min_lon,min_lat,max_lon,max_lat")
    ap.add_argument("--min-dates", type=int, default=2, help="independent epochs a blob must persist in (>= 2)")
    ap.add_argument("--min-gap-days", type=int, default=MIN_GAP_DAYS, help="days between independent epochs")
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--allow-green", action="store_true", help="Include NDVI(+1) / BRIGHT(-1) blobs (default: dry-only)")
    ap.add_argument("--show-local", action="store_true", help="Print decrypted local coords (never commit output)")
    args = ap.parse_args(argv)

    # Fail before hours of reprojection, not after: without the secret the results cannot be kept.
    _load_dotenv()
    try:
        secret = require_secret(os.environ.get("COORD_SECRET", "").strip(), "COORD_SECRET")
    except ValueError as err:
        raise SystemExit(f"Stopped: {err} Add it to the local .env file.")

    bbox = tuple(float(x.strip()) for x in args.bbox.split(","))
    try:
        cands = scan_bbox(bbox, args.bundle, args.corona_dir, max_candidates=args.top, min_dates=args.min_dates,
                          min_gap_days=args.min_gap_days, dry_only=not args.allow_green)
    except HuntError as err:
        raise SystemExit(f"Stopped: {err}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    safe_out = []
    for c in cands:
        rec = {k: v for k, v in c.items() if k not in PRIVATE_KEYS}
        rec["coord_hash"] = coord_hash(c["lat"], c["lon"], secret)
        rec["enc_coords"] = encrypt_coords(c["lat"], c["lon"], secret)
        safe_out.append(rec)
    out_json = OUT_DIR / "latest_candidates.json"
    out_json.write_text(json.dumps(safe_out, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"Found {len(cands)} compact 2.5 m candidates (saved encrypted summary to {out_json}).")
    for i, c in enumerate(cands, 1):
        loc = f" ({c['lat']:.5f}, {c['lon']:.5f})" if args.show_local else ""
        print(
            f"  #{i:02d} [{c['status'][:22]:22s}] score={c['priority_score']:.2f} "
            f"diam={c['diam_m']:.0f}m circ={c['circularity']:.2f} dates={c['persist_dates']} "
            f"{c['channel']} sign={c['sign']:+d} corZ={c['corona_abs_z']} road={c['road_dist_km']}km "
            f"win={c['station_windows']}{loc}"
        )


if __name__ == "__main__":
    main()
