"""
Injection-recovery completeness (A1) and false-positive (A2) benchmark for the ghost detector.

A2: run analyze_multiyear_tile unchanged on background tiles with nothing injected and report
    every surviving candidate as a false positive, normalised to FP / 100 km².
A1: inject rotated, multi-room buried foundations (outer wall + interior cross walls) into the
    same backgrounds with 0.5-1 px inter-year registration jitter, and measure how often the detector
    returns a candidate window that contains the injected structure.

Backgrounds:
  --mode synthetic  noisy rotated parcel grid with crop rotation, a mapped dirt road, an unmapped
                    drainage ditch and sometimes a centre-pivot field. No network, used by tests.
  --mode live       real tiles from TARGET_BBOX (CDSE 5-year stack + OSM mask), cached under
                    data/benchmark_cache/. Credentials come from the environment or a local .env.

Nothing here prints or plots coordinates: tiles are referred to by grid index only.
Usage: PYTHONPATH=. python -m benchmarks.injection_recovery --mode synthetic --save-fig
"""
import argparse
import math
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from rasterio.transform import Affine, from_bounds

from pipeline.ghost_math import analyze_multiyear_tile

DEFAULT_SIZES_M = (30, 50, 70, 100, 140)
DEFAULT_CONTRASTS = (0.04, 0.08, 0.12, 0.18, 0.25)
TILE_PX = 256
WINDOW_PX = 96  # analyze_multiyear_tile default window_size
CACHE_DIR = Path("data/benchmark_cache")
FIG_DIR = Path("journal/figures")

# Crop-mark response of the 20 m bands relative to NDVI (same ratios as the pipeline tests).
NDRE_RATIO = 0.9
NDMI_RATIO = 0.65


@dataclass
class BackgroundTile:
    label: str  # "synthetic-3" or "tile-12": never coordinates
    years: List[int]
    stack: np.ndarray  # (T, 7, H, W)
    transform: Affine
    infra_mask: Optional[np.ndarray] = None
    settlement_mask: Optional[np.ndarray] = None
    good: np.ndarray = field(init=False, repr=False)

    def __post_init__(self) -> None:
        ndvi = self.stack[:, 3]
        self.good = np.sum((ndvi > -1.0) & np.isfinite(ndvi), axis=0) >= 3


@dataclass
class FalsePositiveReport:
    n_tiles: int
    n_fp: int
    fp_per_100km2: float
    vetos: Dict[str, int]
    baseline_centers: List[List[Tuple[float, float]]]  # per tile, pixel (x, y) of each FP window


def fp_per_100km2(n_fp: int, n_tiles: int, tile_km: float) -> float:
    area_km2 = n_tiles * tile_km * tile_km
    return 100.0 * n_fp / area_km2 if area_km2 > 0 else 0.0


def _candidate_centers(cands, transform: Affine) -> List[Tuple[float, float]]:
    inverse = ~transform
    return [tuple(inverse @ (c.lon, c.lat)) for c in cands]


# ---------------------------------------------------------------------------------------------
# Backgrounds
# ---------------------------------------------------------------------------------------------

def synthetic_background(seed: int, n_years: int = 5, clutter: bool = True) -> BackgroundTile:
    """
    Rotated parcel grid with yearly crop rotation, field texture, a road, a ditch and a pivot.
    clutter=False gives a single field with texture and noise only: a control that measures the
    detector's own sensitivity, not a realistic Bor plain background.
    """
    rng = np.random.default_rng(seed)
    h = w = TILE_PX
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    theta = math.radians(rng.uniform(0.0, 180.0))
    u = xx * math.cos(theta) + yy * math.sin(theta)
    v = -xx * math.sin(theta) + yy * math.cos(theta)

    # Consolidated parcels of roughly 230-700 m x 160-470 m at 7.8 m/px.
    pu, pv = rng.uniform(30.0, 90.0), rng.uniform(20.0, 60.0)
    iu = np.floor((u + rng.uniform(0, pu)) / pu).astype(np.int64)
    iv = np.floor((v + rng.uniform(0, pv)) / pv).astype(np.int64)
    _, parcel = np.unique(iu * 100_003 + iv, return_inverse=True)
    parcel = parcel.reshape(h, w)
    n_parcels = int(parcel.max()) + 1

    # NDVI offsets of the rotation states: wheat, fallow, irrigated sugar beet/potato, late barley.
    crop_offsets = np.array([0.0, -0.20, 0.12, -0.08], dtype=np.float32)

    v_road = float(rng.uniform(v.min() + 40, v.max() - 40))
    u_ditch = float(rng.uniform(u.min() + 40, u.max() - 40))
    road = np.abs(v - v_road) < 0.8
    ditch = np.abs(u - u_ditch) < 0.7
    pivot = None
    if not clutter:
        parcel[:] = 0
        road[:] = False
        ditch[:] = False
    elif rng.random() < 0.4:
        cx, cy, r = rng.uniform(60, 196), rng.uniform(60, 196), rng.uniform(25, 45)
        pivot = (xx - cx) ** 2 + (yy - cy) ** 2 < r * r

    stack = np.zeros((n_years, 7, h, w), dtype=np.float32)
    for t in range(n_years):
        offset = crop_offsets[rng.integers(0, len(crop_offsets), n_parcels)][parcel]
        if pivot is not None and rng.random() < 0.7:
            offset = np.where(pivot, 0.15, offset)
        texture = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 6.0) * 0.06

        ndvi = 0.45 + offset + texture + rng.normal(0, 0.015, (h, w))
        ndre = 0.34 + 0.75 * offset + 0.8 * texture + rng.normal(0, 0.015, (h, w))
        ndmi = 0.14 + 0.5 * offset + 0.5 * texture + rng.normal(0, 0.015, (h, w))
        # Bare fallow is much brighter than green wheat in true colour, so parcel edges show in RGB.
        red = 0.12 - 0.45 * offset + rng.normal(0, 0.004, (h, w))
        green = 0.14 - 0.25 * offset + rng.normal(0, 0.004, (h, w))
        blue = 0.09 - 0.20 * offset + rng.normal(0, 0.004, (h, w))
        ndbi = -0.16 - 0.2 * offset + rng.normal(0, 0.01, (h, w))

        # Dirt road: persistent bare strip, visible in RGB. Ditch: persistently wetter, RGB-quiet.
        ndvi[road] -= 0.15
        ndre[road] -= 0.12
        for band in (red, green, blue):
            band[road] += 0.06
        ndvi[ditch] += 0.06
        ndmi[ditch] += 0.10

        stack[t] = np.stack([red, green, blue, ndvi, ndre, ndmi, ndbi]).astype(np.float32)

    # Only the road is in "OSM"; field ditches usually are not.
    infra = cv2.dilate(road.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0 if clutter else None
    transform = from_bounds(0.0, 0.0, 1.0, 1.0, w, h)  # placeholder frame: pixels only
    return BackgroundTile(f"synthetic-{seed}", list(range(2022, 2022 + n_years)), stack, transform, infra)


def _load_dotenv(path: str = ".env") -> None:
    """Minimal KEY=VALUE reader; existing environment variables win."""
    env_path = Path(path)
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if sep:
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


# Window used by the caches written before the season became a cache key.
LEGACY_SEASON = ("05-10", "07-10")


def load_live_backgrounds(
    n_tiles: int,
    tile_km: float,
    tile_indices: Optional[Sequence[int]] = None,
    refresh: bool = False,
    season: Optional[Tuple[str, str]] = None,
) -> List[BackgroundTile]:
    """Fetch (or load from cache) real TARGET_BBOX tiles with their 5-year stack and OSM masks."""
    from pipeline.cdse import SEASON_END, SEASON_START, CdseApiError, CdseAuth, fetch_multiyear_stack, target_years
    from pipeline.grid import generate_grid_tiles, parse_bbox
    from pipeline.osm import fetch_osm_ways, rasterize_infra, rasterize_settlement

    _load_dotenv()
    missing = [k for k in ("CDSE_CLIENT_ID", "CDSE_CLIENT_SECRET", "TARGET_BBOX") if not os.environ.get(k, "").strip()]
    if missing:
        raise SystemExit(f"Live mode needs {', '.join(missing)} in the environment or .env.")

    season = tuple(season or (SEASON_START, SEASON_END))
    tiles = generate_grid_tiles(parse_bbox(os.environ["TARGET_BBOX"]), tile_km=tile_km)
    if tile_indices:
        picked = [i for i in tile_indices if 0 <= i < len(tiles)]
    else:
        picked = sorted({int(round(i)) for i in np.linspace(0, len(tiles) - 1, n_tiles)})
    years = target_years(5)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    auth = None
    dirty = set()
    loaded: List[Tuple[int, Dict[str, np.ndarray]]] = []
    for idx in picked:
        tile = tiles[idx]
        cache = CACHE_DIR / f"tile_{idx:04d}.npz"
        data = None
        if cache.exists() and not refresh:
            with np.load(cache) as f:
                data = {k: f[k] for k in f.files}
            if "season" not in data:
                data["season"] = np.array(LEGACY_SEASON)
                dirty.add(idx)
            cached_season = tuple(str(v) for v in data.get("season", LEGACY_SEASON))
            # The index alone is ambiguous if TARGET_BBOX changed, so the cache stores its bbox.
            if np.allclose(data["bbox"], tile.bbox) and list(data["requested_years"]) == years \
                    and cached_season == season:
                print(f"Tile #{idx}: loaded from cache.")
            else:
                data = None
        if data is None:
            try:
                if auth is None:
                    auth = CdseAuth(os.environ["CDSE_CLIENT_ID"], os.environ["CDSE_CLIENT_SECRET"])
                got_years, stack, transform = fetch_multiyear_stack(auth, tile.bbox, years, size=TILE_PX, season=season)
            except CdseApiError as err:
                print(f"Tile #{idx}: CDSE failure ({err}); stopping live fetch.")
                break
            if transform is None or len(got_years) < 3:
                print(f"Tile #{idx}: too few clear seasons ({len(got_years)}), skipped.")
                continue
            data = {
                "bbox": np.array(tile.bbox),
                "requested_years": np.array(years),
                "season": np.array(season),
                "years": np.array(got_years),
                "stack": stack,
                "transform": np.array(tuple(transform)[:6]),
                "osm_ok": np.array(False),
            }
            dirty.add(idx)
            print(f"Tile #{idx}: fetched {len(got_years)} seasons.")
        loaded.append((idx, data))

    # One Overpass request for every tile still missing its OSM masks (old caches lack settlements).
    need = [(idx, d) for idx, d in loaded if not (bool(d["osm_ok"]) and "settlement_mask" in d)]
    if need:
        ways, status = fetch_osm_ways([tiles[idx].bbox for idx, _ in need])
        if ways is None:
            print(f"OSM masks unavailable for {len(need)} tiles ({status}); benchmarking without them.")
        else:
            for idx, d in need:
                tf, shape = Affine(*d["transform"]), d["stack"].shape[-2:]
                d.update(infra_mask=rasterize_infra(ways, tf, shape),
                         settlement_mask=rasterize_settlement(ways, tf, shape), osm_ok=np.array(True))
                dirty.add(idx)
    for idx, d in loaded:
        if idx in dirty:
            np.savez_compressed(CACHE_DIR / f"tile_{idx:04d}.npz", **d)

    out: List[BackgroundTile] = []
    for idx, d in loaded:
        osm_ok = bool(d["osm_ok"]) and "settlement_mask" in d
        out.append(BackgroundTile(
            f"tile-{idx}", [int(y) for y in d["years"]], d["stack"], Affine(*d["transform"]),
            d["infra_mask"] if osm_ok else None, d["settlement_mask"] if osm_ok else None,
        ))
    return out


# ---------------------------------------------------------------------------------------------
# A2: false positives on untouched backgrounds
# ---------------------------------------------------------------------------------------------

def run_false_positive(backgrounds: Sequence[BackgroundTile], tile_km: float) -> FalsePositiveReport:
    vetos: Dict[str, int] = {}
    centers: List[List[Tuple[float, float]]] = []
    n_fp = 0
    for i, bg in enumerate(backgrounds):
        cands, _, tile_vetos = analyze_multiyear_tile(i, bg.years, bg.stack, bg.transform,
                                                      infra_mask=bg.infra_mask, settlement_mask=bg.settlement_mask)
        n_fp += len(cands)
        centers.append(_candidate_centers(cands, bg.transform))
        for k, v in tile_vetos.items():
            vetos[k] = vetos.get(k, 0) + v
    return FalsePositiveReport(len(backgrounds), n_fp, fp_per_100km2(n_fp, len(backgrounds), tile_km), vetos, centers)


# ---------------------------------------------------------------------------------------------
# A1: injection and recovery
# ---------------------------------------------------------------------------------------------

def structure_coverage(
    shape: Tuple[int, int],
    center: Tuple[float, float],
    size_px: float,
    angle_deg: float,
    wall_px: float,
    upsample: int = 4,
) -> np.ndarray:
    """
    Fractional pixel coverage (0..1) of a square foundation with interior cross walls (four rooms),
    drawn on a 4x grid and area-averaged so sub-pixel jitter and thin walls stay physical.
    """
    h, w = shape
    canvas = np.zeros((h * upsample, w * upsample), np.uint8)
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)
    half = size_px / 2.0

    def to_canvas(pu: float, pv: float) -> Tuple[int, int]:
        x = center[0] + pu * ca - pv * sa
        y = center[1] + pu * sa + pv * ca
        return int(round((x + 0.5) * upsample - 0.5)), int(round((y + 0.5) * upsample - 0.5))

    walls = [
        ((-half, -half), (half, -half)), ((half, -half), (half, half)),
        ((half, half), (-half, half)), ((-half, half), (-half, -half)),
        ((0.0, -half), (0.0, half)), ((-half, 0.0), (half, 0.0)),
    ]
    thickness = max(1, int(round(wall_px * upsample)))
    for p1, p2 in walls:
        cv2.line(canvas, to_canvas(*p1), to_canvas(*p2), 1, thickness, cv2.LINE_8)
    return cv2.resize(canvas.astype(np.float32), (w, h), interpolation=cv2.INTER_AREA)


def inject_structure(
    stack: np.ndarray,
    rng: np.random.Generator,
    center: Tuple[float, float],
    size_px: float,
    contrast: float,
    active_years: int,
) -> np.ndarray:
    """Return a copy of stack with a buried foundation (NDVI drop of `contrast`) in active years."""
    out = stack.copy()
    t_count, _, h, w = stack.shape
    angle = rng.uniform(0.0, 180.0)
    wall_px = rng.uniform(1.0, 2.0)
    for t in rng.choice(t_count, size=min(active_years, t_count), replace=False):
        r, phi = rng.uniform(0.5, 1.0), rng.uniform(0.0, 2 * math.pi)
        jittered = (center[0] + r * math.cos(phi), center[1] + r * math.sin(phi))
        cov = structure_coverage((h, w), jittered, size_px, angle, wall_px)
        cov20 = cv2.GaussianBlur(cov, (0, 0), 0.85)  # 20 m bands are resampled onto the 10 m grid
        out[t, 3] -= contrast * cov
        out[t, 4] -= NDRE_RATIO * contrast * cov20
        out[t, 5] -= NDMI_RATIO * contrast * cov20
    return out


def _pick_center(
    rng: np.random.Generator,
    bg: BackgroundTile,
    exclude: Sequence[Tuple[float, float]],
    size_px: float,
) -> Optional[Tuple[float, float]]:
    """Random site fully inside valid pixels and outside every baseline FP window."""
    h, w = bg.good.shape
    margin = int(math.ceil(0.75 * size_px)) + 8
    reach = WINDOW_PX / 2.0 + size_px / 2.0
    for _ in range(100):
        cx, cy = rng.uniform(margin, w - margin), rng.uniform(margin, h - margin)
        if any(abs(cx - ex) < reach and abs(cy - ey) < reach for ex, ey in exclude):
            continue
        r = int(math.ceil(0.75 * size_px))
        box = bg.good[int(cy) - r : int(cy) + r + 1, int(cx) - r : int(cx) + r + 1]
        if box.size and float(np.mean(box)) >= 0.95:
            return cx, cy
    return None


def _recovered(cand_centers: Sequence[Tuple[float, float]], center: Tuple[float, float]) -> bool:
    half = WINDOW_PX / 2.0
    return any(abs(cx - center[0]) <= half and abs(cy - center[1]) <= half for cx, cy in cand_centers)


def run_completeness(
    backgrounds: Sequence[BackgroundTile],
    fp_report: FalsePositiveReport,
    sizes_m: Sequence[float],
    contrasts: Sequence[float],
    trials: int,
    active_years: int,
    tile_km: float,
    seed: int = 0,
    verbose: bool = False,
) -> Tuple[np.ndarray, np.ndarray]:
    """Return (recovery fraction, trial count), both shaped (len(sizes_m), len(contrasts))."""
    px_m = tile_km * 1000.0 / TILE_PX
    recovery = np.zeros((len(sizes_m), len(contrasts)))
    counts = np.zeros((len(sizes_m), len(contrasts)), dtype=int)
    n_bg = len(backgrounds)
    for i, size_m in enumerate(sizes_m):
        size_px = size_m / px_m
        for j, contrast in enumerate(contrasts):
            hits = 0
            for t in range(trials):
                rng = np.random.default_rng([seed, i, j, t])
                for k in range(n_bg):
                    b = (t + k) % n_bg
                    center = _pick_center(rng, backgrounds[b], fp_report.baseline_centers[b], size_px)
                    if center is not None:
                        break
                if center is None:
                    continue
                bg = backgrounds[b]
                stack = inject_structure(bg.stack, rng, center, size_px, contrast, active_years)
                cands, _, _ = analyze_multiyear_tile(b, bg.years, stack, bg.transform,
                                                     infra_mask=bg.infra_mask, settlement_mask=bg.settlement_mask)
                counts[i, j] += 1
                hits += _recovered(_candidate_centers(cands, bg.transform), center)
            recovery[i, j] = hits / counts[i, j] if counts[i, j] else np.nan
        if verbose:
            print(f"  size {size_m:>4.0f} m done")
    return recovery, counts


# ---------------------------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------------------------

def format_table(recovery: np.ndarray, counts: np.ndarray, sizes_m: Sequence[float], contrasts: Sequence[float]) -> str:
    header = "size \\ dNDVI | " + " | ".join(f"{c:>6.2f}" for c in contrasts)
    rule = "-" * len(header)
    rows = [header, rule]
    for i, size_m in enumerate(sizes_m):
        cells = ["   n/a" if np.isnan(r) else f"{100 * r:>5.0f}%" for r in recovery[i]]
        rows.append(f"{size_m:>9.0f} m  | " + " | ".join(cells))
    rows.append(rule)
    rows.append(f"trials per cell: {int(counts.min())}-{int(counts.max())}")
    return "\n".join(rows)


def save_figure(
    recovery: np.ndarray,
    sizes_m: Sequence[float],
    contrasts: Sequence[float],
    subtitle: str,
    out_path: Path,
    version: str = "V6",
) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from tools.plot_journal import BG, MUTED, PANEL, TEXT

    fig, ax = plt.subplots(figsize=(8.2, 6.0), facecolor=BG)
    ax.set_facecolor(PANEL)
    im = ax.imshow(100 * recovery, origin="lower", cmap="magma", vmin=0, vmax=100, aspect="auto")
    for i in range(len(sizes_m)):
        for j in range(len(contrasts)):
            val = recovery[i, j]
            label = "n/a" if np.isnan(val) else f"{100 * val:.0f}%"
            ax.text(j, i, label, ha="center", va="center", fontsize=10, fontweight="bold",
                    color="#0f1218" if (not np.isnan(val) and val > 0.6) else TEXT)
    ax.set_xticks(range(len(contrasts)), [f"{c:.2f}" for c in contrasts])
    ax.set_yticks(range(len(sizes_m)), [f"{s:.0f}" for s in sizes_m])
    ax.set_xlabel("Injected crop-mark contrast (ΔNDVI)", color=TEXT, fontsize=10)
    ax.set_ylabel("Structure size [m]", color=TEXT, fontsize=10)
    ax.tick_params(colors=MUTED, labelsize=9)
    for spine in ax.spines.values():
        spine.set_color("#2a3242")
    cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.03)
    cbar.set_label(f"{version} recovery probability (%)", color=TEXT, fontsize=9.5)
    cbar.ax.tick_params(colors=MUTED, labelsize=8.5)
    cbar.outline.set_edgecolor("#2a3242")
    fig.suptitle(f"Subsurface Ghost Hunter — {version} Injection-Recovery Completeness",
                 color=TEXT, fontsize=12.5, fontweight="bold", y=0.97)
    ax.set_title(subtitle, color=MUTED, fontsize=8.8, pad=10)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=180, facecolor=BG)
    plt.close(fig)
    return out_path


def _floats(raw: str) -> List[float]:
    return [float(x) for x in raw.split(",") if x.strip()]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--mode", choices=("synthetic", "live"), default="synthetic")
    parser.add_argument("--tiles", type=int, default=8, help="number of background tiles (default 8)")
    parser.add_argument("--tile-indices", default="", help="live mode: explicit grid indices, e.g. 3,7,12")
    parser.add_argument("--trials", type=int, default=8, help="injections per (size, contrast) cell")
    parser.add_argument("--active-years", type=int, default=4, help="years (of 5) showing the crop-mark")
    parser.add_argument("--sizes", default=",".join(str(s) for s in DEFAULT_SIZES_M))
    parser.add_argument("--contrasts", default=",".join(str(c) for c in DEFAULT_CONTRASTS))
    parser.add_argument("--tile-km", type=float, default=2.0)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--background", choices=("parcels", "field"), default="parcels",
                        help="synthetic mode: realistic parcel clutter, or a single-field control")
    parser.add_argument("--refresh-cache", action="store_true")
    parser.add_argument("--season", default="", help="live mode: MM-DD:MM-DD window, default pipeline.cdse")
    parser.add_argument("--save-fig", action="store_true")
    parser.add_argument("--version", default="V6", help="detector version shown on the figure")
    parser.add_argument("--fig-path", default="",
                        help="default journal/figures/<version>_injection_recovery_<mode>.png")
    args = parser.parse_args(argv)

    sizes, contrasts = _floats(args.sizes), _floats(args.contrasts)
    if args.mode == "synthetic":
        clutter = args.background == "parcels"
        backgrounds = [synthetic_background(args.seed * 1000 + i, clutter=clutter) for i in range(args.tiles)]
    else:
        indices = [int(x) for x in args.tile_indices.split(",") if x.strip()]
        season = tuple(args.season.split(":")) if args.season else None
        backgrounds = load_live_backgrounds(args.tiles, args.tile_km, indices or None, args.refresh_cache, season)
    if not backgrounds:
        print("No background tiles available.", file=sys.stderr)
        return 1

    mode_label = args.mode if args.mode == "live" else f"synthetic {args.background}"
    fp = run_false_positive(backgrounds, args.tile_km)
    print(f"\nA2 false positives ({mode_label}, {fp.n_tiles} tiles, {fp.n_tiles * args.tile_km ** 2:.0f} km²):")
    print(f"  candidates on untouched tiles: {fp.n_fp}  ->  FP / 100 km² = {fp.fp_per_100km2:.1f}")
    print(f"  veto distribution: {dict(sorted(fp.vetos.items(), key=lambda kv: -kv[1]))}")
    print("  note: the detector keeps at most 2 candidates per tile, so FP / 100 km² is capped at "
          f"{fp_per_100km2(2, 1, args.tile_km):.0f}.")

    print(f"\nA1 injection-recovery (crop-mark active {args.active_years}/5 years, {args.trials} trials per cell):")
    recovery, counts = run_completeness(backgrounds, fp, sizes, contrasts, args.trials,
                                        args.active_years, args.tile_km, args.seed, verbose=True)
    print(format_table(recovery, counts, sizes, contrasts))

    # Control: the same injection procedure with zero contrast. Any "recovery" here is a background
    # candidate that happens to land on the injection site, i.e. the chance-credit floor.
    null, _ = run_completeness(backgrounds, fp, sizes, [0.0], args.trials, args.active_years,
                               args.tile_km, args.seed + 7919)
    null_rate = float(np.nanmean(null))
    print(f"chance-credit floor (dNDVI = 0): {100 * null_rate:.0f}%")

    if args.save_fig:
        subtitle = (f"Background: {mode_label} ({fp.n_tiles} tiles) · FP / 100 km² = {fp.fp_per_100km2:.1f} · "
                    f"active {args.active_years}/5 yrs · {args.trials} trials/cell · "
                    f"chance floor {100 * null_rate:.0f}% · jitter 0.5-1 px")
        fig_path = Path(args.fig_path) if args.fig_path else \
            FIG_DIR / f"{args.version.lower()}_injection_recovery_{args.mode}.png"
        print(f"\nSaved figure: {save_figure(recovery, sizes, contrasts, subtitle, fig_path, args.version)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
