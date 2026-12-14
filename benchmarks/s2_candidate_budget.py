"""
Experiment S2 (pre-registered in journal/research/results_ledger.md): at a fixed triage budget (candidates per
100 km2), does DEM + Aug-Sep Sentinel-2 spectral candidates recover more known unexcavated mounds than DEM alone?

  python -m benchmarks.s2_candidate_budget            run all cells (checkpointed per cell) and print the table
"""
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np

from benchmarks.s1_bare_soil import ASSETS, EXCAVATED, GENERIC, INVENTORIES, MOUND, _ratio, dist_m
from pipeline.spectral import band_scale_offset

OUT = Path("data/benchmark_cache/s2_candidate_budget")
STAC = "https://earth-search.aws.element84.com/v1/search"
CELLS = ("AKS-B2", "AKS-C3", "AKS-D2", "KON-F5", "KAY-D2")
YEARS = (2023, 2024, 2025)
SCENES_PER_TILE_YEAR = 3
RES = 20.0
CORE_M, RING_M, SEP_M, MATCH_M = 100.0, (250.0, 600.0), 450.0, 300.0
BUDGETS = (1, 2, 5)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def disc(r_in_px: float, r_out_px: float) -> np.ndarray:
    n = int(math.ceil(r_out_px))
    yy, xx = np.mgrid[-n:n + 1, -n:n + 1]
    d = np.hypot(yy, xx)
    return ((d >= r_in_px) & (d <= r_out_px)).astype(np.float32)


def zmap(img: np.ndarray, res: float = RES) -> np.ndarray:
    """(core mean - ring mean) / ring std per pixel, NaN-aware; core r <= CORE_M, ring RING_M."""
    valid = np.isfinite(img).astype(np.float32)
    x = np.nan_to_num(img).astype(np.float32)
    core, ring = disc(0, CORE_M / res), disc(RING_M[0] / res, RING_M[1] / res)
    f = lambda a, k: cv2.filter2D(a, cv2.CV_32F, k, borderType=cv2.BORDER_CONSTANT)  # noqa: E731
    wc, wr = f(valid, core), f(valid, ring)
    with np.errstate(all="ignore"):
        cm = f(x, core) / wc
        rm = f(x, ring) / wr
        rs = np.sqrt(np.maximum(f(x * x, ring) / wr - rm ** 2, 0))
        z = (cm - rm) / rs
    z[(wc < 0.5 * core.sum()) | (wr < 0.5 * ring.sum()) | (rs <= 0)] = np.nan
    return z


def peaks(score: np.ndarray, res: float = RES) -> List[Tuple[int, int, float]]:
    """Local maxima at SEP_M separation, strongest first."""
    s = np.nan_to_num(score, nan=-np.inf).astype(np.float32)
    k = disc(0, SEP_M / res).astype(np.uint8)
    is_max = (s >= cv2.dilate(s, k)) & np.isfinite(score)
    rr, cc = np.nonzero(is_max)
    return sorted(((int(r), int(c), float(score[r, c])) for r, c in zip(rr, cc)), key=lambda t: -t[2])


def select(dem: List[Dict], spec: List[Dict], k: int) -> List[Dict]:
    """k/2 from each list by rank, de-duplicated within MATCH_M, refilled from the remaining ranks."""
    out: List[Dict] = []
    def add(c):
        if all(dist_m((c["lat"], c["lon"]), (o["lat"], o["lon"])) > MATCH_M for o in out):
            out.append(c)
    i = j = 0
    while len(out) < k and (i < len(dem) or j < len(spec)):
        if (len(out) % 2 == 0 and i < len(dem)) or j >= len(spec):
            add(dem[i]); i += 1
        else:
            add(spec[j]); j += 1
    return out[:k]


def recall(cands: List[Dict], pos: List[Dict]) -> int:
    return sum(any(dist_m((p["lat"], p["lon"]), (c["lat"], c["lon"])) <= MATCH_M for c in cands) for p in pos)


# ---------- data ----------

def cell_bbox(code: str) -> Tuple[float, float, float, float]:
    g = json.load(open("data/coverage_grid.json", encoding="utf-8"))
    return tuple(next(c["bbox"] for p in g["provinces"] for c in p["cells"] if c["code"] == code))


def positives(bb) -> List[Dict]:
    from pipeline.worldcover import landcover_fractions
    seen: List[Dict] = []
    for f in INVENTORIES:
        for v in json.load(open(f, encoding="utf-8")).values():
            for lst in v.values():
                for s in lst:
                    n = s["name"].strip()
                    if not (bb[1] <= s["lat"] <= bb[3] and bb[0] <= s["lon"] <= bb[2]):
                        continue
                    if not MOUND.search(n) or n.lower() in GENERIC or EXCAVATED.search(n):
                        continue
                    if any(dist_m((s["lat"], s["lon"]), (q["lat"], q["lon"])) <= MATCH_M for q in seen):
                        continue
                    seen.append({"name": n, "lat": s["lat"], "lon": s["lon"]})
    return [p for p in seen if landcover_fractions(p["lat"], p["lon"])["built_frac"] < 0.2]


def items(bb) -> List[Dict]:
    import requests
    chosen = []
    for y in YEARS:
        r = requests.post(STAC, json={"collections": ["sentinel-2-l2a"], "bbox": list(bb), "limit": 200,
                                      "datetime": f"{y}-08-01T00:00:00Z/{y}-09-30T23:59:59Z",
                                      "query": {"eo:cloud_cover": {"lt": 40}}}, timeout=90)
        r.raise_for_status()
        by_tile: Dict[str, List[Dict]] = {}
        for f in r.json().get("features", []):
            by_tile.setdefault(f["properties"].get("grid:code", f["id"][:9]), []).append(f)
        for fs in by_tile.values():
            chosen += sorted(fs, key=lambda f: f["properties"].get("eo:cloud_cover", 100))[:SCENES_PER_TILE_YEAR]
    return chosen


def grid(bb):
    from rasterio.transform import from_origin
    lat0 = (bb[1] + bb[3]) / 2
    zone = int((bb[0] + bb[2]) / 2 // 6 + 31)
    crs = f"EPSG:{32600 + zone}"
    from rasterio.warp import transform as warp
    xs, ys = warp("EPSG:4326", crs, [bb[0], bb[2], bb[0], bb[2]], [bb[1], bb[1], bb[3], bb[3]])
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    w, h = int((x1 - x0) / RES), int((y1 - y0) / RES)
    return crs, from_origin(x0, y1, RES, RES), w, h, lat0


def read_indices(item: Dict, crs, tr, w, h) -> Tuple[np.ndarray, np.ndarray]:
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT
    bands = {}
    with rasterio.Env(AWS_NO_SIGN_REQUEST="YES", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="3"):
        for key in ASSETS:
            a = item["assets"][key]
            with rasterio.open(a["href"]) as ds, WarpedVRT(ds, crs=crs, transform=tr, width=w, height=h,
                                                          resampling=Resampling.nearest, nodata=0) as vrt:
                arr = vrt.read(1).astype(np.float32)
            if key == "scl":
                bands[key] = arr
            else:
                sc, off = band_scale_offset(item, a)
                bands[key] = np.where(arr > 0, arr * sc + off, np.nan)
    ok = np.isin(bands["scl"], (4, 5))
    ndmi = np.where(ok, _ratio(bands["nir"], bands["swir16"]), np.nan)
    bsi = np.where(ok, _ratio(bands["swir16"] + bands["red"], bands["nir"] + bands["blue"]), np.nan)
    return bsi.astype(np.float32), ndmi.astype(np.float32)


def spectral_map(code: str, bb) -> Tuple[np.ndarray, object, str]:
    ck = OUT / f"{code}_score.npz"
    crs, tr, w, h, _ = grid(bb)
    if ck.exists():
        return np.load(ck)["score"], tr, crs
    its = items(bb)
    log(f"{code}: {len(its)} scenes, grid {w}x{h}")
    done = [0]
    def one(it):
        r = read_indices(it, crs, tr, w, h)
        done[0] += 1
        log(f"{code}: scene {done[0]}/{len(its)}")
        return r
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(one, its))
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        bsi = np.nanmedian(np.stack([r[0] for r in res]), axis=0)
        ndmi = np.nanmedian(np.stack([r[1] for r in res]), axis=0)
    score = (zmap(bsi) - zmap(ndmi)) / 2.0
    OUT.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(ck, score=score.astype(np.float32))
    return score, tr, crs


def spectral_candidates(score, tr, crs, bb, limit: int = 400) -> List[Dict]:
    from rasterio.warp import transform as warp
    from pipeline.worldcover import landcover_fractions
    out = []
    for r, c, s in peaks(score):
        x, y = tr * (c + 0.5, r + 0.5)
        lon, lat = warp(crs, "EPSG:4326", [x], [y])
        lon, lat = lon[0], lat[0]
        if not (bb[0] <= lon <= bb[2] and bb[1] <= lat <= bb[3]):
            continue
        if landcover_fractions(lat, lon)["built_frac"] >= 0.2:
            continue
        out.append({"lat": lat, "lon": lon, "score": s})
        if len(out) >= limit:
            break
    return out


def run_cell(code: str) -> Dict:
    from pipeline.dem import find_plain_mounds
    bb = cell_bbox(code)
    area = (bb[3] - bb[1]) * 111.32 * (bb[2] - bb[0]) * 111.32 * math.cos(math.radians((bb[1] + bb[3]) / 2))
    pos = positives(bb)
    dem = find_plain_mounds(bb, min_height_m=3.5, max_height_m=25, max_plain_sd_m=3.0, max_slope_deg=18.5,
                            top_n=None, min_dome_px=6, max_elongation=2.5, min_fill_ratio=0.08)
    score, tr, crs = spectral_map(code, bb)
    spec = spectral_candidates(score, tr, crs, bb)
    row = {"cell": code, "area_km2": round(area), "positives": len(pos), "dem_cands": len(dem), "spec_cands": len(spec)}
    for b in BUDGETS:
        k = max(1, round(b * area / 100))
        row[f"b{b}_K"] = k
        row[f"b{b}_dem"] = recall(dem[:k], pos)
        row[f"b{b}_spec"] = recall(spec[:k], pos)
        row[f"b{b}_union"] = recall(select(dem, spec, k), pos)
    log(f"{code}: {row}")
    return row


def main() -> None:
    rows = []
    for code in CELLS:
        try:
            rows.append(run_cell(code))
        except Exception as e:
            log(f"{code}: FAILED {type(e).__name__}: {e}")
    (OUT / "result.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    P = sum(r["positives"] for r in rows)
    for b in BUDGETS:
        d, s, u = (sum(r[f"b{b}_{m}"] for r in rows) for m in ("dem", "spec", "union"))
        log(f"budget {b}/100km2: positives {P} | DEM-only {d} | spectral-only {s} | union {u}")


if __name__ == "__main__":
    sys.exit(main())
