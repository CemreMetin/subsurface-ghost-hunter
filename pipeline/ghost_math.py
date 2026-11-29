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
# Segments within this many px of a median-RGB edge count as visible: Canny on the persistence map
# traces a visible wall or track a few pixels off its RGB edge.
RGB_EDGE_BAND_PX = 4
# Only segments >= 24 px (~190 m) vote for the tile orientation: field boundaries run that long,
# while the walls of a <= 140 m structure cannot, so a strong building never becomes its own cadastre.
CADASTRE_MIN_LEN_PX = 24.0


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


def _is_cadastral(angle: float, cadastre_angles: Sequence[float]) -> bool:
    # Fixed tolerance: widening it for short segments (atan(2/L), ~14° at 8 px) swallowed the walls
    # of any structure within ~14° of the parcel grid, which segment-level vetos can no longer afford.
    return any(_angle_diff(angle, c) <= CADASTRE_TOL_DEG for c in cadastre_angles)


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
    segs = [s for s in _segments(lines) if s[3] >= CADASTRE_MIN_LEN_PX]
    if not segs:
        return []
    hist = np.zeros(180, dtype=np.float64)
    cells: List[set] = [set() for _ in range(180)]
    for angle, mx, my, length in segs:
        b = int(round(angle)) % 180
        hist[b] += length
        # A long boundary crosses several cells, so count every cell along it, not only its midpoint.
        hx = math.cos(math.radians(angle)) * length / 2.0
        hy = math.sin(math.radians(angle)) * length / 2.0
        for f in (-1.0, -0.5, 0.0, 0.5, 1.0):
            px, py = mx + f * hx, my + f * hy
            cells[b].add((min(max(int(3 * py / h), 0), 2), min(max(int(3 * px / w), 0), 2)))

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


def _split_cadastral(
    lines: Optional[np.ndarray],
    cadastre_angles: Sequence[float],
) -> Tuple[Optional[np.ndarray], float]:
    """
    Separate window segments into free geometry and modern cadastre: a segment is cadastral if it
    runs along a dominant tile orientation (parallel side lobes go later in _drop_echoes).
    Returns (free_lines or None, total length of cadastral segments).
    """
    if lines is None or len(lines) == 0:
        return None, 0.0
    free, cad_len = [], 0.0
    for row in np.asarray(lines).reshape(-1, 4):
        x1, y1, x2, y2 = [float(v) for v in row]
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 7.0:
            continue
        angle = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
        if _is_cadastral(angle, cadastre_angles):
            cad_len += length
        else:
            free.append(row)
    return (np.asarray(free).reshape(-1, 1, 4) if free else None), cad_len


def _split_by_mask(
    lines: Optional[np.ndarray],
    mask: Optional[np.ndarray],
    min_overlap: float = 0.5,
) -> Tuple[Optional[np.ndarray], float]:
    """
    Drop segments that run along a mask (OSM roads/waterways, or edges visible in median RGB):
    >= min_overlap of sampled points inside it. Returns (remaining lines or None, dropped length).
    """
    if lines is None or len(lines) == 0 or mask is None or not mask.any():
        return lines, 0.0
    h, w = mask.shape
    keep, dropped_len = [], 0.0
    for row in np.asarray(lines).reshape(-1, 4):
        x1, y1, x2, y2 = [float(v) for v in row]
        length = math.hypot(x2 - x1, y2 - y1)
        n = max(int(length), 2)
        xs = np.clip(np.round(np.linspace(x1, x2, n)).astype(int), 0, w - 1)
        ys = np.clip(np.round(np.linspace(y1, y2, n)).astype(int), 0, h - 1)
        if float(np.mean(mask[ys, xs])) >= min_overlap:
            dropped_len += length
        else:
            keep.append(row)
    return (np.asarray(keep).reshape(-1, 1, 4) if keep else None), dropped_len


def _drop_echoes(
    free_lines: Optional[np.ndarray],
    all_lines: Optional[np.ndarray],
    band_px: float = 12.0,
    tol_deg: float = 8.0,
) -> Tuple[Optional[np.ndarray], float]:
    """
    The sigma-9 high-pass leaves parallel side-lobe edges beside every strong line. Once a modern
    line is stripped, a free segment parallel to it (<= tol_deg) within band_px of it is its echo.
    Returns (remaining lines or None, dropped length).
    """
    if free_lines is None or all_lines is None:
        return free_lines, 0.0
    free_rows = [tuple(int(v) for v in r) for r in np.asarray(free_lines).reshape(-1, 4)]
    free_set = set(free_rows)
    stripped = []
    for r in np.asarray(all_lines).reshape(-1, 4):
        x1, y1, x2, y2 = [float(v) for v in r]
        length = math.hypot(x2 - x1, y2 - y1)
        if tuple(int(v) for v in r) not in free_set and length >= 7.0:
            angle = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
            stripped.append((angle, x1, y1, (x2 - x1) / length, (y2 - y1) / length, length))
    if not stripped:
        return free_lines, 0.0

    keep, dropped_len = [], 0.0
    for row in free_rows:
        x1, y1, x2, y2 = [float(v) for v in row]
        length = math.hypot(x2 - x1, y2 - y1)
        angle = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        echo = False
        for s_angle, sx, sy, ux, uy, s_len in stripped:
            if _angle_diff(angle, s_angle) > tol_deg:
                continue
            along = (mx - sx) * ux + (my - sy) * uy
            across = abs(-(mx - sx) * uy + (my - sy) * ux)
            if across <= band_px and -band_px <= along <= s_len + band_px:
                echo = True
                break
        if echo:
            dropped_len += length
        else:
            keep.append(row)
    return (np.asarray(keep).reshape(-1, 1, 4) if keep else None), dropped_len


def _draw_lines(lines: Optional[np.ndarray], size: int) -> np.ndarray:
    overlay = np.zeros((size, size), dtype=np.uint8)
    if lines is not None:
        for row in np.asarray(lines).reshape(-1, 4):
            lx1, ly1, lx2, ly2 = [int(v) for v in row]
            cv2.line(overlay, (lx1, ly1), (lx2, ly2), 255, 1, cv2.LINE_AA)
    return overlay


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
    """
    Net sign persistence |pos - neg| over valid years beyond +/- thresh. A buried wall (3-/0+) keeps
    0.6, while a rotating-crop parcel edge that flips sign (3+/2-) drops to 0.2; max(pos, neg) would
    score both >= 0.6 because any 5 strong years always hold a 3-year same-sign majority.
    """
    neg = np.sum((z_arr < -thresh) & valid_stack, axis=0) / denom
    pos = np.sum((z_arr > thresh) & valid_stack, axis=0) / denom
    return np.abs(pos - neg)


def analyze_multiyear_tile(
    tile_index: int,
    years: List[int],
    stack: np.ndarray,
    transform,
    window_size: int = 96,
    stride: int = 64,
    max_candidates_per_tile: int = 2,
    infra_mask: Optional[np.ndarray] = None,
    settlement_mask: Optional[np.ndarray] = None,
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
    # Sign test on a 1 px-smoothed z: with 0.5-1 px inter-year jitter a wall-edge pixel otherwise
    # lands in the positive high-pass halo of the room beside it in some years, and |pos - neg| cancels.
    ndvi_sign_arr = np.stack(
        [cv2.GaussianBlur(np.nan_to_num(ndvi_arr[i], nan=0.0), (0, 0), 1.0) for i in range(t_count)]
    )
    temporal_persistence = np.where(good_pixel, _persistence(ndvi_sign_arr, valid_stack, denom, 1.5), 0.0).astype(np.float32)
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
    k_band = 2 * RGB_EDGE_BAND_PX + 1
    rgb_edge_band = cv2.dilate(rgb_edges, np.ones((k_band, k_band), np.uint8), iterations=1) > 0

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
            if int(np.sum(_draw_lines(lines, window_size) > 0)) < 20:
                continue

            # Strip modern segments one by one (mapped infrastructure, RGB-visible edges, cadastre)
            # so a buried structure survives next to a road or parcel edge in the same window.
            win = (slice(y, y + window_size), slice(x, x + window_size))
            win_infra = None if infra_mask is None else infra_mask[win]
            win_built = None if settlement_mask is None else settlement_mask[win]
            win_rgb_edges = rgb_edges_dilated[y : y + window_size, x : x + window_size]
            kept, built_len = _split_by_mask(lines, win_built)
            kept, infra_len = _split_by_mask(kept, win_infra)
            kept, visible_len = _split_by_mask(kept, rgb_edge_band[y : y + window_size, x : x + window_size])
            free_lines, cad_len = _split_cadastral(kept, cadastre_angles)
            removed = {"BUILT_UP": built_len, "OSM_INFRA": infra_len, "SURFACE_VISIBLE": visible_len, "CADASTRE_ALIGNED": cad_len}
            dominant = max(removed, key=removed.get)
            free_lines, echo_len = _drop_echoes(free_lines, lines)
            removed[dominant] += echo_len
            free_len = sum(seg[3] for seg in _segments(free_lines))
            line_count, ortho_pairs, parallel_pairs = _count_roman_geometry(free_lines)
            mean_ndbi = float(np.mean(median_ndbi[y : y + window_size, x : x + window_size][win_valid]))

            overlay = _draw_lines(free_lines, window_size)
            line_mask = overlay > 0
            line_px = int(np.sum(line_mask))
            if line_px < 20:
                key = dominant if removed[dominant] > 0.0 else "NO_GEOMETRY"
                veto_stats[key] = veto_stats.get(key, 0) + 1
                continue

            # Share of the remaining geometry that still touches RGB-visible edges
            rgb_visibility = float(np.sum(line_mask & win_rgb_edges)) / float(line_px)

            win_pers = temporal_persistence[y : y + window_size, x : x + window_size]
            pers_band = cv2.dilate(overlay, np.ones((3, 3), np.uint8), iterations=1) > 0
            mean_pers = float(np.percentile(win_pers[pers_band], 75))
            win_support = support_persistence[y : y + window_size, x : x + window_size]
            support_pers = float(np.percentile(win_support[pers_band], 75))

            # Ghost Index: reward persistent geometry, divide by visible RGB clutter.
            # 20 m NDRE/NDMI agreement only scales the score (0.8x-1.2x); it never draws lines.
            geom_bonus = 1.0 + 0.35 * min(ortho_pairs, 8) + 0.20 * min(parallel_pairs, 8)
            subsurface_strength = mean_pers * geom_bonus * (1.0 + min(line_count, 20) / 15.0)
            subsurface_strength *= 0.8 + 0.4 * support_pers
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
                # Too little geometry left because modern lines dominated: keep the modern label.
                if key == "NO_GEOMETRY" and removed[dominant] > free_len:
                    key = dominant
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
