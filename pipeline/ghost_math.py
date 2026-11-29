from dataclasses import dataclass
import math
from typing import Dict, List, Optional, Sequence, Tuple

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


HOUGH_PARAMS = dict(rho=1, theta=np.pi / 180, threshold=8, minLineLength=8, maxLineGap=3)
CADASTRE_TOL_DEG = 5.0
CADASTRE_CORRIDOR_PX = 4


def _segments(lines: Optional[np.ndarray]) -> List[Tuple[float, float, float, float]]:
    """Hough segments as (angle_deg in [0, 180), mid_x, mid_y, length), dropping stubs < 7 px."""
    if lines is None or len(lines) == 0:
        return []
    segs = []
    for row in np.asarray(lines).reshape(-1, 4):
        x1, y1, x2, y2 = [float(v) for v in row]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 7.0:
            continue
        angle = math.degrees(math.atan2(dy, dx)) % 180.0
        segs.append((angle, (x1 + x2) / 2.0, (y1 + y2) / 2.0, length))
    return segs


def _angle_diff(a: float, b: float) -> float:
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def _is_cadastral(angle: float, length: float, cadastre_angles: Sequence[float]) -> bool:
    # A +/-1 px endpoint error tilts a short segment by atan(2/L) (~14° at 8 px), so the
    # tolerance widens for short segments and falls back to CADASTRE_TOL_DEG for long ones.
    tol = max(CADASTRE_TOL_DEG, math.degrees(math.atan2(2.0, length)))
    return any(_angle_diff(angle, c) <= tol for c in cadastre_angles)


def _mean_axis(segs: Sequence[Tuple[float, float, float, float]]) -> float:
    """Length-weighted mean orientation using the doubled-angle trick (0° and 179° average to ~0°)."""
    sx = sum(s[3] * math.cos(math.radians(2 * s[0])) for s in segs)
    sy = sum(s[3] * math.sin(math.radians(2 * s[0])) for s in segs)
    return (math.degrees(math.atan2(sy, sx)) / 2.0) % 180.0


def _cadastre_angles(
    lines: Optional[np.ndarray],
    h: int,
    w: int,
    min_share: float = 0.15,
    min_blocks: int = 4,
) -> List[float]:
    """
    Find the dominant line orientation of the whole tile (modern parcel / land-consolidation grid)
    and return it with its orthogonal axis: consolidated parcels are rectangles, and the short-edge
    axis is often too weak in the histogram to be found on its own.
    A peak only counts as cadastral if its lines are spread over >= min_blocks cells of a 3x3 split:
    a field grid covers the whole tile, a single buried building does not.
    """
    segs = _segments(lines)
    if not segs:
        return []
    hist = np.zeros(180, dtype=np.float64)
    cells: List[set] = [set() for _ in range(180)]
    for angle, mx, my, length in segs:
        b = int(round(angle)) % 180
        hist[b] += length
        cells[b].add((min(int(3 * my / h), 2), min(int(3 * mx / w), 2)))

    tol = int(CADASTRE_TOL_DEG)
    offsets = range(-tol, tol + 1)
    mass = np.array([sum(hist[(i + o) % 180] for o in offsets) for i in range(180)])
    total = float(hist.sum())

    p = int(np.argmax(mass))
    if mass[p] < min_share * total:
        return []
    spread = set().union(*(cells[(p + o) % 180] for o in offsets))
    if len(spread) < min_blocks:
        return []
    axis = _mean_axis([s for s in segs if _angle_diff(s[0], p) <= 2 * tol])
    return [axis, (axis + 90.0) % 180.0]


def _cadastre_corridor(
    lines: Optional[np.ndarray],
    cadastre_angles: Sequence[float],
    shape: Tuple[int, int],
    radius: int = CADASTRE_CORRIDOR_PX,
) -> np.ndarray:
    """Boolean mask of a thin corridor around the tile's cadastral-aligned line segments."""
    mask = np.zeros(shape, dtype=np.uint8)
    if lines is None or not cadastre_angles:
        return mask > 0
    for row in np.asarray(lines).reshape(-1, 4):
        x1, y1, x2, y2 = [int(v) for v in row]
        length = math.hypot(x2 - x1, y2 - y1)
        angle = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
        if length >= 7.0 and _is_cadastral(angle, length, cadastre_angles):
            cv2.line(mask, (x1, y1), (x2, y2), 1, 1)
    k = 2 * radius + 1
    return cv2.dilate(mask, np.ones((k, k), np.uint8), iterations=1) > 0


def _split_cadastral(
    lines: Optional[np.ndarray],
    cadastre_angles: Sequence[float],
    corridor: np.ndarray,
) -> Tuple[Optional[np.ndarray], float]:
    """
    Separate window segments into free geometry and modern cadastre. A segment is cadastral if it
    runs along a dominant tile orientation, or if its midpoint sits in the corridor around one
    (the high-pass filter rounds parcel corners into short segments at arbitrary angles).
    Returns (free_lines or None, length share of cadastral segments).
    """
    if lines is None or len(lines) == 0:
        return None, 0.0
    free, cad_len, total_len = [], 0.0, 0.0
    h, w = corridor.shape
    for row in np.asarray(lines).reshape(-1, 4):
        x1, y1, x2, y2 = [float(v) for v in row]
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 7.0:
            continue
        angle = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
        my = min(int(round((y1 + y2) / 2.0)), h - 1)
        mx = min(int(round((x1 + x2) / 2.0)), w - 1)
        total_len += length
        if _is_cadastral(angle, length, cadastre_angles) or corridor[my, mx]:
            cad_len += length
        else:
            free.append(row)
    ratio = cad_len / total_len if total_len > 0.0 else 0.0
    return (np.asarray(free).reshape(-1, 1, 4) if free else None), ratio


def _split_infra(
    lines: Optional[np.ndarray],
    infra_mask: Optional[np.ndarray],
    min_overlap: float = 0.5,
) -> Tuple[Optional[np.ndarray], float]:
    """
    Drop segments that run along mapped OSM roads/waterways (>= min_overlap of sampled points
    inside the buffered mask). Returns (remaining lines or None, length share of OSM segments).
    """
    if lines is None or len(lines) == 0 or infra_mask is None or not infra_mask.any():
        return lines, 0.0
    h, w = infra_mask.shape
    keep, infra_len, total_len = [], 0.0, 0.0
    for row in np.asarray(lines).reshape(-1, 4):
        x1, y1, x2, y2 = [float(v) for v in row]
        length = math.hypot(x2 - x1, y2 - y1)
        n = max(int(length), 2)
        xs = np.clip(np.round(np.linspace(x1, x2, n)).astype(int), 0, w - 1)
        ys = np.clip(np.round(np.linspace(y1, y2, n)).astype(int), 0, h - 1)
        total_len += length
        if float(np.mean(infra_mask[ys, xs])) >= min_overlap:
            infra_len += length
        else:
            keep.append(row)
    ratio = infra_len / total_len if total_len > 0.0 else 0.0
    return (np.asarray(keep).reshape(-1, 1, 4) if keep else None), ratio


def _count_roman_geometry(lines: Optional[np.ndarray]) -> Tuple[int, int, int]:
    """
    Count human-made geometric signatures among detected line segments:
    - ortho_pairs: 80°-100° right-angle pairs (villas, forts, walls)
    - parallel_pairs: <=8° pairs that are truly side by side (>= 3 px perpendicular offset),
      so fragments of one broken line are not counted as roads/double walls.
    """
    segs = _segments(lines)

    ortho_pairs = 0
    parallel_pairs = 0
    n = len(segs)
    for i in range(n):
        a1, mx1, my1, _ = segs[i]
        nx, ny = -math.sin(math.radians(a1)), math.cos(math.radians(a1))
        for j in range(i + 1, n):
            a2, mx2, my2, _ = segs[j]
            if math.hypot(mx1 - mx2, my1 - my2) > 60.0:
                continue
            diff = _angle_diff(a1, a2)
            if 80.0 <= diff <= 100.0:
                ortho_pairs += 1
            elif diff <= 8.0:
                perp_dist = abs((mx2 - mx1) * nx + (my2 - my1) * ny)
                if perp_dist >= 3.0:
                    parallel_pairs += 1

    return n, ortho_pairs, parallel_pairs


def _window_starts(n: int, window: int, stride: int) -> List[int]:
    """Sliding-window offsets that always include the last full window at n - window."""
    starts = list(range(0, n - window + 1, stride))
    if starts and starts[-1] != n - window:
        starts.append(n - window)
    return starts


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


def _persistence(z_arr: np.ndarray, valid_stack: np.ndarray, denom: np.ndarray, thresh: float = 1.05) -> np.ndarray:
    """Fraction of valid years where the anomaly keeps the same sign beyond +/- thresh."""
    neg = np.sum((z_arr < -thresh) & valid_stack, axis=0) / denom
    pos = np.sum((z_arr > thresh) & valid_stack, axis=0) / denom
    return np.maximum(neg, pos)


def analyze_multiyear_tile(
    tile_index: int,
    years: List[int],
    stack: np.ndarray,
    transform,
    window_size: int = 96,
    stride: int = 64,
    max_candidates_per_tile: int = 2,
    infra_mask: Optional[np.ndarray] = None,
) -> Tuple[List[GhostCandidate], List[ByproductDetection], Dict[str, int]]:
    """
    Stack a 5-year (T, 7, H, W) Sentinel-2 cube like a long-exposure photograph:
    - High-pass detrend NDVI, Red-Edge NDRE, and SWIR NDMI per year.
    - Compute 5-year temporal persistence so transient farming noise cancels out.
    - Detect geometry only on native 10 m NDVI (B08/B04); 20 m NDRE/NDMI are supporting evidence.
    - Suppress lines aligned with the tile's dominant modern cadastral orientations.
    - Score surviving geometric structures with the Ghost Index (subsurface vs. visible RGB).
    - Apply analytical vetos and extract hydrological byproducts.
    """
    veto_stats: Dict[str, int] = {}
    if stack.ndim != 4 or stack.shape[0] < 3:
        return [], [], {"INSUFFICIENT_YEARS": 1}

    t_count, _, h, w = stack.shape

    rgb_list = []
    ndbi_list = []
    ndvi_z_list = []
    support_z_list = []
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
        ndvi_z_list.append(np.where(valid, z_ndvi, np.nan))
        support_z_list.append(np.where(valid, 0.6 * z_ndre + 0.4 * z_ndmi, np.nan))
        cropmark_z_list.append(np.where(valid, z_crop, np.nan))
        ndmi_z_list.append(np.where(valid, z_ndmi, np.nan))
        valid_list.append(valid)

    valid_stack = np.stack(valid_list, axis=0)
    valid_count = np.sum(valid_stack, axis=0)
    good_pixel = valid_count >= max(3, int(math.ceil(t_count * 0.6)))

    ndvi_arr = np.stack(ndvi_z_list, axis=0)
    support_arr = np.stack(support_z_list, axis=0)
    crop_arr = np.stack(cropmark_z_list, axis=0)
    ndmi_arr = np.stack(ndmi_z_list, axis=0)
    ndbi_arr = np.stack(ndbi_list, axis=0)
    rgb_arr = np.stack(rgb_list, axis=0)

    with np.errstate(all="ignore"):
        stacked_ndvi = np.nan_to_num(np.nanmedian(ndvi_arr, axis=0), nan=0.0).astype(np.float32)
        stacked_cropmark = np.nan_to_num(np.nanmedian(crop_arr, axis=0), nan=0.0).astype(np.float32)
        stacked_ndmi = np.nan_to_num(np.nanmedian(ndmi_arr, axis=0), nan=0.0).astype(np.float32)
        median_ndbi = np.nan_to_num(np.nanmedian(ndbi_arr, axis=0), nan=0.0).astype(np.float32)
        median_rgb = np.nan_to_num(np.nanmedian(rgb_arr, axis=0), nan=0.0).astype(np.float32)

    denom = np.maximum(valid_count, 1).astype(np.float32)
    # Single-band NDVI z-noise is ~N(0,1), so the 1.05 cut used for the old 3-band blend lets
    # plain noise look persistent; 1.5 sigma keeps random same-sign streaks rare.
    temporal_persistence = np.where(good_pixel, _persistence(ndvi_arr, valid_stack, denom, 1.5), 0.0).astype(np.float32)
    support_persistence = np.where(good_pixel, _persistence(support_arr, valid_stack, denom), 0.0).astype(np.float32)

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

    # Geometry signal from native 10 m NDVI only. Soft persistence weighting + mild smoothing
    # tolerates 0.5-1.0 px inter-year jitter.
    soft_weight = np.power(np.clip(temporal_persistence, 0.0, 1.0), 1.5)
    persistent_signal = np.where(temporal_persistence >= 0.40, np.abs(stacked_ndvi) * soft_weight, 0.0)
    persistent_smooth = cv2.GaussianBlur(persistent_signal.astype(np.float32), (0, 0), sigmaX=0.8, sigmaY=0.8)
    sig_u8 = np.clip(persistent_smooth * 95.0, 0, 255).astype(np.uint8)
    invalid_border = cv2.dilate((~good_pixel).astype(np.uint8), np.ones((7, 7), np.uint8), iterations=1) > 0

    tile_edges = cv2.Canny(sig_u8, 25, 85)
    tile_edges[invalid_border] = 0
    tile_lines = cv2.HoughLinesP(tile_edges, **HOUGH_PARAMS)
    cadastre_angles = _cadastre_angles(tile_lines, h, w)
    corridor = _cadastre_corridor(tile_lines, cadastre_angles, (h, w))

    candidates: List[GhostCandidate] = []

    for y in _window_starts(h, window_size, stride):
        for x in _window_starts(w, window_size, stride):
            win_valid = good_pixel[y : y + window_size, x : x + window_size]
            if float(np.mean(win_valid)) < 0.75:
                continue

            win_sig = sig_u8[y : y + window_size, x : x + window_size]
            edges = cv2.Canny(win_sig, 25, 85)
            edges[invalid_border[y : y + window_size, x : x + window_size]] = 0

            lines = cv2.HoughLinesP(edges, **HOUGH_PARAMS)
            win_infra = None if infra_mask is None else infra_mask[y : y + window_size, x : x + window_size]
            non_infra_lines, infra_ratio = _split_infra(lines, win_infra)
            free_lines, cadastre_ratio = _split_cadastral(
                non_infra_lines, cadastre_angles, corridor[y : y + window_size, x : x + window_size]
            )
            line_count, ortho_pairs, parallel_pairs = _count_roman_geometry(free_lines)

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
            win_support = support_persistence[y : y + window_size, x : x + window_size]
            support_pers = float(np.percentile(win_support[pers_band], 75))
            mean_ndbi = float(np.mean(median_ndbi[y : y + window_size, x : x + window_size][win_valid]))

            # Ghost Index: reward persistent geometry, divide by visible RGB clutter.
            # 20 m NDRE/NDMI agreement only scales the score (0.8x-1.2x); it never draws lines.
            geom_bonus = 1.0 + 0.35 * min(ortho_pairs, 8) + 0.20 * min(parallel_pairs, 8)
            subsurface_strength = mean_pers * geom_bonus * (1.0 + min(line_count, 20) / 15.0)
            subsurface_strength *= 0.8 + 0.4 * support_pers
            ghost_index = float(subsurface_strength / (rgb_visibility + 0.25))

            metrics = {
                "mean_ndbi": mean_ndbi,
                "rgb_visibility": rgb_visibility,
                "infra_ratio": infra_ratio,
                "cadastre_ratio": cadastre_ratio,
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
                yr_win = np.abs(ndvi_arr[idx_y, y : y + window_size, x : x + window_size])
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
