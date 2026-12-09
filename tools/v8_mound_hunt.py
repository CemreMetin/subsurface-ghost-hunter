"""
V8 mound hunt: GLO-30 DEM first, open inventory second, 5-year Sentinel-2 vetos last.

  --stage dem   0 PU. DEM plain-mound finder + inventory match; reports how many known sites the
                DEM re-finds blind (positive control) and how many candidates are UNLISTED.
  --stage full  Also pulls a 5-year 06-08..07-12 ORBIT-median stack for each UNLISTED candidate
                (cached under data/v8_hunt/s2_cache, so a re-run costs 0 PU) and runs the vetos.

Every output goes to the gitignored data/v8_hunt/. Coordinates are stored only encrypted with
COORD_SECRET and printed only with --show-local.
Usage: python -m tools.v8_mound_hunt --stage dem [--bbox min_lon,min_lat,max_lon,max_lat] [--show-local]
"""
import argparse
import csv
import os
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from unittest import mock

import numpy as np
from rasterio.transform import from_bounds

from benchmarks.a3_real_sites import (
    B,
    EVALSCRIPT_RAW,
    TILE_KM,
    TILE_PX,
    PuMeter,
    _ratio,
    contrast_summary,
    metric_maps,
    site_bbox,
)
from benchmarks.injection_recovery import _load_dotenv
from core.crypto import coord_hash, encrypt_coords, require_secret
from pipeline.dem import CORE_M, RING_M, DemError, find_plain_mounds
from pipeline.grid import parse_bbox
from pipeline.inventory import fetch_inventory, match_inventory, unlisted_status
from pipeline.worldcover import landcover_fractions

OUT_DIR = Path("data/v8_hunt")
PX_M = TILE_KM * 1000.0 / TILE_PX
YEARS_N = 5

# Veto thresholds, calibrated (V8.1) on 7 real mounds, 2 basalt hills and the 6 live false positives
# of the first V8 run (factory roof, pylon, tree-lined canal, road bump) in the Nigde plain.
INVENTORY_RADIUS_M = 450.0
WC_BUILT_FRAC = 0.15         # WorldCover class 50 share of the 120 m core
WC_TREE_FRAC = 0.20          # class 10
WC_WATER_FRAC = 0.25         # classes 80, 90
TOWER_RADIUS_M = 150.0       # OSM power=tower
BUILT_CORE_FRAC = 0.10       # OSM buildings / settlement landuse covering the core
BUILT_NDBI = 0.05
BUILT_BRIGHTNESS = 0.21      # core median of mean(B02, B03, B04)
INFRA_CORE_FRAC = 0.05       # OSM main road crossing the core
QUARRY_RADIUS_M = 300.0
VOLCANO_RADIUS_M = 1500.0    # satellite basalt knolls sit up to ~700 m from the mapped volcano
TREE_NDMI_Z = 0.5
TREE_BSI_Z = -0.5
PEAK_RADIUS_M = 150.0        # reported only: a named OSM peak may itself be a mound
VOLC_HEIGHT_M = 22.0
VOLC_VIS_Z = -1.5
VOLC_SLOPE_DEG = 15.0
VOLC_TCB_Z = -2.0
VOLC_TCW_Z = 0.5
MIN_PERSISTENCE = 0.6
MAIN_ROADS = {"motorway", "trunk", "primary", "motorway_link", "trunk_link", "primary_link"}

CSV_FIELDS = [
    "hash_id", "encrypted_coords", "height_m", "plain_sd_m", "prominence_z", "max_slope_deg",
    "dome_px", "elongation", "fill_ratio", "wc_built", "wc_tree", "wc_rural",
    "inventory_name", "inventory_source", "inventory_dist_m", "kulturenvanteri_id", "osm_peak",
    "years", "ndmi_z", "ndmi_net", "bsi_z", "bsi_net", "vis_z", "ndbi_core", "bright_core", "tcb_z", "tcw_z",
    "persistence", "settlement_frac", "infra_frac", "status",
]


# ---------------------------------------------------------------------------------------------
# Spectral maths (pure)
# ---------------------------------------------------------------------------------------------

def core_ring_masks(shape: Tuple[int, int] = (TILE_PX, TILE_PX)) -> Tuple[np.ndarray, np.ndarray]:
    """Same geometry as the DEM finder: core r <= 120 m, plain ring 240-480 m around the tile centre."""
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - (w - 1) / 2.0, yy - (h - 1) / 2.0) * PX_M
    return r <= CORE_M, (r >= RING_M[0]) & (r <= RING_M[1])


def spectral_maps(raw: np.ndarray, bands: int) -> Dict[str, np.ndarray]:
    """
    raw: (T, bands, H, W) with NaN where no clear sample. Returns {NDMI, BSI, NDBI, VIS[, TCB, TCW]}.
    The 7-band stack has no B08/B11, so they are rebuilt from R and the NDVI/NDMI medians; each
    per-band median can come from a different date, so 7-band BSI is an approximation.
    """
    if bands == 12:
        out = {k: v for k, v in metric_maps(raw).items() if k in ("NDMI", "BSI", "TCB", "TCW")}
        b = {k: raw[:, B[k]] for k in ("B02", "B03", "B04", "B08", "B11")}
    else:
        r, g, bl, ndvi, _ndre, ndmi, _ndbi = (raw[:, i] for i in range(7))
        with np.errstate(all="ignore"):
            b08 = r * (1 + ndvi) / (1 - ndvi)
            b11 = b08 * (1 - ndmi) / (1 + ndmi)
        b = {"B02": bl, "B03": g, "B04": r, "B08": b08, "B11": b11}
        out = {"NDMI": ndmi, "BSI": _ratio(b["B11"] + b["B04"], b["B08"] + b["B02"])}
    out["NDBI"] = _ratio(b["B11"], b["B08"])
    out["VIS"] = (b["B02"] + b["B03"] + b["B04"]) / 3.0
    valid = np.all(np.isfinite(raw), axis=1)
    return {k: np.where(valid, v, np.nan).astype(np.float32) for k, v in out.items()}


def yearly_zmaps(cube: np.ndarray, ring: np.ndarray) -> np.ndarray:
    """(T, H, W) -> per-year (x - ring median) / (1.4826 MAD ring)."""
    out = np.full(cube.shape, np.nan, np.float32)
    for t in range(cube.shape[0]):
        ref = cube[t][ring & np.isfinite(cube[t])]
        if ref.size < 10:
            continue
        med = np.median(ref)
        mad = 1.4826 * np.median(np.abs(ref - med))
        if mad > 0:
            out[t] = (cube[t] - med) / mad
    return out


def spectral_metrics(raw: np.ndarray, bands: int, settlement: Optional[np.ndarray] = None,
                     main_roads: Optional[np.ndarray] = None) -> Tuple[Dict, Dict[str, np.ndarray]]:
    """5-year core/ring metrics for one candidate tile, plus the maps the gallery and triage show."""
    maps = spectral_maps(raw, bands)
    core, ring = core_ring_masks(raw.shape[-2:])
    excl = np.zeros_like(core)
    for m in (settlement, main_roads):
        if m is not None:
            excl |= m
    ring_ok = ring & ~excl
    summ = contrast_summary(maps, core, ring_ok)
    with np.errstate(all="ignore"):
        ndbi_core = float(np.nanmedian(maps["NDBI"][:, core]))
        bright_core = float(np.nanmedian(maps["VIS"][:, core]))
    m = dict(
        years=int(raw.shape[0]),
        ndmi_z=summ["NDMI"]["z"], ndmi_net=summ["NDMI"]["z_net"],
        bsi_z=summ["BSI"]["z"], bsi_net=summ["BSI"]["z_net"],
        vis_z=summ["VIS"]["z"], ndbi_core=ndbi_core, bright_core=bright_core,
        tcb_z=summ["TCB"]["z"] if "TCB" in summ else float("nan"),
        tcw_z=summ["TCW"]["z"] if "TCW" in summ else float("nan"),
        settlement_frac=float(settlement[core].mean()) if settlement is not None else 0.0,
        infra_frac=float(main_roads[core].mean()) if main_roads is not None else 0.0,
        yearly_ndmi_z=summ["NDMI"]["yearly_z"],
    )
    # Persistent if either NDMI or BSI keeps its sign; a mound needs only one stable signal.
    nets = [v for v in (m["ndmi_net"], m["bsi_net"]) if np.isfinite(v)]
    m["persistence"] = max(nets) if nets else 0.0
    ndmi_y, bsi_y = yearly_zmaps(maps["NDMI"], ring_ok), yearly_zmaps(maps["BSI"], ring_ok)
    with np.errstate(all="ignore"):
        rgb = np.nanmedian(np.stack(_rgb(raw, bands), axis=-1), axis=0)
        views = dict(
            rgb=np.clip(np.power(np.clip(np.nan_to_num(rgb) * 3.2, 0, 1), 1 / 1.25), 0, 1).astype(np.float32),
            ndmi=np.nanmedian(ndmi_y, axis=0), bsi=np.nanmedian(bsi_y, axis=0),
            persistence=np.nanmean(np.abs(ndmi_y) > 0.5, axis=0).astype(np.float32),
        )
    return m, views


def _rgb(raw: np.ndarray, bands: int) -> List[np.ndarray]:
    if bands == 12:
        return [raw[:, B[k]] for k in ("B04", "B03", "B02")]
    return [raw[:, 0], raw[:, 1], raw[:, 2]]


def zero_pu_vetos(m: Dict) -> Optional[str]:
    """Vetos that need no Sentinel-2: inventory, WorldCover, OSM points and DEM height. None = clean."""
    if m.get("inventory"):
        return "KNOWN_INVENTORY"
    if (m.get("wc_built") or 0.0) >= WC_BUILT_FRAC:  # None when WorldCover was down: no veto, as for NaN
        return "BUILT_WC"
    if (m.get("wc_tree") or 0.0) >= WC_TREE_FRAC:
        return "TREE_WC"
    if (m.get("wc_water") or 0.0) >= WC_WATER_FRAC:
        return "WATER_WC"
    if m.get("quarry"):
        return "QUARRY"
    if m.get("tower"):
        return "OSM_INFRA"
    if m["height_m"] > VOLC_HEIGHT_M or m.get("volcano"):
        return "VOLCANIC_ROCK"
    return None


def run_mound_vetos(m: Dict, bands12: bool = False) -> Tuple[bool, str]:
    """First veto that fires, in funnel order (0-PU ones first), or (True, "PASSED")."""
    veto = zero_pu_vetos(m)
    if veto:
        return False, veto
    if m.get("settlement_frac", 0.0) > BUILT_CORE_FRAC or (
        m.get("ndbi_core", -1.0) > BUILT_NDBI and m.get("bright_core", 0.0) > BUILT_BRIGHTNESS
    ):
        return False, "BUILT_UP"
    if m.get("infra_frac", 0.0) > INFRA_CORE_FRAC:
        return False, "OSM_INFRA"
    tc_rock = bands12 and m.get("tcb_z", 0.0) < VOLC_TCB_Z and m.get("tcw_z", 0.0) > VOLC_TCW_Z
    if tc_rock or (m.get("vis_z", 0.0) < VOLC_VIS_Z and m["max_slope_deg"] > VOLC_SLOPE_DEG):
        return False, "VOLCANIC_ROCK"
    ndmi_z, bsi_z = m.get("ndmi_z", float("nan")), m.get("bsi_z", float("nan"))
    if ndmi_z > TREE_NDMI_Z and bsi_z < TREE_BSI_Z:
        return False, "TREE_CANOPY"
    # Every validated mound has a drier, barer core than its plain; canal banks and green edges do not.
    if not (ndmi_z < 0 and bsi_z > 0):
        return False, "NOT_DRY_CORE"
    if m.get("persistence", 0.0) < MIN_PERSISTENCE:
        return False, "EPHEMERAL"
    return True, "PASSED"


# ---------------------------------------------------------------------------------------------
# Sentinel-2 fetch with a local cache
# ---------------------------------------------------------------------------------------------

def s2_cache_path(hash_id: str, bands: int, out_dir: Path = OUT_DIR) -> Path:
    return out_dir / "s2_cache" / f"{hash_id}_{bands}b.npz"


def load_s2(hash_id: str, bands: int, out_dir: Path = OUT_DIR) -> Optional[Tuple[np.ndarray, List[int]]]:
    path = s2_cache_path(hash_id, bands, out_dir)
    if not path.exists():
        return None
    with np.load(path) as f:
        return f["raw"].astype(np.float32), [int(y) for y in f["years"]]


def fetch_s2(auth, m: Dict, bands: int, out_dir: Path = OUT_DIR) -> bool:
    """5-year ORBIT-median stack around one candidate, cached as float16 with NaN for no data."""
    from pipeline import cdse

    bbox = site_bbox(m["lat"], m["lon"])
    years = cdse.target_years(YEARS_N)
    script = EVALSCRIPT_RAW if bands == 12 else cdse.EVALSCRIPT_7BAND
    with mock.patch.object(cdse, "EVALSCRIPT_7BAND", script):
        got_years, stack, transform = cdse.fetch_multiyear_stack(auth, bbox, years, size=TILE_PX)
    if transform is None or len(got_years) < 3:
        return False
    invalid = np.any(stack <= -9998, axis=1, keepdims=True)
    stack = np.where(invalid, np.nan, stack).astype(np.float16)
    path = s2_cache_path(m["hash_id"], bands, out_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, raw=stack, years=np.array(got_years))
    return True


def osm_masks(ways: Optional[List[Dict]], m: Dict) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    from pipeline.osm import rasterize_infra, rasterize_settlement

    if ways is None:
        return None, None
    tf = from_bounds(*site_bbox(m["lat"], m["lon"]), TILE_PX, TILE_PX)
    roads = [w for w in ways if (w.get("tags") or {}).get("highway") in MAIN_ROADS]
    shape = (TILE_PX, TILE_PX)
    return rasterize_settlement(ways, tf, shape), rasterize_infra(roads, tf, shape)


# ---------------------------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------------------------

def _fmt(v) -> str:
    if isinstance(v, float):
        return "" if not np.isfinite(v) else f"{v:.3f}"
    return "" if v is None else str(v)


def write_report(mounds: Sequence[Dict], out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        w.writeheader()
        for m in mounds:
            inv = m.get("inventory") or {}
            row = {k: _fmt(m.get(k)) for k in CSV_FIELDS}
            row.update(inventory_name=inv.get("name", ""), inventory_source=inv.get("source", ""),
                       inventory_dist_m=_fmt(inv.get("dist_m")), kulturenvanteri_id=inv.get("kulturenvanteri_id", ""),
                       osm_peak=(m.get("peak") or {}).get("name", ""))
            w.writerow(row)
    return out


def write_batch(mounds: Sequence[Dict], out: Path) -> Optional[Path]:
    """triage.py-compatible npz of the candidates that passed every veto (V6 keys + mound extras)."""
    if not mounds:
        return None
    n = len(mounds)
    years = np.zeros((n, YEARS_N), np.int32)
    profiles = np.full((n, YEARS_N), np.nan, np.float32)
    for i, m in enumerate(mounds):
        k = min(len(m["got_years"]), YEARS_N)
        years[i, :k] = m["got_years"][:k]
        profiles[i, :k] = np.abs(np.asarray(m["yearly_ndmi_z"][:k], np.float32))
    v = [m["views"] for m in mounds]
    # scalars keep the V6 column order: [ghost_index, persistence, rgb_vis, ndbi, lines, ortho, parallel, tile]
    scalars = np.array([[m["prominence_z"], m["persistence"], 0.0, m["ndbi_core"], 0, 0, 0, i]
                        for i, m in enumerate(mounds)], np.float32)
    mound_scalars = np.array([[m["height_m"], m["plain_sd_m"], m["prominence_z"], m["max_slope_deg"],
                               m["ndmi_z"], m["bsi_z"], m["persistence"], m["vis_z"]] for m in mounds], np.float32)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        out,
        hash_ids=np.array([m["hash_id"] for m in mounds]),
        encrypted_coords=np.array([m["encrypted_coords"] for m in mounds]),
        rgb_patches=np.stack([x["rgb"] for x in v]),
        cropmark_patches=np.stack([x["bsi"] for x in v]).astype(np.float32),
        ndmi_patches=np.stack([x["ndmi"] for x in v]).astype(np.float32),
        persistence_patches=np.stack([x["persistence"] for x in v]),
        edge_overlays=np.zeros((n, TILE_PX, TILE_PX), np.uint8),
        yearly_profiles=profiles,
        years=years,
        scalars=scalars,
        dem_patches=np.stack([m["dem_patch"] for m in mounds]).astype(np.float32),
        mound_scalars=mound_scalars,
        candidate_mode=np.array("mound"),
    )
    return out


def save_gallery(mounds: Sequence[Dict], out: Path) -> Optional[Path]:
    """Dark-mode diagnostic gallery; titles carry hash IDs and metrics, never coordinates."""
    if not mounds:
        return None
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from tools.plot_journal import BG, PANEL, TEXT

    fig, axes = plt.subplots(len(mounds), 4, figsize=(13, 3.3 * len(mounds)), facecolor=BG, squeeze=False)
    for r, m in enumerate(mounds):
        v = m["views"]
        panels = [
            (v["rgb"], dict(), f"{m['hash_id'][:8]} · {m['status']}"),
            (v["ndmi"], dict(cmap="BrBG", vmin=-3, vmax=3), f"5-yr NDMI ring z {m['ndmi_z']:+.2f} [{m['ndmi_net']:.1f}]"),
            (v["bsi"], dict(cmap="RdBu_r", vmin=-3, vmax=3), f"5-yr BSI ring z {m['bsi_z']:+.2f} [{m['bsi_net']:.1f}]"),
            (m["dem_patch"], dict(cmap="terrain", vmin=-3, vmax=max(6.0, m["height_m"])),
             f"30m DEM h={m['height_m']:.1f}m sd={m['plain_sd_m']:.1f}m pers={m['persistence']:.1f}"),
        ]
        for ax, (img, kw, title) in zip(axes[r], panels):
            ax.imshow(img, **kw)
            ax.set_title(title, color=TEXT, fontsize=8.5)
            ax.set_facecolor(PANEL)
            ax.set_xticks([])
            ax.set_yticks([])
    fig.suptitle("V8 plain-mound candidates: RGB, 5-year NDMI / BSI core-ring z, GLO-30 local relief",
                 color=TEXT, fontsize=12, fontweight="bold")
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=110, facecolor=BG)
    plt.close(fig)
    return out


# ---------------------------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------------------------

def run_full(mounds: List[Dict], args, out_dir: Path) -> None:
    from pipeline.cdse import CdseApiError, CdseAuth
    from pipeline.osm import fetch_osm_ways

    unlisted = [m for m in mounds if m["status"] == "UNLISTED"]  # clean after the 0-PU vetos
    todo, skipped = unlisted[: args.max_s2], unlisted[args.max_s2 :]
    for m in skipped:
        m["status"] = "NOT_CHECKED"

    missing = [m for m in todo if not s2_cache_path(m["hash_id"], args.bands, out_dir).exists()]
    print(f"Sentinel-2: {len(todo)} UNLISTED to check, {len(todo) - len(missing)} cached, {len(missing)} to fetch "
          f"({args.bands} bands, budget {args.max_pu:.0f} PU).")
    if missing:
        auth = CdseAuth(os.environ["CDSE_CLIENT_ID"], os.environ["CDSE_CLIENT_SECRET"])
        with PuMeter() as meter:
            for i, m in enumerate(missing, 1):
                if meter.pu >= args.max_pu:
                    print(f"PU budget reached ({meter.pu:.0f} >= {args.max_pu:.0f}); stopping fetch.")
                    break
                pu0 = meter.pu
                try:
                    ok = fetch_s2(auth, m, args.bands, out_dir)
                except CdseApiError as err:
                    print(f"{m['hash_id']}: CDSE failure ({err}); stopping fetch.")
                    break
                print(f"[{i}/{len(missing)}] {m['hash_id']}: {meter.pu - pu0:.1f} PU{'' if ok else ' (too few clear years)'}")
        print(f"CDSE: {meter.requests} requests, {meter.pu:.1f} PU this run.")

    ways, osm_status = fetch_osm_ways([site_bbox(m["lat"], m["lon"]) for m in todo]) if todo else ([], "ok")
    if ways is None:
        print(f"OSM masks unavailable ({osm_status}); BUILT_UP / OSM_INFRA use spectra only.")
    for m in todo:
        cached = load_s2(m["hash_id"], args.bands, out_dir)
        if cached is None:
            m["status"] = "NO_S2_DATA"
            continue
        raw, m["got_years"] = cached
        settlement, roads = osm_masks(ways, m)
        metrics, m["views"] = spectral_metrics(raw, args.bands, settlement, roads)
        m.update(metrics)
        m["status"] = run_mound_vetos(m, bands12=args.bands == 12)[1]

    checked = [m for m in todo if "views" in m]
    passed = [m for m in checked if m["status"] == "PASSED"]
    counts: Dict[str, int] = {}
    for m in mounds:
        counts[m["status"]] = counts.get(m["status"], 0) + 1
    print("Funnel: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    batch = write_batch(passed, out_dir / "v8_mounds_batch.npz")
    gallery = save_gallery(checked, out_dir / "v8_mounds_gallery.png")
    print(f"Triage batch: {batch or 'none (no candidate passed)'}")
    print(f"Gallery: {gallery or 'none'}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="V8 DEM-first mound hunt")
    p.add_argument("--stage", choices=("dem", "full"), default="dem")
    p.add_argument("--bbox", default="", help="min_lon,min_lat,max_lon,max_lat (default: TARGET_BBOX from .env)")
    p.add_argument("--top-n", type=int, default=60)
    p.add_argument("--min-height", type=float, default=3.5)
    p.add_argument("--max-height", type=float, default=25.0)
    p.add_argument("--max-plain-sd", type=float, default=3.0)
    p.add_argument("--max-slope", type=float, default=18.5)
    p.add_argument("--min-dome-px", type=int, default=6)
    p.add_argument("--max-elongation", type=float, default=2.5)
    p.add_argument("--max-s2", type=int, default=25, help="UNLISTED candidates sent to Sentinel-2")
    p.add_argument("--max-pu", type=float, default=1500.0, help="stop fetching once this many PU are spent")
    p.add_argument("--bands", type=int, choices=(7, 12), default=7)
    p.add_argument("--show-local", action="store_true", help="print decrypted coordinates in this terminal")
    p.add_argument("--out-dir", default=str(OUT_DIR))
    args = p.parse_args(argv)

    _load_dotenv()
    bbox = parse_bbox(args.bbox or os.environ.get("TARGET_BBOX", ""))
    secret = require_secret(os.environ.get("COORD_SECRET", "").strip(), "COORD_SECRET")
    salt = require_secret(os.environ.get("IGNORE_SALT", "").strip() or secret, "IGNORE_SALT")
    out_dir = Path(args.out_dir)

    every = find_plain_mounds(bbox, min_height_m=args.min_height, max_height_m=args.max_height,
                              max_plain_sd_m=args.max_plain_sd, max_slope_deg=args.max_slope, top_n=None,
                              min_dome_px=args.min_dome_px, max_elongation=args.max_elongation)
    mounds = every[: args.top_n]
    sites, inv_statuses = fetch_inventory(bbox)
    known = [s for s in sites if s.get("kind") == "site"]
    for m in mounds:
        m["hash_id"] = coord_hash(m["lat"], m["lon"], salt)[:16]
        m["encrypted_coords"] = encrypt_coords(m["lat"], m["lon"], secret)
        m["inventory"] = match_inventory(m["lat"], m["lon"], sites, INVENTORY_RADIUS_M)
        m["quarry"] = match_inventory(m["lat"], m["lon"], sites, QUARRY_RADIUS_M, kinds=("quarry",))
        m["volcano"] = match_inventory(m["lat"], m["lon"], sites, VOLCANO_RADIUS_M, kinds=("volcano",))
        m["peak"] = match_inventory(m["lat"], m["lon"], sites, PEAK_RADIUS_M, kinds=("peak",))
        m["tower"] = match_inventory(m["lat"], m["lon"], sites, TOWER_RADIUS_M, kinds=("tower",))
        if not m["inventory"]:
            try:
                wc = landcover_fractions(m["lat"], m["lon"], CORE_M)
            except DemError as err:
                print(f"{m['hash_id']}: WorldCover unavailable ({err}); land-cover vetos skipped.")
                wc = {}
            m.update(wc_built=wc.get("built_frac"), wc_tree=wc.get("tree_frac"),
                     wc_water=wc.get("water_frac"), wc_rural=wc.get("rural_frac"))
        m["status"] = zero_pu_vetos(m) or unlisted_status(inv_statuses)

    refound = sum(any(match_inventory(m["lat"], m["lon"], [s], INVENTORY_RADIUS_M) for m in mounds) for s in known)
    counts: Dict[str, int] = {}
    for m in mounds:
        counts[m["status"]] = counts.get(m["status"], 0) + 1
    print(f"DEM: {len(every)} plain mounds in bbox, top {len(mounds)} kept.")
    print(f"Positive control: {refound} of {len(known)} inventory site records re-found blind "
          f"(sources overlap, so records can double-count one site).")
    print(f"Candidates: {counts.get('KNOWN_INVENTORY', 0)} KNOWN_INVENTORY, {counts.get('UNLISTED', 0)} clean UNLISTED.")
    print("0-PU funnel: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    for m in mounds:
        where = f"  {m['lat']:.5f}, {m['lon']:.5f}" if args.show_local else ""
        inv = (m["inventory"] or {}).get("name", "")
        print(f"  {m['hash_id']}  h={m['height_m']:5.1f}m  sd={m['plain_sd_m']:4.2f}m  z={m['prominence_z']:5.1f}  "
              f"slope={m['max_slope_deg']:4.1f}  dome={m.get('dome_px', 0):3d}px  {m['status']}{' (' + inv + ')' if inv else ''}{where}")

    if args.stage == "full":
        run_full(mounds, args, out_dir)
    print(f"Report: {write_report(mounds, out_dir / 'v8_mounds_report.csv')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
