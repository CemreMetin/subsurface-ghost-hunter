"""
Offline V7 prototype (0 PU): a second detection channel for ploughed mounds and buried complexes,
next to the V6 line detector. Runs only on the 12-band caches written by benchmarks/a3_real_sites.

Detector, per tile (7 input bands: NDVI, NDRE, NDMI, BSI):
  1. Parcels: marker watershed on the summed per-year NDVI gradient (plus mapped OSM roads);
     regions smaller than MIN_PARCEL_PX (~2 ha) stay unassigned so a 60-150 m buried blob cannot
     become its own "parcel" and be normalised away.
  2. Intra-parcel robust z per index and year (field median / MAD); unassigned pixels take the
     statistics of the nearest field. Crop and irrigation differences between fields cancel out.
  3. Physical sign alignment: NDVI, NDRE, NDMI and -BSI all point "wetter / greener", so a dry
     buried structure is negative in every one of them.
  4. Per-year score = mean aligned z x band agreement, smoothed at blob scale; net sign persistence
     |pos - neg| over years; persistent compact blobs (60-300 m, elongation <= 3, mostly off OSM
     roads and settlements) are kept.
  5. Candidates: dry blobs only (wet ones are irrigation in Nigde), not touching a 16 px tile margin,
     optionally not visible as a dark / bright spot in median RGB, top 2 per tile. The crossing
     score (modern parcels covered with the same sign) is computed for inspection.

Evaluation: A3 site recall, A2 FP / 100 km^2 on untouched Nigde tiles, and A2 recovery of injected
RGB-invisible dry blobs that straddle a parcel boundary (V6 scored on the same injections).
Usage: PYTHONPATH=. python -m benchmarks.v7_prototype [--trials 8] [--season spring_late]
"""
import argparse
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from rasterio.transform import Affine

from benchmarks.a3_real_sites import (
    A3_DIR, B, SEASONS, TILE_KM, TILE_PX, WINDOW_PX, cache_path, load_osm, load_sites, metric_maps, run_detector,
)

PX_M = TILE_KM * 1000.0 / TILE_PX
MIN_PARCEL_PX = 330                     # ~2 ha at 7.8 m/px
BLOB_AREA_PX = (math.pi * (30 / PX_M) ** 2, math.pi * (150 / PX_M) ** 2)   # 60-300 m diameter
SIGN = {"NDVI": 1.0, "NDRE": 1.0, "NDMI": 1.0, "BSI": -1.0}
# The 7 input bands V6 already downloads give all four; the 12-band TCB / TCW variant never beat it.
V7_INDICES = ("NDVI", "NDRE", "NDMI", "BSI")
YEAR_Z, MAP_Z, PERSIST = 1.0, 1.0, 0.6  # fixed a priori, not tuned on A3
EDGE_MARGIN_PX = 16  # blobs touching the tile border are half-cut fields
RGB_VETO_Z = 1.2     # |intra-parcel z| of median RGB brightness: a dark / bright spot visible on imagery
# name -> (YEAR_Z, RGB veto). All variants keep only dry (sign -1) blobs: in Nigde the persistent wet
# blobs are irrigation and green patches, and they set the A2 false-positive threshold.
V7_VARIANTS = {"V7dry": (1.0, False), "V7dry+rgb": (1.0, True), "V7dry z0.7": (0.7, False), "V7dry+rgb z0.7": (0.7, True)}
FIG_PATH = Path("data/benchmark_cache/v7_prototype_diagnostics.png")
A2_SITES = A3_DIR / "a2_tiles.json"


@dataclass
class Blob:
    x: float
    y: float
    area: int
    score: float
    sign: int
    crossing: int
    rgb_z: float
    edge: bool


# ---------------------------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------------------------

def segment_parcels(ndvi: np.ndarray, infra: Optional[np.ndarray]) -> np.ndarray:
    """
    (T, H, W) NDVI -> int32 parcel labels; 0 = watershed line or a region smaller than MIN_PARCEL_PX.
    Marker watershed on the summed per-year NDVI gradient: Canny on 10 m bare / textured terrain
    either finds no closed fields or shatters everything, while watershed always partitions the tile.
    Markers are the calmest 30% of pixels (parameter picked for field coverage, not for recall).
    """
    t_count, h, w = ndvi.shape
    grad = np.zeros((h, w), np.float32)
    for t in range(t_count):
        band = np.nan_to_num(ndvi[t], nan=float(np.nanmedian(ndvi[t]))).astype(np.float32)
        band = cv2.GaussianBlur(band, (0, 0), 1.0)
        mag = np.hypot(cv2.Sobel(band, cv2.CV_32F, 1, 0), cv2.Sobel(band, cv2.CV_32F, 0, 1))
        grad += mag / max(float(np.percentile(mag, 90)), 1e-6)
    if infra is not None:
        grad[infra] = grad.max()  # mapped roads and canals always separate fields
    calm = (grad < np.percentile(grad, 30)).astype(np.uint8)
    calm = cv2.morphologyEx(calm, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    _, markers, stats, _ = cv2.connectedComponentsWithStats(calm, connectivity=4)
    markers[np.isin(markers, np.where(stats[:, cv2.CC_STAT_AREA] < 20)[0])] = 0
    image = cv2.cvtColor(np.clip(grad / max(np.percentile(grad, 99), 1e-6) * 255, 0, 255).astype(np.uint8),
                         cv2.COLOR_GRAY2BGR)
    labels = cv2.watershed(image, markers.astype(np.int32))
    labels[labels < 0] = 0
    ids, counts = np.unique(labels[labels > 0], return_counts=True)
    labels[np.isin(labels, ids[counts < MIN_PARCEL_PX])] = 0
    return labels


def _robust(vals: np.ndarray) -> Tuple[float, float]:
    med = float(np.median(vals))
    return med, 1.4826 * float(np.median(np.abs(vals - med)))


def nearest_parcel(labels: np.ndarray) -> np.ndarray:
    """Give every unassigned pixel the label of the nearest assigned one (a max-dilation would hand
    boundary strips to whichever neighbour has the larger ID)."""
    if not (labels == 0).any() or not (labels > 0).any():
        return labels.astype(np.int32)
    _, idx = cv2.distanceTransformWithLabels((labels == 0).astype(np.uint8), cv2.DIST_L2, 5,
                                             labelType=cv2.DIST_LABEL_PIXEL)
    seeds = labels[labels > 0]  # DIST_LABEL_PIXEL numbers the zero pixels in raster order from 1
    return seeds[idx - 1].astype(np.int32)


def parcel_z(cube: np.ndarray, labels: np.ndarray, usable: np.ndarray) -> np.ndarray:
    """Intra-parcel robust z per year; pixels no field reaches use a local Gaussian mean / std (sigma 15 px)."""
    out = np.zeros_like(cube, dtype=np.float32)
    # Boundary strips and sub-2 ha islands (e.g. a buried blob ringed by its own edges) borrow the
    # statistics of the field they sit in, so the anomaly is measured against that field.
    owner = nearest_parcel(labels)
    ids = [i for i in np.unique(labels) if i > 0]
    for t in range(cube.shape[0]):
        x = cube[t]
        ok = usable & np.isfinite(x)
        if ok.sum() < 100:
            continue
        # Floor from within-field spread: the tile-wide MAD is dominated by crop differences.
        scales = [_robust(x[(labels == i) & ok])[1] for i in ids if ((labels == i) & ok).sum() >= 30]
        floor = 0.5 * max(float(np.median(scales)) if scales else _robust(x[ok])[1], 1e-4)
        filled = np.where(ok, x, 0.0).astype(np.float32)
        w = cv2.GaussianBlur(ok.astype(np.float32), (0, 0), 15)
        mean = cv2.GaussianBlur(filled, (0, 0), 15) / np.maximum(w, 1e-6)
        var = cv2.GaussianBlur(filled ** 2, (0, 0), 15) / np.maximum(w, 1e-6) - mean ** 2
        z = (x - mean) / np.maximum(np.sqrt(np.maximum(var, 0)), floor)
        for i in ids:
            stats_px = (labels == i) & ok
            if stats_px.sum() >= 30:
                med, scale = _robust(x[stats_px])
                m = (owner == i) & ok
                z[m] = (x[m] - med) / max(scale, floor)
        out[t] = np.where(ok, np.clip(z, -6, 6), 0.0)
    return out


def v7_detect(raw: np.ndarray, infra: Optional[np.ndarray], settlement: Optional[np.ndarray],
              indices: Sequence[str] = V7_INDICES, maps: Optional[Dict[str, np.ndarray]] = None,
              labels: Optional[np.ndarray] = None, year_z: float = YEAR_Z) -> Tuple[List[Blob], Dict[str, np.ndarray]]:
    """All persistent compact blobs of one tile (unsorted, ungated) plus diagnostic maps."""
    maps = maps or metric_maps(raw)
    h, w = raw.shape[-2:]
    modern = np.zeros((h, w), bool)
    for m in (infra, settlement):
        if m is not None:
            modern |= m
    labels = segment_parcels(maps["NDVI"], infra) if labels is None else labels
    usable = ~modern

    stack = np.stack([SIGN[k] * parcel_z(maps[k], labels, usable) for k in indices])  # (K, T, H, W)
    mean = stack.mean(axis=0)
    agree = (np.sign(stack) == np.sign(mean)[None]).mean(axis=0)
    score_t = mean * agree
    score_t = np.stack([cv2.GaussianBlur(s.astype(np.float32), (0, 0), 3.0) for s in score_t])

    valid_t = np.isfinite(maps["NDVI"])
    n_valid = np.maximum(valid_t.sum(axis=0), 1)
    pos = ((score_t > year_z) & valid_t).sum(axis=0)
    neg = ((score_t < -year_z) & valid_t).sum(axis=0)
    persistence = np.abs(pos - neg) / n_valid
    with np.errstate(all="ignore"):
        med = np.nanmedian(np.where(valid_t, score_t, np.nan), axis=0)
    final = np.where((persistence >= PERSIST) & usable, np.nan_to_num(med), 0.0)
    brightness = raw[:, [B["B02"], B["B03"], B["B04"]]].mean(axis=1)
    with np.errstate(all="ignore"):
        rgb_z = np.nan_to_num(np.nanmedian(np.where(valid_t, parcel_z(brightness, labels, usable), np.nan), axis=0))

    # Hysteresis: a blob is the half-threshold region around a peak >= MAP_Z, so a fragment of a
    # whole-field anomaly (a big half-threshold region) fails the size limit instead of passing as a blob.
    blobs = []
    for sign in (1, -1):
        mask = (sign * final >= 0.5 * MAP_Z).astype(np.uint8)
        n, comp, stats, cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
        for i in range(1, n):
            area = int(stats[i, cv2.CC_STAT_AREA])
            if not BLOB_AREA_PX[0] <= area <= BLOB_AREA_PX[1]:
                continue
            if (sign * final[comp == i]).max() < MAP_Z:
                continue
            ys, xs = np.nonzero(comp == i)
            eig = np.linalg.eigvalsh(np.cov(np.stack([xs, ys])) + 1e-6 * np.eye(2))
            if eig[1] / eig[0] > 9.0:                      # elongation (axis ratio) > 3: ditch or road
                continue
            region = comp == i
            left, top = stats[i, cv2.CC_STAT_LEFT], stats[i, cv2.CC_STAT_TOP]
            edge = bool(left < EDGE_MARGIN_PX or top < EDGE_MARGIN_PX
                        or left + stats[i, cv2.CC_STAT_WIDTH] > w - EDGE_MARGIN_PX
                        or top + stats[i, cv2.CC_STAT_HEIGHT] > h - EDGE_MARGIN_PX)
            parts = [lab for lab in np.unique(labels[region]) if lab > 0 and (labels[region] == lab).mean() >= 0.15]
            crossing = sum(1 for lab in parts if sign * final[region & (labels == lab)].mean() >= 0.5 * MAP_Z)
            blobs.append(Blob(float(cents[i, 0]), float(cents[i, 1]), area,
                              float(np.abs(final[region]).mean() * persistence[region].mean()), sign, crossing,
                              float(rgb_z[region].mean()), edge))
    return blobs, {"labels": labels, "final": final, "persistence": persistence, "rgb_z": rgb_z}


def dry_candidates(blobs: List[Blob], rgb_veto: bool, k: int = 2) -> List[Blob]:
    """Top-k dry interior blobs, optionally without the ones visible in median RGB."""
    keep = [b for b in blobs if b.sign == -1 and not b.edge and (not rgb_veto or abs(b.rgb_z) < RGB_VETO_Z)]
    return sorted(keep, key=lambda b: -b.score)[:k]


def _hit(points: Sequence[Tuple[float, float]], centre: Tuple[float, float]) -> bool:
    half = WINDOW_PX / 2.0
    return any(abs(x - centre[0]) <= half and abs(y - centre[1]) <= half for x, y in points)


# ---------------------------------------------------------------------------------------------
# Injection
# ---------------------------------------------------------------------------------------------

def inject_blob(raw: np.ndarray, rng: np.random.Generator, centre: Tuple[float, float], diam_px: float,
                strength: float, active_years: int = 4) -> np.ndarray:
    """RGB-invisible dry blob: SWIR up by `strength`, NIR plateau down by half of it, raised-cosine edge."""
    out = raw.copy()
    t_count, _, h, w = raw.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    for t in rng.choice(t_count, size=min(active_years, t_count), replace=False):
        r0, phi = rng.uniform(0.5, 1.0), rng.uniform(0, 2 * math.pi)
        cx, cy = centre[0] + r0 * math.cos(phi), centre[1] + r0 * math.sin(phi)
        r = np.hypot(xx - cx, yy - cy) / (diam_px / 2.0)
        f = strength * 0.5 * (1.0 + np.cos(np.pi * np.clip(r, 0.0, 1.0)))
        for band in ("B11", "B12"):
            out[t, B[band]] *= 1.0 + f
        for band in ("B06", "B07", "B08", "B8A"):
            out[t, B[band]] *= 1.0 - 0.5 * f
    return out


def boundary_pixels(labels: np.ndarray, margin: int) -> np.ndarray:
    """(N, 2) x, y of pixels where two assigned parcels meet, away from the tile border."""
    kernel = np.ones((7, 7), np.uint8)
    lab = labels.astype(np.float32)
    hi = cv2.dilate(lab, kernel)
    lo = -cv2.dilate(np.where(lab > 0, -lab, -1e9).astype(np.float32), kernel)  # smallest positive label
    ys, xs = np.nonzero((labels == 0) & (lo > 0) & (hi != lo))
    keep = (xs >= margin) & (xs < lab.shape[1] - margin) & (ys >= margin) & (ys < lab.shape[0] - margin)
    return np.stack([xs[keep], ys[keep]], axis=1)


# ---------------------------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------------------------

def _load(site: str, season: str):
    with np.load(cache_path(site, season)) as f:
        return f["raw"].astype(np.float32), [int(y) for y in f["years"]], Affine(*f["transform"])


Cand = Tuple[float, float, float]  # x, y, score


def run_all_methods(raw, years, tf, infra, settlement) -> Dict[str, List[Cand]]:
    """Top-2 candidates (x, y, score) per method: V6 (score = ghost index) and V7 with / without gate."""
    from pipeline.ghost_math import analyze_multiyear_tile
    from benchmarks.a3_real_sites import v6_stack

    cands, _, _ = analyze_multiyear_tile(0, years, v6_stack(raw), tf, infra_mask=infra, settlement_mask=settlement)
    inverse = ~tf
    out = {"V6": [(*inverse @ (c.lon, c.lat), c.ghost_index) for c in cands]}
    maps = metric_maps(raw)
    labels = segment_parcels(maps["NDVI"], infra)
    blobs = {yz: v7_detect(raw, infra, settlement, maps=maps, labels=labels, year_z=yz)[0]
             for yz in {v[0] for v in V7_VARIANTS.values()}}
    for name, (yz, rgb_veto) in V7_VARIANTS.items():
        out[name] = [(b.x, b.y, b.score) for b in dry_candidates(blobs[yz], rgb_veto)]
    return out


METHODS = ("V6",) + tuple(V7_VARIANTS)
FP_BUDGETS = (0, 2)  # allowed candidates on the untouched A2 tiles (0 and 6.25 per 100 km^2 on 32 km^2)


def operating_threshold(a2_scores: Sequence[float], budget: int) -> float:
    """Smallest score threshold that lets at most `budget` A2 candidates through (strictly greater)."""
    ranked = sorted(a2_scores, reverse=True)
    return ranked[budget] if len(ranked) > budget else -np.inf


def _hit_at(cands: Sequence[Cand], centre: Tuple[float, float], thr: float) -> bool:
    return _hit([(x, y) for x, y, sc in cands if sc > thr], centre)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Offline V7 prototype evaluation (0 PU)")
    parser.add_argument("--season", default="spring_late", choices=list(SEASONS))
    parser.add_argument("--trials", type=int, default=8)
    parser.add_argument("--sizes", default="80,120,160,200", help="injected blob diameters [m]")
    parser.add_argument("--strengths", default="0.04,0.08,0.12,0.20", help="SWIR gain (NIR loss is half)")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    centre = ((TILE_PX - 1) / 2.0, (TILE_PX - 1) / 2.0)

    # A2 first: the untouched Nigde tiles fix each method's thresholds at matched FP budgets.
    tiles = load_sites(A2_SITES)
    a2_osm = load_osm(tiles)
    data = []
    for t in tiles:
        if cache_path(t["name"], args.season).exists():
            infra, settlement = a2_osm.get(t["name"], (None, None))
            data.append((t["name"], *_load(t["name"], args.season), infra, settlement))
    base = {name: run_all_methods(raw, years, tf, infra, settlement) for name, raw, years, tf, infra, settlement in data}
    area_km2 = len(data) * TILE_KM ** 2
    thr = {m: {k: operating_threshold([c[2] for b in base.values() for c in b[m]], k) for k in FP_BUDGETS}
           for m in METHODS}
    thr_top2 = {m: -np.inf for m in METHODS}  # plain top-2 per tile, no threshold

    # A3: every site and season.
    sites = load_sites()
    osm = load_osm(sites)
    a3 = []
    for site in sites:
        infra, settlement = osm.get(site["name"], (None, None))
        for season in SEASONS:
            if cache_path(site["name"], season).exists():
                a3.append((site, season, run_all_methods(*_load(site["name"], season), infra, settlement)))

    # A2 injections (gain 0 = chance control: the same placement with nothing injected).
    sizes = [float(v) for v in args.sizes.split(",")]
    strengths = [0.0] + [float(v) for v in args.strengths.split(",")]
    trials = {}  # (i, j) -> list of (centre, results)
    dndmi = np.zeros((len(sizes), len(strengths)))
    for i, size in enumerate(sizes):
        diam = size / PX_M
        for j, strength in enumerate(strengths):
            trials[(i, j)] = []
            for trial in range(args.trials):
                rng = np.random.default_rng([args.seed, i, j, trial])
                name, raw, years, tf, infra, settlement = data[trial % len(data)]
                labels = segment_parcels(metric_maps(raw)["NDVI"], infra)
                spots = boundary_pixels(labels, int(diam) + 10)
                reach = WINDOW_PX / 2.0 + diam / 2.0
                exclude = [(x, y) for m in METHODS for x, y, _ in base[name][m]]
                spots = [c for c in spots if not any(abs(c[0] - x) < reach and abs(c[1] - y) < reach for x, y in exclude)]
                if not spots:
                    continue
                c = tuple(float(v) for v in spots[rng.integers(len(spots))])
                inj = inject_blob(raw, rng, c, diam, strength)
                yy, xx = np.mgrid[0:TILE_PX, 0:TILE_PX]
                core = np.hypot(xx - c[0], yy - c[1]) < diam / 4
                with np.errstate(all="ignore"):
                    dndmi[i, j] += float(np.nanmean(metric_maps(inj)["NDMI"][:, core] - metric_maps(raw)["NDMI"][:, core]))
                trials[(i, j)].append((c, run_all_methods(inj, years, tf, infra, settlement)))
            dndmi[i, j] /= max(len(trials[(i, j)]), 1)
        print(f"  injection size {size:.0f} m done")

    def recovery(m: str, t: float) -> np.ndarray:
        out = np.zeros((len(sizes), len(strengths)))
        for (i, j), runs in trials.items():
            out[i, j] = np.mean([_hit_at(res[m], c, t) for c, res in runs]) if runs else np.nan
        return out

    late = [(s, se, r) for s, se, r in a3 if se == args.season]
    print(f"\nOperating points ({args.season}; thresholds set on {len(data)} untouched Nigde tiles = {area_km2:.0f} km^2)")
    print(f"{'method':11s} {'A2 budget':>10s} {'FP/100km2':>9s} {'A3 all':>8s} {'A3 late':>8s} "
          f"{'buried':>7s} {'surface':>8s} {'inj>0':>6s} {'chance':>7s}")
    rec_primary = {}
    for m in METHODS:
        for label, t in [("top-2", thr_top2[m])] + [(f"<= {k} FP", thr[m][k]) for k in FP_BUDGETS]:
            n_fp = sum(1 for b in base.values() for c in b[m] if c[2] > t)
            hits = [_hit_at(r[m], centre, t) for _, _, r in a3]
            hits_late = [_hit_at(r[m], centre, t) for _, _, r in late]
            buried = [_hit_at(r[m], centre, t) for s, _, r in a3 if s.get("visibility") == "buried"]
            surface = [_hit_at(r[m], centre, t) for s, _, r in a3 if s.get("visibility") != "buried"]
            rec = recovery(m, t)
            if label == f"<= {FP_BUDGETS[-1]} FP":
                rec_primary[m] = rec
            print(f"{m:11s} {label:>10s} {100 * n_fp / area_km2:>9.1f} {sum(hits):>3d}/{len(hits):<4d} "
                  f"{sum(hits_late):>3d}/{len(hits_late):<4d} {sum(buried):>2d}/{len(buried):<4d} "
                  f"{sum(surface):>3d}/{len(surface):<4d} {100 * np.nanmean(rec[:, 1:]):>5.0f}% {100 * np.nanmean(rec[:, 0]):>6.0f}%")

    print(f"\nInjected dry blob recovery (%) at <= {FP_BUDGETS[-1]} A2 FP; rows = diameter, cols = SWIR gain")
    print("    gain    " + "  ".join(f"{s:>5.2f}" for s in strengths))
    print("    dNDMI   " + "  ".join(f"{dndmi[:, j].mean():>+5.3f}" for j in range(len(strengths))))
    for m in METHODS:
        print(f"  {m}")
        for i, size in enumerate(sizes):
            print(f"    {size:>4.0f} m  " + "  ".join(f"{100 * rec_primary[m][i, j]:>4.0f}%" for j in range(len(strengths))))
    print(f"    trials per cell: {min(len(v) for v in trials.values())}-{max(len(v) for v in trials.values())}")

    print(f"\nA3 site hits in {args.season} at <= {FP_BUDGETS[-1]} A2 FP")
    print(f"{'site':20s} {'vis':8s} " + " ".join(f"{m:>10s}" for m in METHODS))
    for s, _, r in late:
        print(f"{s['name']:20s} {s.get('visibility', '?'):8s} " +
              " ".join(f"{'YES' if _hit_at(r[m], centre, thr[m][FP_BUDGETS[-1]]) else '.':>10s}" for m in METHODS))

    save_diagnostics(sites, osm, data, args.season, rec_primary, sizes, strengths)
    print(f"\nSaved diagnostics: {FIG_PATH}")
    return 0


def save_diagnostics(sites, osm, data, season, rec, sizes, strengths) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from benchmarks.a3_real_sites import _median_rgb
    from tools.plot_journal import BG, MUTED, PANEL, TEXT

    rows = []
    for name in ("faustinopolis", "amorium", "kultepe"):
        site = next((s for s in sites if s["name"] == name), None)
        if site and cache_path(name, season).exists():
            raw, _, _ = _load(name, season)
            rows.append((name, raw, *osm.get(name, (None, None))))
    if data:
        name, raw, _, _, infra, settlement = data[0]
        rows.append((f"{name} (A2)", raw, infra, settlement))

    fig = plt.figure(figsize=(16, 3.6 * len(rows) + 3.8), facecolor=BG)
    grid = fig.add_gridspec(len(rows) + 1, 4)
    for r, (name, raw, infra, settlement) in enumerate(rows):
        blobs, diag = v7_detect(raw, infra, settlement, year_z=0.7)
        panels = [(_median_rgb(raw), None, "median RGB"),
                  (diag["labels"] % 23 + (diag["labels"] > 0), "tab20", f"parcels (>= {MIN_PARCEL_PX} px)"),
                  (diag["final"], "RdBu", "V7 persistent aligned z (blue = dry), z0.7"),
                  (diag["persistence"], "magma", "net sign persistence")]
        for c, (img, cmap, title) in enumerate(panels):
            ax = fig.add_subplot(grid[r, c])
            kw = {"vmin": -3, "vmax": 3} if c == 2 else {}
            ax.imshow(img, cmap=cmap, **kw) if cmap else ax.imshow(img)
            if c == 2:
                for b in dry_candidates(blobs, True, 4):
                    ax.add_patch(plt.Circle((b.x, b.y), math.sqrt(b.area / math.pi) + 4, fill=False,
                                            color="#39ff14", lw=1.2))
                    ax.text(b.x + 6, b.y, f"x{b.crossing}", color="#39ff14", fontsize=7)
            ax.set_title(f"{name} · {title}", color=TEXT, fontsize=8.5)
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_facecolor(PANEL)
    for c, m in enumerate(("V6", "V7dry", "V7dry+rgb", "V7dry+rgb z0.7")):
        ax = fig.add_subplot(grid[len(rows), c])
        ax.imshow(100 * rec[m], origin="lower", cmap="magma", vmin=0, vmax=100, aspect="auto")
        for i in range(len(sizes)):
            for j in range(len(strengths)):
                ax.text(j, i, f"{100 * rec[m][i, j]:.0f}", ha="center", va="center", color=TEXT, fontsize=8)
        ax.set_xticks(range(len(strengths)), [f"{s:.2f}" for s in strengths])
        ax.set_yticks(range(len(sizes)), [f"{s:.0f}" for s in sizes])
        ax.set_xlabel("SWIR gain", color=MUTED, fontsize=8)
        ax.set_ylabel("blob diameter [m]", color=MUTED, fontsize=8)
        ax.tick_params(colors=MUTED, labelsize=7.5)
        ax.set_title(f"{m} · injected blob recovery (%) at <= 2 A2 FP", color=TEXT, fontsize=8.5)
    fig.suptitle(f"V7 prototype diagnostics · {season} · no coordinates", color=TEXT, fontsize=12, fontweight="bold")
    fig.tight_layout()
    FIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG_PATH, dpi=130, facecolor=BG)
    plt.close(fig)


if __name__ == "__main__":
    sys.exit(main())
