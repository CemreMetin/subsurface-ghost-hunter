"""
Experiment S1 (pre-registered in journal/research/results_ledger.md): does a bare-soil-only Sentinel-2 composite
separate unexcavated known mounds from farmland background, and in which disjoint season window?

Data: Sentinel-2 L2A COGs on AWS (s3://sentinel-cogs, anonymous) found through the Earth Search STAC API. 0 PU.

  python -m benchmarks.s1_bare_soil --sites     build positives + matched background (cached JSON)
  python -m benchmarks.s1_bare_soil --run       read scenes, write per-site scores CSV
  python -m benchmarks.s1_bare_soil --score     AUC with bootstrap CI and Recall@FPR5 per window x composite
"""
import argparse
import json
import math
import os
import random
import re
import warnings
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from benchmarks.a3_real_sites import ring_z

OUT = Path("data/benchmark_cache/s1_bare_soil")
STAC = "https://earth-search.aws.element84.com/v1/search"
YEARS = (2023, 2024, 2025)
WINDOWS = {  # month-day ranges; W4 starts in December of the previous year
    "W1_crop": ("05-01", "06-30", 0),
    "W2_dry": ("08-01", "09-30", 0),
    "W3_tillage": ("10-15", "11-30", 0),
    "W4_winter": ("12-15", "02-28", -1),
}
SCENES_PER_WINDOW_YEAR = 3
HALF_M, PX_M = 600.0, 10.0
N = int(2 * HALF_M / PX_M)  # 120 px
CORE_M, RING_M = 100.0, (250.0, 600.0)
BARE_NDVI = 0.25
ASSETS = ("blue", "red", "nir", "swir16", "scl")
EXCAVATED = re.compile(r"acemh[öo]y[üu]k|boncuklu|k[öo][şs]k h[öo]y[üu]k|k[ıi]n[ıi]k|[çc]atalh[öo]y[üu]k|t[üu]rkmen.?karah[öo]y[üu]k", re.I)
GENERIC = {"höyük", "höyüklü", "hüyük tren i̇stasyonu", "hüyük tren istasyonu"}
MOUND = re.compile(r"h[öü]y[üu]k|\btell\b", re.I)
INVENTORIES = ("data/inventory_cache.json", "data/benchmark_cache/outside_test/inventory_cache.json")


def dist_m(a: Tuple[float, float], b: Tuple[float, float]) -> float:
    return math.hypot((a[0] - b[0]) * 111320.0, (a[1] - b[1]) * 111320.0 * math.cos(math.radians(a[0])))


def masks(n: int = N) -> Tuple[np.ndarray, np.ndarray]:
    yy, xx = np.mgrid[0:n, 0:n]
    r = np.hypot(xx - (n - 1) / 2.0, yy - (n - 1) / 2.0) * PX_M
    return r <= CORE_M, (r >= RING_M[0]) & (r <= RING_M[1])


def _ratio(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    with np.errstate(all="ignore"):
        return np.where(a + b != 0, (a - b) / (a + b), np.nan)


def composites(scenes: List[Dict[str, np.ndarray]]) -> Dict[str, Dict[str, np.ndarray]]:
    """scenes: reflectance arrays blue/red/nir/swir16 + scl, same grid -> {'all'|'bare': {'BSI','NDMI'}} medians."""
    if not scenes:
        nan = np.full((N, N), np.nan, np.float32)
        return {k: {"BSI": nan, "NDMI": nan} for k in ("all", "bare")}
    st = {k: np.stack([s[k] for s in scenes]) for k in ASSETS}
    ndvi = _ratio(st["nir"], st["red"])
    ndmi = _ratio(st["nir"], st["swir16"])
    bsi = _ratio(st["swir16"] + st["red"], st["nir"] + st["blue"])
    valid = np.isin(st["scl"], (4, 5))
    out = {}
    for name, keep in (("all", valid), ("bare", valid & (ndvi < BARE_NDVI))):
        with warnings.catch_warnings():  # all-NaN pixels (no bare sample) are expected
            warnings.simplefilter("ignore", RuntimeWarning)
            out[name] = {"BSI": np.nanmedian(np.where(keep, bsi, np.nan), axis=0),
                         "NDMI": np.nanmedian(np.where(keep, ndmi, np.nan), axis=0)}
    return out


def score(comp: Dict[str, np.ndarray]) -> float:
    """Pre-registered direction: anthrosol / mound = barer (BSI up) and drier (NDMI down) than the ring."""
    core, ring = masks(comp["BSI"].shape[0])
    zb, zm = ring_z(comp["BSI"][core], comp["BSI"][ring]), ring_z(comp["NDMI"][core], comp["NDMI"][ring])
    return (zb - zm) / 2.0


def auc(pos: List[float], neg: List[float]) -> float:
    pos, neg = [p for p in pos if np.isfinite(p)], [n for n in neg if np.isfinite(n)]
    if not pos or not neg:
        return float("nan")
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def recall_at_fpr(pos: List[float], neg: List[float], fpr: float = 0.05) -> float:
    pos, neg = [p for p in pos if np.isfinite(p)], [n for n in neg if np.isfinite(n)]
    if not pos or not neg:
        return float("nan")
    thr = float(np.quantile(neg, 1.0 - fpr))
    return sum(p > thr for p in pos) / len(pos)


# ---------- sites ----------

def build_sites() -> List[Dict]:
    from pipeline.dem import find_plain_mounds, pad_bbox
    from pipeline.worldcover import landcover_fractions

    allsites, pos = [], []
    for f in INVENTORIES:
        for v in json.load(open(f, encoding="utf-8")).values():
            for lst in v.values():
                allsites += lst
    for s in allsites:
        name = s["name"].strip()
        if not MOUND.search(name) or name.lower() in GENERIC or EXCAVATED.search(name):
            continue
        p = (s["lat"], s["lon"])
        if any(dist_m(p, (q["lat"], q["lon"])) <= 300 for q in pos):
            continue
        pos.append({"name": name, "lat": s["lat"], "lon": s["lon"], "truth": 1})
    keep = []
    for s in pos:
        if landcover_fractions(s["lat"], s["lon"])["built_frac"] >= 0.2:
            continue
        bb = pad_bbox((s["lon"], s["lat"], s["lon"], s["lat"]), 1500)
        cands = find_plain_mounds(bb, min_height_m=3.5, max_height_m=25, max_plain_sd_m=3.0, max_slope_deg=18.5,
                                  top_n=None, min_dome_px=6, max_elongation=2.5, min_fill_ratio=0.08)
        s["dem_found"] = any(dist_m((s["lat"], s["lon"]), (c["lat"], c["lon"])) <= 300 for c in cands)
        keep.append(s)
    rng = random.Random(2863)
    bg = []
    for s in keep:
        got, tries = 0, 0
        while got < 3 and tries < 200:
            tries += 1
            lat = s["lat"] + rng.uniform(-1, 1) * 5000 / 111320.0
            lon = s["lon"] + rng.uniform(-1, 1) * 5000 / (111320.0 * math.cos(math.radians(s["lat"])))
            if any(dist_m((lat, lon), (q["lat"], q["lon"])) < 1500 for q in allsites):
                continue
            wc = landcover_fractions(lat, lon)
            if wc["rural_frac"] < 0.6 or wc["built_frac"] >= 0.2:
                continue
            bg.append({"name": f"bg_{len(bg)}", "lat": lat, "lon": lon, "truth": 0, "dem_found": None})
            got += 1
    sites = keep + bg
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "sites.json").write_text(json.dumps(sites, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"positives {len(keep)} (DEM found {sum(s['dem_found'] for s in keep)}), background {len(bg)}")
    return sites


# ---------- scenes ----------

def search(lat: float, lon: float, start: str, end: str) -> List[Dict]:
    import requests

    body = {"collections": ["sentinel-2-l2a"], "intersects": {"type": "Point", "coordinates": [lon, lat]},
            "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": 100,
            "query": {"eo:cloud_cover": {"lt": 40}}}
    r = requests.post(STAC, json=body, timeout=60)
    r.raise_for_status()
    feats = sorted(r.json().get("features", []), key=lambda f: f["properties"].get("eo:cloud_cover", 100))
    return feats[:SCENES_PER_WINDOW_YEAR]


def _scale(asset: Dict) -> Tuple[float, float]:
    rb = (asset.get("raster:bands") or [{}])[0]
    return float(rb.get("scale", 1.0)), float(rb.get("offset", 0.0))


def read_scene(item: Dict, lat: float, lon: float) -> Optional[Dict[str, np.ndarray]]:
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.warp import transform as warp
    from rasterio.windows import from_bounds

    out = {}
    with rasterio.Env(AWS_NO_SIGN_REQUEST="YES", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="3"):
        for key in ASSETS:
            a = item["assets"].get(key)
            if a is None:
                return None
            with rasterio.open(a["href"]) as ds:
                xs, ys = warp("EPSG:4326", ds.crs, [lon], [lat])
                win = from_bounds(xs[0] - HALF_M, ys[0] - HALF_M, xs[0] + HALF_M, ys[0] + HALF_M, ds.transform)
                arr = ds.read(1, window=win, out_shape=(N, N), boundless=True, fill_value=0,
                              resampling=Resampling.nearest).astype(np.float32)
            if key == "scl":
                out[key] = arr
            else:
                s, o = _scale(a)
                out[key] = np.where(arr > 0, arr * s + o, np.nan)
    return out


def site_scores(site: Dict) -> Dict:
    row = {k: site[k] for k in ("name", "lat", "lon", "truth", "dem_found")}
    for wname, (md0, md1, yshift) in WINDOWS.items():
        scenes = []
        for y in YEARS:
            start, end = f"{y + yshift}-{md0}", f"{y}-{md1}"
            try:
                for it in search(site["lat"], site["lon"], start, end):
                    sc = read_scene(it, site["lat"], site["lon"])
                    if sc is not None:
                        scenes.append(sc)
            except Exception as e:  # network hiccup: record and continue with what we have
                row[f"{wname}_error"] = type(e).__name__
        comp = composites(scenes)
        row[f"{wname}_n"] = len(scenes)
        for c in ("all", "bare"):
            row[f"{wname}_{c}"] = score(comp[c])
    return row


def run(workers: int = 12) -> None:
    import pandas as pd

    sites = json.loads((OUT / "sites.json").read_text(encoding="utf-8"))
    with ThreadPoolExecutor(workers) as ex:
        rows = list(ex.map(site_scores, sites))
    pd.DataFrame(rows).to_csv(OUT / "scores.csv", index=False)
    print(f"wrote {OUT / 'scores.csv'} ({len(rows)} sites)")


def report() -> None:
    import pandas as pd

    d = pd.read_csv(OUT / "scores.csv")
    rng = np.random.default_rng(2863)
    pos, neg = d[d.truth == 1], d[d.truth == 0]
    missed = pos[pos.dem_found == False]  # noqa: E712
    print(f"positives {len(pos)} (DEM-missed {len(missed)}), background {len(neg)}")
    for w in WINDOWS:
        for c in ("all", "bare"):
            col = f"{w}_{c}"
            p, n = pos[col].tolist(), neg[col].tolist()
            boots = [auc(list(rng.choice(p, len(p))), list(rng.choice(n, len(n)))) for _ in range(1000)]
            lo, hi = np.nanpercentile(boots, [2.5, 97.5])
            print(f"{col:22s} AUC {auc(p, n):.3f} [{lo:.3f}, {hi:.3f}]  R@FPR5 {recall_at_fpr(p, n):.2f}"
                  f"  DEM-missed R@FPR5 {recall_at_fpr(missed[col].tolist(), n):.2f}"
                  f"  valid {np.isfinite(pos[col]).sum()}/{len(pos)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sites", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--score", action="store_true")
    a = ap.parse_args()
    if a.sites:
        build_sites()
    if a.run:
        run()
    if a.score:
        report()
