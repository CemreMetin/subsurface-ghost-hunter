from dataclasses import dataclass
import math
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np

from pipeline.vetos import run_archaeo_vetos


@dataclass
class GhostCandidate:
    tile_index: int
    lat: float
    lon: float
    ghost_index: float
    temporal_persistence: float
    rgb_visibility: float
    mean_ndbi: float
    line_count: int
    ortho_pairs: int
    parallel_pairs: int
    crop_rgb: np.ndarray          # (96, 96, 3) uint8 RGB
    crop_cropmark: np.ndarray     # (96, 96) float32 5-year stacked NDVI+NDRE anomaly
    crop_ndmi: np.ndarray         # (96, 96) float32 5-year stacked SWIR moisture anomaly
    crop_persistence: np.ndarray  # (96, 96) float32 [0..1] temporal persistence map
    crop_edges: np.ndarray        # (96, 96) uint8 detected geometric lines overlay
    yearly_profile: np.ndarray    # (5,) float32 year-by-year signal strength (nan if missing)
    years: np.ndarray             # (5,) int32


@dataclass
class ByproductDetection:
    kind: str  # "paleochannel" | "subsurface_spring"
    tile_index: int
    lat: float
    lon: float
    area_px: int
    persistence: float
    ndmi_z: float
    elongation: float


def _highpass_zscore(band: np.ndarray, valid: np.ndarray, sigma: float = 9.0) -> np.ndarray:
    """
    Spatial high-pass filter (subtract Gaussian background) + robust Z-score.
    Removes whole-field crop differences so sub-field buried walls/ditches pop out.
    """
    if not np.any(valid):
        return np.zeros_like(band, dtype=np.float32)

    med = float(np.median(band[valid]))
    filled = np.where(valid, band, med).astype(np.float32)
    smooth = cv2.GaussianBlur(filled, (0, 0), sigmaX=sigma, sigmaY=sigma)
    hp = filled - smooth

    vals = hp[valid]
    mad = float(np.median(np.abs(vals - np.median(vals))))
    scale = max(1.4826 * mad, float(np.std(vals)) * 0.5, 1e-4)
    z = np.clip(hp / scale, -5.0, 5.0)
    z[~valid] = 0.0
    return z.astype(np.float32)


def _stretch_rgb_u8(rgb_median: np.ndarray, valid: np.ndarray) -> np.ndarray:
    scaled = np.clip(rgb_median * 3.2, 0.0, 1.0)
    gamma = np.power(scaled, 1.0 / 1.25)
    u8 = np.clip(gamma * 255.0, 0, 255).astype(np.uint8)
    u8[~valid] = (24, 26, 30)
    return u8


def _count_roman_geometry(lines: Optional[np.ndarray]) -> Tuple[int, int, int]:
    """
    Count human-made geometric signatures among detected line segments:
    - ortho_pairs: 80°-100° right-angle pairs (villas, forts, walls)
    - parallel_pairs: <=8° parallel pairs (ancient roads, aqueducts, double walls)
    """
    if lines is None or len(lines) == 0:
        return 0, 0, 0

    segs = []
    for row in np.asarray(lines).reshape(-1, 4):
        x1, y1, x2, y2 = [float(v) for v in row]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 7.0:
            continue
        angle = math.degrees(math.atan2(dy, dx)) % 180.0
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        segs.append((angle, mx, my, length))

    ortho_pairs = 0
    parallel_pairs = 0
    n = len(segs)
    for i in range(n):
        a1, mx1, my1, _ = segs[i]
        for j in range(i + 1, n):
            a2, mx2, my2, _ = segs[j]
            dist = math.hypot(mx1 - mx2, my1 - my2)
            if dist > 60.0:
                continue
            diff = abs(a1 - a2)
            diff = min(diff, 180.0 - diff)
            if 80.0 <= diff <= 100.0:
                ortho_pairs += 1
            elif diff <= 8.0 and dist >= 6.0:
                parallel_pairs += 1

    return n, ortho_pairs, parallel_pairs


def _extract_byproducts(
    tile_index: int,
    ndmi_stack: np.ndarray,
    persist_pos_ndmi: np.ndarray,
    valid_stack: np.ndarray,
    transform,
) -> List[ByproductDetection]:
    """
    Save interesting hydrological byproducts instead of throwing them away:
    1. Paleochannels: sinuous, multi-year high-moisture corridors (buried ancient riverbeds).
    2. Subsurface springs / cisterns: tiny localized wet spots that stay moist during peak drought.
    """
    byproducts: List[ByproductDetection] = []
    wet_mask = ((persist_pos_ndmi >= 0.60) & (ndmi_stack > 1.35) & valid_stack).astype(np.uint8)
    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(wet_mask, connectivity=8)

    for lbl in range(1, num_labels):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        w_box = int(stats[lbl, cv2.CC_STAT_WIDTH])
        h_box = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        if area < 4:
            continue

        cx, cy = float(centroids[lbl, 0]), float(centroids[lbl, 1])
        lon, lat = transform @ (cx, cy)
        comp_mask = labels == lbl
        mean_pers = float(np.mean(persist_pos_ndmi[comp_mask]))
        mean_z = float(np.mean(ndmi_stack[comp_mask]))
        elong = max(w_box, h_box) / max(min(w_box, h_box), 1)
        fill_ratio = area / max(float(w_box * h_box), 1.0)

        if area >= 45 and elong >= 2.2 and fill_ratio < 0.55:
            byproducts.append(
                ByproductDetection(
                    kind="paleochannel",
                    tile_index=tile_index,
                    lat=float(lat),
                    lon=float(lon),
                    area_px=area,
                    persistence=round(mean_pers, 3),
                    ndmi_z=round(mean_z, 3),
                    elongation=round(elong, 2),
                )
            )
        elif 4 <= area <= 20 and elong <= 1.8 and mean_z >= 2.1:
            byproducts.append(
                ByproductDetection(
                    kind="subsurface_spring",
                    tile_index=tile_index,
                    lat=float(lat),
                    lon=float(lon),
                    area_px=area,
                    persistence=round(mean_pers, 3),
                    ndmi_z=round(mean_z, 3),
                    elongation=round(elong, 2),
                )
            )

    return byproducts


def analyze_multiyear_tile(
    tile_index: int,
    years: List[int],
    stack: np.ndarray,
    transform,
    window_size: int = 96,
    stride: int = 64,
    max_candidates_per_tile: int = 2,
) -> Tuple[List[GhostCandidate], List[ByproductDetection], Dict[str, int]]:
    """
    Stack a 5-year (T, 7, H, W) Sentinel-2 cube like a long-exposure photograph:
    - High-pass detrend NDVI, Red-Edge NDRE, and SWIR NDMI per year.
    - Compute 5-year temporal persistence so transient farming noise cancels out.
    - Score surviving geometric structures with the Ghost Index (subsurface vs. visible RGB).
    - Apply analytical vetos and extract hydrological byproducts.
    """
    veto_stats: Dict[str, int] = {}
    if stack.ndim != 4 or stack.shape[0] < 3:
        return [], [], {"INSUFFICIENT_YEARS": 1}

    t_count, _, h, w = stack.shape

    rgb_list = []
    ndbi_list = []
    cropmark_z_list = []
    ndmi_z_list = []
    valid_list = []

    for i in range(t_count):
        red, green, blue = stack[i, 0], stack[i, 1], stack[i, 2]
        ndvi, ndre, ndmi, ndbi = stack[i, 3], stack[i, 4], stack[i, 5], stack[i, 6]
        valid = (ndvi > -1.0) & np.isfinite(ndvi) & np.isfinite(ndre) & np.isfinite(ndmi)

        z_ndvi = _highpass_zscore(ndvi, valid)
        z_ndre = _highpass_zscore(ndre, valid)
        z_ndmi = _highpass_zscore(ndmi, valid)

        z_crop = 0.55 * z_ndvi + 0.45 * z_ndre

        rgb_list.append(np.stack([red, green, blue], axis=-1))
        ndbi_list.append(np.where(valid, ndbi, np.nan))
        cropmark_z_list.append(np.where(valid, z_crop, np.nan))
        ndmi_z_list.append(np.where(valid, z_ndmi, np.nan))
        valid_list.append(valid)

    valid_stack = np.stack(valid_list, axis=0)
    valid_count = np.sum(valid_stack, axis=0)
    good_pixel = valid_count >= max(3, int(math.ceil(t_count * 0.6)))

    crop_arr = np.stack(cropmark_z_list, axis=0)
    ndmi_arr = np.stack(ndmi_z_list, axis=0)
    ndbi_arr = np.stack(ndbi_list, axis=0)
    rgb_arr = np.stack(rgb_list, axis=0)

    combined_arr = 0.72 * crop_arr + 0.28 * ndmi_arr

    with np.errstate(all="ignore"):
        stacked_cropmark = np.nan_to_num(np.nanmedian(crop_arr, axis=0), nan=0.0).astype(np.float32)
        stacked_ndmi = np.nan_to_num(np.nanmedian(ndmi_arr, axis=0), nan=0.0).astype(np.float32)
        stacked_combined = np.nan_to_num(np.nanmedian(combined_arr, axis=0), nan=0.0).astype(np.float32)
        median_ndbi = np.nan_to_num(np.nanmedian(ndbi_arr, axis=0), nan=0.0).astype(np.float32)
        median_rgb = np.nan_to_num(np.nanmedian(rgb_arr, axis=0), nan=0.0).astype(np.float32)

    denom = np.maximum(valid_count, 1).astype(np.float32)
    persist_neg = np.sum((combined_arr < -1.05) & valid_stack, axis=0) / denom
    persist_pos = np.sum((combined_arr > 1.05) & valid_stack, axis=0) / denom
    temporal_persistence = np.where(good_pixel, np.maximum(persist_neg, persist_pos), 0.0).astype(np.float32)

    persist_pos_ndmi = np.where(
        good_pixel,
        np.sum((ndmi_arr > 1.15) & valid_stack, axis=0) / denom,
        0.0,
    ).astype(np.float32)

    byproducts = _extract_byproducts(tile_index, stacked_ndmi, persist_pos_ndmi, good_pixel, transform)

    # Surface RGB edge map: mild blur suppresses soil texture while keeping strong real roads/walls
    rgb_u8 = _stretch_rgb_u8(median_rgb, good_pixel)
    rgb_gray = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2GRAY)
    rgb_smooth = cv2.GaussianBlur(rgb_gray, (0, 0), sigmaX=0.8, sigmaY=0.8)
    rgb_edges = cv2.Canny(rgb_smooth, 70, 160)
    rgb_edges_dilated = cv2.dilate(rgb_edges, np.ones((5, 5), np.uint8), iterations=1) > 0

    # Soft persistence weighting + mild smoothing to tolerate 0.5-1.0 px inter-year jitter
    soft_weight = np.power(np.clip(temporal_persistence, 0.0, 1.0), 1.5)
    persistent_signal = np.where(temporal_persistence >= 0.40, np.abs(stacked_combined) * soft_weight, 0.0)
    persistent_smooth = cv2.GaussianBlur(persistent_signal.astype(np.float32), (0, 0), sigmaX=0.8, sigmaY=0.8)
    sig_u8 = np.clip(persistent_smooth * 95.0, 0, 255).astype(np.uint8)
    invalid_border = cv2.dilate((~good_pixel).astype(np.uint8), np.ones((7, 7), np.uint8), iterations=1) > 0

    candidates: List[GhostCandidate] = []

    for y in range(0, h - window_size + 1, stride):
        for x in range(0, w - window_size + 1, stride):
            win_valid = good_pixel[y : y + window_size, x : x + window_size]
            if float(np.mean(win_valid)) < 0.75:
                continue

            win_sig = sig_u8[y : y + window_size, x : x + window_size]
            edges = cv2.Canny(win_sig, 25, 85)
            edges[invalid_border[y : y + window_size, x : x + window_size]] = 0

            lines = cv2.HoughLinesP(
                edges,
                rho=1,
                theta=np.pi / 180,
                threshold=8,
                minLineLength=8,
                maxLineGap=3,
            )
            line_count, ortho_pairs, parallel_pairs = _count_roman_geometry(lines)

            overlay = np.zeros((window_size, window_size), dtype=np.uint8)
            if lines is not None:
                for row in np.asarray(lines).reshape(-1, 4):
                    lx1, ly1, lx2, ly2 = [int(v) for v in row]
                    cv2.line(overlay, (lx1, ly1), (lx2, ly2), 255, 1, cv2.LINE_AA)

            line_mask = overlay > 0
            line_px = int(np.sum(line_mask))
            if line_px < 20:
                continue

            # Measure how much of the detected geometry is already visible in RGB
            win_rgb_edges = rgb_edges_dilated[y : y + window_size, x : x + window_size]
            rgb_visibility = float(np.sum(line_mask & win_rgb_edges)) / float(line_px)

            win_pers = temporal_persistence[y : y + window_size, x : x + window_size]
            pers_band = cv2.dilate(overlay, np.ones((3, 3), np.uint8), iterations=1) > 0
            mean_pers = float(np.percentile(win_pers[pers_band], 75))
            mean_ndbi = float(np.mean(median_ndbi[y : y + window_size, x : x + window_size][win_valid]))

            # Ghost Index: reward persistent geometry, divide by visible RGB clutter
            geom_bonus = 1.0 + 0.35 * min(ortho_pairs, 8) + 0.20 * min(parallel_pairs, 8)
            subsurface_strength = mean_pers * geom_bonus * (1.0 + min(line_count, 20) / 15.0)
            ghost_index = float(subsurface_strength / (rgb_visibility + 0.25))

            metrics = {
                "mean_ndbi": mean_ndbi,
                "rgb_visibility": rgb_visibility,
                "temporal_persistence": mean_pers,
                "line_count": line_count,
                "ortho_pairs": ortho_pairs,
                "parallel_pairs": parallel_pairs,
                "ghost_index": ghost_index,
            }
            passed, reason = run_archaeo_vetos(metrics)
            if not passed:
                key = reason.split(" ")[0]
                veto_stats[key] = veto_stats.get(key, 0) + 1
                continue

            yearly_prof = np.full(5, np.nan, dtype=np.float32)
            years_pad = np.zeros(5, dtype=np.int32)
            for idx_y in range(min(t_count, 5)):
                years_pad[idx_y] = int(years[idx_y])
                yr_win = np.abs(combined_arr[idx_y, y : y + window_size, x : x + window_size])
                vals = yr_win[pers_band]
                if np.any(np.isfinite(vals)):
                    yearly_prof[idx_y] = float(np.nanmean(vals))

            lon, lat = transform @ (x + window_size / 2.0, y + window_size / 2.0)
            candidates.append(
                GhostCandidate(
                    tile_index=tile_index,
                    lat=float(lat),
                    lon=float(lon),
                    ghost_index=round(ghost_index, 3),
                    temporal_persistence=round(mean_pers, 3),
                    rgb_visibility=round(rgb_visibility, 3),
                    mean_ndbi=round(mean_ndbi, 3),
                    line_count=line_count,
                    ortho_pairs=ortho_pairs,
                    parallel_pairs=parallel_pairs,
                    crop_rgb=rgb_u8[y : y + window_size, x : x + window_size].copy(),
                    crop_cropmark=stacked_cropmark[y : y + window_size, x : x + window_size].copy(),
                    crop_ndmi=stacked_ndmi[y : y + window_size, x : x + window_size].copy(),
                    crop_persistence=win_pers.copy(),
                    crop_edges=overlay,
                    yearly_profile=yearly_prof,
                    years=years_pad,
                )
            )

    candidates.sort(key=lambda c: -c.ghost_index)
    return candidates[:max_candidates_per_tile], byproducts, veto_stats
