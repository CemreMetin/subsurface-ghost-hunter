"""
A3 positive-control benchmark on known Central Anatolian sites.

For each site (a 2x2 km tile centred on it) and each season window, cache a 5-year stack of
per-pixel ORBIT-median L2A reflectances, then:
  1. run the frozen V6 detector (analyze_multiyear_tile) and report whether a candidate window
     contains the site centre, and which veto the centre window hit;
  2. measure the 5-year spectral contrast between a core disc and a surrounding field annulus
     (Cohen's d per year, median over years, net sign persistence) for NDVI, NDRE, NDMI, BSI and
     Tasseled Cap brightness / greenness / wetness;
  3. save a dark-mode gallery of the clearest sites.

The site list lives in data/benchmark_cache/a3/sites.json (gitignored), never in the code.
Usage: PYTHONPATH=. python -m benchmarks.a3_real_sites [--sites a,b] [--max-pu 1300]
"""
import argparse
import csv
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from unittest import mock

import numpy as np
from rasterio.transform import Affine

import pipeline.ghost_math as gm
from pipeline.ghost_math import analyze_multiyear_tile

A3_DIR = Path("data/benchmark_cache/a3")
SITES_PATH = A3_DIR / "sites.json"
GALLERY_PATH = Path("data/benchmark_cache/a3_summary.png")
TILE_PX = 256
TILE_KM = 2.0
WINDOW_PX = 96

SEASONS: Dict[str, Tuple[str, str]] = {
    "spring_early": ("05-05", "06-20"),  # stem elongation / heading
    "spring_late": ("06-05", "07-15"),   # ripening / early senescence
    "autumn_soil": ("09-15", "11-10"),   # autumn ploughing / bare soil
}
# Core radii scanned when a site has no "core_m" in sites.json; the annulus spans 2x-3x the radius.
# Picking the radius with the largest contrast is a mild selection effect: compare sites, not decimals.
RADII_M = (75.0, 125.0, 200.0, 300.0)

# Every L2A band except B10 (cirrus, not delivered in L2A). Tasseled Cap needs B01, B06, B07, B09 too.
RAW_BANDS = ("B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B11", "B12")
B = {name: i for i, name in enumerate(RAW_BANDS)}

# Shi & Xu (2019), IEEE JSTARS 12(10):4038-4048, doi:10.1109/JSTARS.2019.2938388, as tabulated in
# r-earthengine/ee_extra (ee_extra/Spectral/utils.py, SENTINEL2_1C) for B1..B12 incl. B10.
# Derived for L1C at-sensor reflectance; on L2A surface reflectance without B10 the components are
# an approximation (B10 weights are 0.0020 / -0.0017 / 0.0003).
_TC_L1C_BANDS = ("B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B10", "B11", "B12")
_TC_L1C = {
    "TCB": (0.2381, 0.2569, 0.2934, 0.3020, 0.3099, 0.3740, 0.4180, 0.3580, 0.3834, 0.0103, 0.0020, 0.0896, 0.0780),
    "TCG": (-0.2266, -0.2818, -0.3020, -0.4283, -0.2959, 0.1602, 0.3127, 0.3138, 0.4261, 0.1454, -0.0017, -0.1341, -0.2538),
    "TCW": (0.1825, 0.1763, 0.1615, 0.0486, 0.0170, 0.0223, 0.0219, -0.0755, -0.0910, -0.1369, 0.0003, -0.7701, -0.5293),
}
TC_COEFFS = {k: np.array([v[_TC_L1C_BANDS.index(b)] for b in RAW_BANDS]) for k, v in _TC_L1C.items()}

METRICS = ("NDVI", "NDRE", "NDMI", "BSI", "TCB", "TCG", "TCW")

EVALSCRIPT_RAW = """
//VERSION=3
function setup() {
  return {
    input: [{ bands: ["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B11", "B12",
                      "SCL", "dataMask"] }],
    output: { bands: 12, sampleType: "FLOAT32" },
    mosaicking: "ORBIT"
  };
}
var BAD_SCL = [0, 1, 3, 8, 9, 10, 11];
var NAMES = ["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B11", "B12"];
function median(v) {
  v.sort(function (a, b) { return a - b; });
  var m = v.length >> 1;
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}
function evaluatePixel(samples) {
  var cols = NAMES.map(function () { return []; });
  for (var i = 0; i < samples.length; i++) {
    var s = samples[i];
    if (s.dataMask === 0 || BAD_SCL.indexOf(Math.round(s.SCL)) !== -1) continue;
    for (var b = 0; b < NAMES.length; b++) cols[b].push(s[NAMES[b]]);
  }
  if (cols[0].length === 0) return NAMES.map(function () { return -9999; });
  return cols.map(median);
}
"""


# ---------------------------------------------------------------------------------------------
# Geometry, seasons, spectral maths (pure, unit-tested offline)
# ---------------------------------------------------------------------------------------------

def site_bbox(lat: float, lon: float, size_km: float = TILE_KM) -> Tuple[float, float, float, float]:
    half_lat = size_km / 2.0 / 111.32
    half_lon = size_km / 2.0 / (111.32 * math.cos(math.radians(lat)))
    return (lon - half_lon, lat - half_lat, lon + half_lon, lat + half_lat)


def season_years(season: Tuple[str, str], n: int = 5, today: Optional[datetime] = None) -> List[int]:
    """Last n years whose season window has already closed."""
    today = today or datetime.now(timezone.utc)
    end_month, end_day = (int(v) for v in season[1].split("-"))
    last = today.year if (today.month, today.day) > (end_month, end_day) else today.year - 1
    return list(range(last - n + 1, last + 1))


def _ratio(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    with np.errstate(all="ignore"):
        return np.where(a + b != 0, (a - b) / (a + b), 0.0)


def metric_maps(raw: np.ndarray) -> Dict[str, np.ndarray]:
    """raw: (T, 12, H, W) reflectance with NaN for no clear sample -> {metric: (T, H, W)}."""
    b = {name: raw[:, i] for name, i in B.items()}
    out = {
        "NDVI": _ratio(b["B08"], b["B04"]),
        "NDRE": _ratio(b["B8A"], b["B05"]),
        "NDMI": _ratio(b["B08"], b["B11"]),
        "BSI": _ratio(b["B11"] + b["B04"], b["B08"] + b["B02"]),
    }
    for name, coeffs in TC_COEFFS.items():
        out[name] = np.tensordot(coeffs, np.moveaxis(raw, 1, 0), axes=1)
    valid = np.all(np.isfinite(raw), axis=1)
    return {k: np.where(valid, v, np.nan).astype(np.float32) for k, v in out.items()}


def v6_stack(raw: np.ndarray) -> np.ndarray:
    """Rebuild the V6 (T, 7, H, W) stack [R, G, B, NDVI, NDRE, NDMI, NDBI]; invalid -> -9999 indices."""
    b = {name: raw[:, i] for name, i in B.items()}
    valid = np.all(np.isfinite(raw), axis=1)
    idx = [_ratio(b["B08"], b["B04"]), _ratio(b["B8A"], b["B05"]), _ratio(b["B08"], b["B11"]), _ratio(b["B11"], b["B08"])]
    rgb = [np.nan_to_num(b[k], nan=0.0) for k in ("B04", "B03", "B02")]
    idx = [np.where(valid, v, -9999.0) for v in idx]
    return np.stack(rgb + idx, axis=1).astype(np.float32)


def ring_masks(core_px: float, shape: Tuple[int, int] = (TILE_PX, TILE_PX)) -> Tuple[np.ndarray, np.ndarray]:
    """Core disc of radius core_px at the tile centre and an annulus from 2x to 3x that radius."""
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - (w - 1) / 2.0, yy - (h - 1) / 2.0)
    return r <= core_px, (r >= 2.0 * core_px) & (r <= 3.0 * core_px)


def cohens_d(core: np.ndarray, ring: np.ndarray) -> float:
    core, ring = core[np.isfinite(core)], ring[np.isfinite(ring)]
    if core.size < 10 or ring.size < 10:
        return float("nan")
    pooled = math.sqrt((core.var(ddof=1) + ring.var(ddof=1)) / 2.0)
    return float((core.mean() - ring.mean()) / pooled) if pooled > 0 else float("nan")


def ring_z(core: np.ndarray, ring: np.ndarray) -> float:
    """(median core - median ring) / (1.4826 * MAD ring): a patchwork of parcels in the ring inflates
    the pooled SD of Cohen's d, while the ring median and MAD ignore the odd bright or dark field."""
    core, ring = core[np.isfinite(core)], ring[np.isfinite(ring)]
    if core.size < 10 or ring.size < 10:
        return float("nan")
    ring_med = float(np.median(ring))
    mad = 1.4826 * float(np.median(np.abs(ring - ring_med)))
    return float((np.median(core) - ring_med) / mad) if mad > 0 else float("nan")


def _median_and_net(values: List[float], thresh: float) -> Tuple[float, float]:
    valid = [v for v in values if np.isfinite(v)]
    if not valid:
        return float("nan"), float("nan")
    pos = sum(v > thresh for v in valid)
    neg = sum(v < -thresh for v in valid)
    return float(np.median(valid)), abs(pos - neg) / len(valid)


def contrast_summary(maps: Dict[str, np.ndarray], core: np.ndarray, ring: np.ndarray) -> Dict[str, Dict]:
    """
    Per metric: median over years of Cohen's d and of the ring-robust z, each with its net sign
    persistence |pos - neg| / years (thresholds |d| > 0.2 and |z| > 0.5), plus the yearly values.
    """
    out = {}
    for name, cube in maps.items():
        ds = [cohens_d(cube[t][core], cube[t][ring]) for t in range(cube.shape[0])]
        zs = [ring_z(cube[t][core], cube[t][ring]) for t in range(cube.shape[0])]
        d_med, d_net = _median_and_net(ds, 0.2)
        z_med, z_net = _median_and_net(zs, 0.5)
        out[name] = dict(d=d_med, d_net=d_net, z=z_med, z_net=z_net, yearly_d=ds, yearly_z=zs)
    return out


# ---------------------------------------------------------------------------------------------
# Fetching and caching (CDSE + Overpass)
# ---------------------------------------------------------------------------------------------

class PuMeter:
    """Wrap requests.post to add up CDSE processing units from the response header."""

    def __init__(self) -> None:
        self.pu, self.requests = 0.0, 0
        self._post = None

    def __enter__(self):
        import requests

        self._post = requests.post

        def post(url, *args, **kwargs):
            resp = self._post(url, *args, **kwargs)
            if "process" in url:
                self.requests += 1
                self.pu += float(resp.headers.get("x-processingunits-spent", 0) or 0)
            return resp

        self._patch = mock.patch("requests.post", side_effect=post)
        self._patch.start()
        return self

    def __exit__(self, *exc) -> None:
        self._patch.stop()


def load_sites(path: Path = SITES_PATH) -> List[Dict]:
    if not path.exists():
        raise SystemExit(f"Site list not found: {path} (gitignored; see the module docstring).")
    return json.loads(path.read_text(encoding="utf-8"))


def cache_path(site: str, season: str) -> Path:
    return A3_DIR / f"{site}__{season}.npz"


def fetch_site_season(auth, site: Dict, season: str) -> Optional[Path]:
    from pipeline import cdse

    bbox = site_bbox(site["lat"], site["lon"])
    years = season_years(SEASONS[season])
    with mock.patch.object(cdse, "EVALSCRIPT_7BAND", EVALSCRIPT_RAW):
        got_years, stack, transform = cdse.fetch_multiyear_stack(auth, bbox, years, size=TILE_PX,
                                                                 season=SEASONS[season])
    if transform is None or len(got_years) < 3:
        print(f"{site['name']} / {season}: too few clear years ({len(got_years)}), not cached.")
        return None
    stack = np.where(stack <= -9998, np.nan, stack).astype(np.float16)  # float16 keeps ~1e-3 reflectance
    out = cache_path(site["name"], season)
    np.savez_compressed(out, raw=stack, years=np.array(got_years), transform=np.array(tuple(transform)[:6]),
                        season=np.array(SEASONS[season]))
    return out


def load_osm(sites: Sequence[Dict]) -> Dict[str, Tuple[np.ndarray, np.ndarray]]:
    """Cached {site: (infra_mask, settlement_mask)}; one Overpass request for any missing sites."""
    from pipeline.osm import fetch_osm_ways, rasterize_infra, rasterize_settlement

    path = A3_DIR / "osm_masks.npz"
    cached = {}
    if path.exists():
        with np.load(path) as f:
            cached = {k: f[k] for k in f.files}
    missing = [s for s in sites if f"{s['name']}__infra" not in cached]
    if missing:
        ways, status = fetch_osm_ways([site_bbox(s["lat"], s["lon"]) for s in missing])
        if ways is None:
            print(f"OSM masks unavailable for {len(missing)} sites ({status}); re-run to retry.")
        else:
            for s in missing:
                tf = _site_transform(s)
                cached[f"{s['name']}__infra"] = rasterize_infra(ways, tf, (TILE_PX, TILE_PX))
                cached[f"{s['name']}__settlement"] = rasterize_settlement(ways, tf, (TILE_PX, TILE_PX))
            np.savez_compressed(path, **cached)
    return {s["name"]: (cached[f"{s['name']}__infra"], cached[f"{s['name']}__settlement"])
            for s in sites if f"{s['name']}__infra" in cached}


def _site_transform(site: Dict) -> Affine:
    from rasterio.transform import from_bounds

    return from_bounds(*site_bbox(site["lat"], site["lon"]), TILE_PX, TILE_PX)


# ---------------------------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------------------------

def centre_window_veto(years, stack, transform, infra, settlement) -> str:
    """Veto (or PASSED) of the single detector window centred on the tile centre."""
    start = (TILE_PX - WINDOW_PX) // 2
    with mock.patch.object(gm, "_window_starts", lambda n, w, s: [start]):
        cands, _, vetos = analyze_multiyear_tile(0, years, stack, transform, infra_mask=infra,
                                                 settlement_mask=settlement, max_candidates_per_tile=1)
    if cands:
        return "PASSED"
    return next(iter(vetos), "NO_LINES")


def run_detector(years, raw, transform, infra, settlement) -> Tuple[bool, int, Dict[str, int], str]:
    stack = v6_stack(raw)
    cands, _, vetos = analyze_multiyear_tile(0, years, stack, transform, infra_mask=infra, settlement_mask=settlement)
    inverse = ~transform
    half, c = WINDOW_PX / 2.0, (TILE_PX - 1) / 2.0
    hit = any(abs(x - c) <= half and abs(y - c) <= half for x, y in (inverse @ (k.lon, k.lat) for k in cands))
    return hit, len(cands), vetos, centre_window_veto(years, stack, transform, infra, settlement)


def save_gallery(rows: List[Dict], out: Path = GALLERY_PATH) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from tools.plot_journal import BG, MUTED, PANEL, TEXT

    seasons = list(SEASONS)
    fig, axes = plt.subplots(len(rows), len(seasons) + 1, figsize=(3.2 * (len(seasons) + 1), 3.3 * len(rows)),
                             facecolor=BG, squeeze=False)
    for r, row in enumerate(rows):
        for c, season in enumerate(seasons):
            ax = axes[r, c]
            rgb = row["rgb"].get(season)
            if rgb is not None:
                ax.imshow(rgb)
            ax.set_title(f"{row['name']} · {season}", color=TEXT, fontsize=8.5)
        ax = axes[r, -1]
        im = ax.imshow(row["best_map"], cmap="RdBu_r", vmin=-3, vmax=3)
        theta = np.linspace(0, 2 * np.pi, 200)
        c0 = (TILE_PX - 1) / 2.0
        for k in (1.0, 2.0, 3.0):
            ax.plot(c0 + k * row["core_px"] * np.cos(theta), c0 + k * row["core_px"] * np.sin(theta),
                    color="#ffffff" if k == 1.0 else MUTED, lw=0.8, ls="-" if k == 1.0 else "--")
        ax.set_title(f"{row['best_metric']} ring z · {row['best_season']} · z={row['best_d']:+.2f}",
                     color=TEXT, fontsize=8.5)
        for a in axes[r]:
            a.set_facecolor(PANEL)
            a.set_xticks([])
            a.set_yticks([])
            for spine in a.spines.values():
                spine.set_color("#2a3242")
    fig.colorbar(im, ax=axes[:, -1].tolist(), fraction=0.03, pad=0.02).ax.tick_params(colors=MUTED, labelsize=8)
    fig.suptitle("A3 positive controls — 5-year median RGB by season and strongest core/ring contrast (robust z)",
                 color=TEXT, fontsize=12, fontweight="bold")
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=150, facecolor=BG)
    plt.close(fig)
    return out


def _median_rgb(raw: np.ndarray) -> np.ndarray:
    with np.errstate(all="ignore"):
        rgb = np.nanmedian(raw[:, [B["B04"], B["B03"], B["B02"]]].astype(np.float32), axis=0)
    rgb = np.nan_to_num(np.moveaxis(rgb, 0, -1), nan=0.0)
    return np.clip(np.power(np.clip(rgb * 3.2, 0, 1), 1 / 1.25), 0, 1)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="A3 positive-control benchmark on known Anatolian sites")
    parser.add_argument("--sites", default="", help="comma-separated site names (default: all)")
    parser.add_argument("--sites-file", default=str(SITES_PATH), help="site list JSON (gitignored)")
    parser.add_argument("--seasons", default=",".join(SEASONS))
    parser.add_argument("--max-pu", type=float, default=1300.0, help="stop fetching once this many PU are spent")
    parser.add_argument("--gallery", type=int, default=4, help="number of sites in the gallery")
    args = parser.parse_args(argv)

    from benchmarks.injection_recovery import _load_dotenv

    _load_dotenv()
    sites = load_sites(Path(args.sites_file))
    if args.sites:
        wanted = set(args.sites.split(","))
        sites = [s for s in sites if s["name"] in wanted]
    seasons = [s for s in args.seasons.split(",") if s in SEASONS]
    A3_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Fetch whatever is not cached, within the PU budget.
    todo = [(s, se) for s in sites for se in seasons if not cache_path(s["name"], se).exists()]
    if todo:
        from pipeline.cdse import CdseApiError, CdseAuth

        auth = CdseAuth(os.environ["CDSE_CLIENT_ID"], os.environ["CDSE_CLIENT_SECRET"])
        with PuMeter() as meter:
            for site, season in todo:
                if meter.pu >= args.max_pu:
                    print(f"PU budget reached ({meter.pu:.0f} >= {args.max_pu:.0f}); stopping fetch.")
                    break
                t0, pu0 = time.time(), meter.pu
                try:
                    fetch_site_season(auth, site, season)
                except CdseApiError as err:
                    print(f"{site['name']} / {season}: CDSE failure ({err}); stopping fetch.")
                    break
                print(f"{site['name']} / {season}: {meter.pu - pu0:.1f} PU, {time.time() - t0:.0f} s")
        print(f"CDSE: {meter.requests} requests, {meter.pu:.1f} PU this run.")

    osm = load_osm(sites)
    px_m = TILE_KM * 1000.0 / TILE_PX

    # 2 + 3. Detector and contrast per site and season.
    det_rows, con_rows, chosen, gallery = [], [], {}, []
    for site in sites:
        infra, settlement = osm.get(site["name"], (None, None))
        excl = np.zeros((TILE_PX, TILE_PX), bool)
        for m in (infra, settlement):
            if m is not None:
                excl |= m
        data = {}
        for season in seasons:
            path = cache_path(site["name"], season)
            if path.exists():
                with np.load(path) as f:
                    raw = f["raw"].astype(np.float32)
                    data[season] = (raw, [int(y) for y in f["years"]], Affine(*f["transform"]))
        if not data:
            continue
        for season, (raw, years, tf) in data.items():
            hit, n_c, vetos, centre_veto = run_detector(years, raw, tf, infra, settlement)
            det_rows.append(dict(site=site["name"], cls=site["class"], season=season, hit=hit, candidates=n_c,
                                 centre_veto=centre_veto, vetos=vetos, osm=infra is not None))
        maps = {season: metric_maps(raw) for season, (raw, _, _) in data.items()}

        best = None  # (|z|, radius, season, metric)
        for radius in ([float(site["core_m"])] if "core_m" in site else RADII_M):
            core, ring = ring_masks(radius / px_m)
            core, ring = core & ~excl, ring & ~excl
            for season, season_maps in maps.items():
                for metric, r in contrast_summary(season_maps, core, ring).items():
                    con_rows.append(dict(site=site["name"], cls=site["class"], season=season, metric=metric,
                                         core_m=radius, z_median=round(r["z"], 3), z_net=round(r["z_net"], 2),
                                         d_median=round(r["d"], 3), d_net=round(r["d_net"], 2),
                                         yearly_z=";".join(f"{v:.2f}" for v in r["yearly_z"]),
                                         yearly_d=";".join(f"{v:.2f}" for v in r["yearly_d"])))
                    if np.isfinite(r["z"]) and (best is None or abs(r["z"]) > best[0]):
                        best = (abs(r["z"]), radius, season, metric)
        if best is None:
            continue
        _, radius, season, metric = best
        chosen[site["name"]] = radius
        core, ring = ring_masks(radius / px_m)
        with np.errstate(all="ignore"):
            med = np.nanmedian(maps[season][metric], axis=0)
            ref = med[ring & ~excl]
            ref_med = np.nanmedian(ref)
            zmap = (med - ref_med) / (1.4826 * np.nanmedian(np.abs(ref - ref_med)) or 1.0)
        best_z = next(r["z_median"] for r in con_rows if r["site"] == site["name"] and r["core_m"] == radius
                      and r["season"] == season and r["metric"] == metric)
        gallery.append(dict(name=site["name"], rgb={se: _median_rgb(d[0]) for se, d in data.items()},
                            best_d=best_z, best_metric=metric, best_season=season, best_map=zmap,
                            core_px=radius / px_m))

    print("\nV6 detector on positive controls (hit = a candidate window contains the site centre)")
    print(f"{'site':20s} {'cls':>3s} {'season':13s} {'hit':>4s} {'cands':>5s}  {'centre window':16s} tile vetos")
    for r in det_rows:
        print(f"{r['site']:20s} {r['cls']:>3d} {r['season']:13s} {'YES' if r['hit'] else 'no':>4s} "
              f"{r['candidates']:>5d}  {r['centre_veto']:16s} {r['vetos']}{'' if r['osm'] else '  (no OSM)'}")

    print("\nCore vs annulus, ring-robust z (median over years) [net sign persistence], at each site's best radius")
    print(f"{'site':20s} {'core':>5s} {'season':13s} " + " ".join(f"{m:>11s}" for m in METRICS))
    by_key = {(r["site"], r["core_m"], r["season"], r["metric"]): r for r in con_rows}
    for site in sites:
        radius = chosen.get(site["name"])
        for season in seasons:
            if (site["name"], radius, season, METRICS[0]) not in by_key:
                continue
            cells = [by_key[(site["name"], radius, season, m)] for m in METRICS]
            print(f"{site['name']:20s} {radius:>4.0f}m {season:13s} " +
                  " ".join(f"{c['z_median']:+6.2f}[{c['z_net']:.1f}]" for c in cells))

    with (A3_DIR / f"contrast_{Path(args.sites_file).stem}.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(con_rows[0]) if con_rows else ["site"])
        writer.writeheader()
        writer.writerows(con_rows)
    if gallery and args.gallery > 0:
        gallery.sort(key=lambda g: -abs(g["best_d"]))
        print(f"\nSaved gallery: {save_gallery(gallery[: args.gallery])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
