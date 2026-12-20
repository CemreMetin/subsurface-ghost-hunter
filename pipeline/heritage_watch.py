"""
Class C heritage watch: has a KNOWN mound changed against its own previous years? (0 PU)

Targets come only from the private `<data-repo>/known_mounds.json`; this module never generates candidates:

  {"sites": [{"province": "...", "lat": 0.0, "lon": 0.0, "built_on_mound": false}]}

Per site: snap the pin to the GLO-30 summit within 300 m, then compare (core - ring) BSI and NDVI of the
August-September Sentinel-2 scenes of year t with years t-1..t-5. The threshold is NOT calibrated yet:
no schedule until the 2017-2025 disturbance backtest passes.

stdout carries only coordinate-free [OZET] lines. Everything else is written inside the private data repo.

Usage:
  python -m pipeline.heritage_watch --self-check
  python -m pipeline.heritage_watch --data-repo data_repo [--province NEV] [--dry-run] [--urgent-days 90]
"""
from __future__ import annotations

import argparse
import datetime
import json
import logging
import math
import os
import sys
import tempfile
import warnings
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from rasterio.transform import from_origin

from benchmarks.injection_recovery import _load_dotenv
from benchmarks.s1_bare_soil import N, PX_M, _ratio, search
from core.crypto import coord_hash, require_secret
from core.data_store import PrivateDataStore, _atomic_write_json, render_change_png, utc_now_iso
from core.notifier import format_heritage_alert, is_telegram_configured, send_telegram_photo
from pipeline.cloud_mound_hunter import _stretch_s2_rgb, download_bbox_for_point
from pipeline.dem import M_PER_DEG, _disc_mask, load_dem, pad_bbox
from pipeline.spectral import disc_ring_masks, sector_masks
from tools.champions_audit import read_6band

SEARCH_M = 300.0
MAX_PIN_SHIFT_M = 150.0  # summits further from the registered pin route to B2_CANDIDATE
PEAK_NEIGHBOURHOOD_M = 120.0
PROMINENCE_RING_M = (300.0, 600.0)
MIN_DOME_M = 2.5  # GLO-30 floor, see docs/ABCR_PROTOCOL.md section 2
FWHM_CLAMP_M = (60.0, 200.0)  # 3 x 200 m is the half-width of the Sentinel-2 read window
RING_FWHM = (1.5, 3.0)
SECTORS = 8
MIN_SECTORS = 5
MIN_CORE_VALID = 0.70
BAD_SCL = (0, 1, 3, 6, 8, 9, 10, 11)  # blacklist: exclude water (6) too; fresh bright earth is often class 7
INDICES = ("BSI", "NDVI")
Z_THRESHOLD = 3.0
SIGMA_FLOOR = 0.02
MIN_PRIOR_YEARS = 3
PRIOR_YEARS = 5
MIN_DATES = 2
SCENES_PER_YEAR = 6
BUILT_MAX_K = 2

Scene = Dict[str, Any]  # blue, green, red, nir, swir16, scl arrays + "date" and "id"


# ---------------------------------------------------------------------------------------------
# Pure core
# ---------------------------------------------------------------------------------------------

def verify_center(dem: np.ndarray, transform, lat: float, lon: float) -> Optional[Dict[str, float]]:
    """Most prominent DEM summit within 300 m of the pin (centre, height, FWHM), or None if there is none."""
    mx = M_PER_DEG * math.cos(math.radians(lat))
    dx, dy = abs(transform.a) * mx, abs(transform.e) * M_PER_DEG
    rows, cols = np.mgrid[0 : dem.shape[0], 0 : dem.shape[1]]
    east = (transform.c + (cols + 0.5) * transform.a - lon) * mx
    north = (transform.f + (rows + 0.5) * transform.e - lat) * M_PER_DEG
    finite = np.isfinite(dem)
    if not finite.any():
        return None
    filled = np.where(finite, dem, np.nanmin(dem)).astype(np.float64)
    # A summit must top its whole neighbourhood and stay within MAX_PIN_SHIFT_M of the pin.
    disc = _disc_mask(0.0, PEAK_NEIGHBOURHOOD_M, dx, dy).astype(np.uint8)
    peaks = finite & (filled >= cv2.dilate(filled, disc)) & (np.hypot(east, north) <= MAX_PIN_SHIFT_M)
    best = None
    for r, c in zip(*np.nonzero(peaks)):
        dist = np.hypot(east - east[r, c], north - north[r, c])
        ring = dem[finite & (dist >= PROMINENCE_RING_M[0]) & (dist <= PROMINENCE_RING_M[1])]
        if ring.size < 20:
            continue
        plain = float(np.median(ring))
        height = float(dem[r, c]) - plain
        if height >= MIN_DOME_M and (best is None or height > best[0]):
            best = (height, plain, r, c, dist)
    if best is None:
        return None
    height, plain, r, c, dist = best
    above = finite & (filled - plain >= height / 2.0) & (dist <= SEARCH_M)
    _, labels = cv2.connectedComponents(above.astype(np.uint8), connectivity=8)
    area = float((labels == labels[r, c]).sum()) * dx * dy
    fwhm = float(np.clip(2.0 * math.sqrt(area / math.pi), *FWHM_CLAMP_M))
    return {"lat": lat + float(north[r, c]) / M_PER_DEG, "lon": lon + float(east[r, c]) / mx,
            "height_m": round(height, 2), "fwhm_m": fwhm}


def site_masks(fwhm_m: float) -> Tuple[np.ndarray, List[np.ndarray]]:
    core, ring = disc_ring_masks((N, N), PX_M, fwhm_m / 2.0, RING_FWHM[0] * fwhm_m, RING_FWHM[1] * fwhm_m)
    return core, sector_masks(ring, SECTORS)


def index_maps(scene: Scene) -> Dict[str, np.ndarray]:
    """BSI and NDVI with cloud, shadow, snow and missing pixels set to NaN."""
    blue, red, nir, swir = (scene[k] for k in ("blue", "red", "nir", "swir16"))
    valid = ~np.isin(scene["scl"], BAD_SCL) & np.isfinite(blue + red + nir + swir)
    maps = {"BSI": _ratio(swir + red, nir + blue), "NDVI": _ratio(nir, red)}
    return {k: np.where(valid, v, np.nan) for k, v in maps.items()}


def scene_contrast(scene: Scene, core: np.ndarray, sectors: Sequence[np.ndarray]) -> Optional[Dict[str, float]]:
    """Median over ring sectors of (core - sector) per index; None when the scene is not usable."""
    out = {}
    for name, m in index_maps(scene).items():
        ok = np.isfinite(m)
        if ok[core].mean() < MIN_CORE_VALID:
            return None
        core_med = np.median(m[core & ok])
        diffs = [core_med - np.median(m[s & ok]) for s in sectors if (s & ok).sum() >= 10]
        if len(diffs) < MIN_SECTORS:
            return None
        out[name] = float(np.median(diffs))
    return out


def confirmed_z(zs: Sequence[float]) -> float:
    """The signed z that at least MIN_DATES dates reach in the same direction (0.0 if fewer exist)."""
    best = 0.0
    for sign in (1.0, -1.0):
        side = sorted((sign * z for z in zs if sign * z > 0), reverse=True)
        if len(side) >= MIN_DATES and side[MIN_DATES - 1] > abs(best):
            best = sign * side[MIN_DATES - 1]
    return best


def _by_date(scenes: Sequence[Scene]) -> List[Scene]:
    """One scene per acquisition date: overlapping MGRS tiles repeat the same pass and the same cloud."""
    return list({s["date"]: s for s in scenes}.values())


def evaluate(current: Sequence[Scene], previous: Dict[int, Sequence[Scene]], fwhm_m: float) -> Dict[str, Any]:
    """
    z = [(core-ring)_t - median_prev] / sigma_prev, per current scene and index. median_prev and sigma_prev
    (1.4826 MAD) pool every prior-year scene: a single scene must be judged against single-scene spread.
    """
    core, sectors = site_masks(fwhm_m)
    by_year = [[c for s in _by_date(v) if (c := scene_contrast(s, core, sectors))] for v in previous.values()]
    prior = [c for rows in by_year for c in rows]
    n_years = sum(bool(rows) for rows in by_year)
    used = [(s, c) for s in _by_date(current) if (c := scene_contrast(s, core, sectors))]
    result = {"alert": False, "status": "INSUFFICIENT_DATA", "n_current": len(used),
              "n_prior_years": n_years, "z_bsi": None, "z_ndvi": None, "score": 0.0,
              "scene_ids": [s["id"] for s, _ in used]}
    if n_years < MIN_PRIOR_YEARS or len(used) < MIN_DATES:
        return result
    for k in INDICES:
        values = np.array([c[k] for c in prior])
        median = float(np.median(values))
        sigma = max(1.4826 * float(np.median(np.abs(values - median))), SIGMA_FLOOR)
        zs = [(c[k] - median) / sigma for _, c in used]
        result[f"z_{k.lower()}"] = round(confirmed_z(zs), 2)
        result[f"scene_z_{k.lower()}"] = [round(z, 2) for z in zs]
    # Score only disturbance direction (bare-soil exposure z_bsi > 0 or vegetation loss z_ndvi < 0),
    # so seasonal greening/irrigation (z_ndvi > 0, z_bsi <= 0) does not trigger damage alerts.
    result["score"] = max(max(result["z_bsi"], 0.0), max(-result["z_ndvi"], 0.0))
    result["alert"] = result["score"] >= Z_THRESHOLD
    result["status"] = "ALERT" if result["alert"] else "NO_CHANGE"
    return result


def windows(today: datetime.date, urgent_days: int = 0) -> Tuple[int, Dict[int, Tuple[str, str]]]:
    """(year t, {year: (start, end)}) for t and the PRIOR_YEARS before it, same season every year."""
    if urgent_days:
        end = today
        start = end - datetime.timedelta(days=urgent_days)
    else:
        year = today.year if today > datetime.date(today.year, 9, 30) else today.year - 1
        start, end = datetime.date(year, 8, 1), datetime.date(year, 9, 30)

    def shift(day: datetime.date, back: int) -> str:
        # 29 February does not exist in every year
        return day.replace(year=day.year - back, day=min(day.day, 28) if day.month == 2 else day.day).isoformat()

    return end.year, {end.year - i: (shift(start, i), shift(end, i)) for i in range(PRIOR_YEARS + 1)}


# ---------------------------------------------------------------------------------------------
# I/O
# ---------------------------------------------------------------------------------------------

def fetch_scenes(lat: float, lon: float, start: str, end: str) -> List[Scene]:
    dated: Dict[str, Dict] = {}
    for item in search(lat, lon, start, end, n=100):  # already sorted by cloud cover
        dated.setdefault(item["properties"]["datetime"][:10], item)
    out = []
    for date, item in list(dated.items())[:SCENES_PER_YEAR]:
        try:
            scene = read_6band(item, lat, lon)
        except Exception:  # one unreadable scene leaves the others usable
            continue
        if scene is not None:
            out.append({**scene, "date": date, "id": str(item.get("id", ""))})
    return out


def site_dem(lat: float, lon: float):
    pad = SEARCH_M + PROMINENCE_RING_M[1] + 60.0
    return load_dem(pad_bbox((lon, lat, lon, lat), pad))


def load_targets(root: Path, province: str = "") -> List[Dict[str, Any]]:
    path = Path(root) / "known_mounds.json"
    if not path.exists():
        return []
    want = province.strip().casefold()
    return [s for s in json.loads(path.read_text(encoding="utf-8")).get("sites", [])
            if not want or want in (str(s.get("province", "")).casefold(), str(s.get("prefix", "")).casefold())]


def _read_json(path: Path) -> Dict[str, Any]:
    # A corrupt file raises on purpose: overwriting it would destroy human triage notes.
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _change_png(current: Sequence[Scene], previous: Dict[int, Sequence[Scene]], out_path: Path) -> None:
    def composite(scenes, name):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            return np.nanmedian(np.stack([index_maps(s)[name] for s in scenes]), axis=0)

    old = [s for scenes in previous.values() for s in scenes]
    deltas = []
    for name in INDICES:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            baseline = np.nanmedian(np.stack([composite(v, name) for v in previous.values() if v]), axis=0)
        deltas.append(composite(current, name) - baseline)
    render_change_png(_stretch_s2_rgb(old), _stretch_s2_rgb(current), *deltas, out_path=out_path)


DONE_STATUSES = {"B2_CANDIDATE", "NO_CHANGE", "ALERT", "OVER_BUDGET"}  # resumable within a year; errors and thin data retry


def run_watch(
    data_repo: str | Path,
    *,
    salt: str,
    province: str = "",
    max_k: int = 5,
    urgent_days: int = 0,
    dry_run: bool = False,
    max_sites: int = 0,
    today: Optional[datetime.date] = None,
    fetch_fn: Callable = fetch_scenes,
    dem_fn: Callable = site_dem,
) -> Dict[str, int]:
    store = PrivateDataStore(data_repo)
    out_dir = store.root / "heritage"
    state = store.load_state()
    locks = state.setdefault("heritage_alerts", {})
    records = _read_json(out_dir / "status.json")
    year, spans = windows(today or datetime.date.today(), urgent_days)
    targets = load_targets(store.root, province)
    summary = dict(targets=len(targets), scored=0, b2=0, insufficient=0, errors=0, locked=0, alerts=0, over_budget=0, resumed=0)
    hits: Dict[bool, List[Tuple]] = {False: [], True: []}  # main queue / built_on_mound queue
    fetched = 0

    def checkpoint() -> None:  # a killed run keeps every finished site
        if not dry_run:
            _atomic_write_json(out_dir / "status.json", records)

    for site in targets:
        if max_sites and fetched >= max_sites:
            break
        site_record = None
        try:
            lat, lon = float(site["lat"]), float(site["lon"])
            sid = coord_hash(lat, lon, salt)[:16]  # from the pin, so DEM changes never move the lock key
            if locks.get(sid, {}).get("last_alert_year") == year:
                records.setdefault(sid, {})["status"] = "LOCKED"
                summary["locked"] += 1
                continue
            prior = records.get(sid, {})
            if not dry_run and prior.get("year") == year and prior.get("status") in DONE_STATUSES:
                summary["resumed"] += 1
                if prior["status"] == "ALERT":  # scored and drawn, but never sent: only the ranking is left
                    hits[bool(prior.get("built_on_mound"))].append(
                        (prior["score"], sid, site, prior["center"], prior.get("z_bsi"), prior.get("z_ndvi"))
                    )
                continue
            record = site_record = records[sid] = {"checked_at": utc_now_iso(), "year": year,
                                                   "built_on_mound": bool(site.get("built_on_mound"))}
            fetched += 1
            center = verify_center(*dem_fn(lat, lon), lat, lon)
            record["center_verified"] = center is not None
            if center is None:
                record["status"] = "B2_CANDIDATE"
                summary["b2"] += 1
                continue
            scenes = {y: fetch_fn(center["lat"], center["lon"], *span) for y, span in spans.items()}
            current = scenes.pop(year)
            result = evaluate(current, scenes, center["fwhm_m"])
            record.update(status=result["status"], center=center, z_bsi=result["z_bsi"], z_ndvi=result["z_ndvi"],
                          score=result["score"])
            summary["insufficient" if result["status"] == "INSUFFICIENT_DATA" else "scored"] += 1
            if result["alert"]:
                # Keep only usable scenes for the cutout
                core, sectors = site_masks(center["fwhm_m"])
                usable = {y: [s for s in v if scene_contrast(s, core, sectors)] for y, v in scenes.items()}
                current = [s for s in current if scene_contrast(s, core, sectors)]
                hits[record["built_on_mound"]].append(
                    (result["score"], sid, site, center, result["z_bsi"], result["z_ndvi"])
                )
                if not dry_run:
                    _change_png(current, usable, out_dir / "png" / f"{sid}-{year}.png")
                    drafts = _read_json(out_dir / "eamena_drafts.json")
                    drafts.setdefault(f"{sid}-{year}", {
                        "site_hash": sid, "date_range": list(spans[year]), "z_bsi": result["z_bsi"],
                        "z_ndvi": result["z_ndvi"], "scene_ids": result["scene_ids"], "center_verified": True,
                        "damage_cause": None, "severity": None,
                    })
                    _atomic_write_json(out_dir / "eamena_drafts.json", drafts)
        except Exception as exc:  # class name only: messages may carry URLs or coordinates
            summary["errors"] += 1
            if site_record is not None:
                site_record["status"] = "ERROR"
            print(f"[OZET] Hedef atlandı: {exc.__class__.__name__}")
        finally:
            checkpoint()

    for built, queue in hits.items():
        budget = min(max_k, BUILT_MAX_K) if built else max_k
        queue.sort(key=lambda h: -h[0])
        for _, sid, *_rest in queue[budget:]:
            records[sid]["status"] = "OVER_BUDGET"
            summary["over_budget"] += 1
        for score, sid, site, center, z_bsi, z_ndvi in queue[:budget]:
            summary["alerts"] += 1
            if dry_run:
                continue
            region = str(site.get("province", ""))
            store.append_download_queue([{
                "id": f"heritage-{sid}-{year}", "region": region, "lat": center["lat"], "lon": center["lon"],
                "download_bbox": list(download_bbox_for_point(center["lat"], center["lon"])),
                "sources": ["gezgin.gov.tr (GÖKTÜRK-2 L3B 2.5m)", "CAST 1968 CORONA KH-4B"],
                "added_at": utc_now_iso(), "status": "to_download",
            }])
            caption = format_heritage_alert(
                site_hash=sid, province=region, score=score, z_bsi=z_bsi, z_ndvi=z_ndvi
            )
            sent = send_telegram_photo(
                caption, photo_path=out_dir / "png" / f"{sid}-{year}.png", parse_mode="HTML", dry_run=False
            )
            if sent or not is_telegram_configured():  # a failed send is retried on the next run
                locks[sid] = {"last_alert_year": year, "z": score}
                store.save_state(state)

    if not dry_run and targets:
        _atomic_write_json(out_dir / "status.json", records)
    print("[OZET] Miras izleme: " + " | ".join(f"{k}={v}" for k, v in summary.items()) + (" (dry-run)" if dry_run else ""))
    return summary


def self_check() -> None:
    """Offline: a synthetic dome is found, a levelled core raises an alert, the PNG renders."""
    px = 30.0 / M_PER_DEG
    transform = from_origin(-40 * px, 40 * px, px, px)
    rows, cols = np.mgrid[0:80, 0:80]
    dome = 1000.0 + 8.0 * np.exp(-(((rows - 39.5) ** 2 + (cols - 39.5) ** 2) * 30.0**2) / (2 * 70.0**2))
    center = verify_center(dome, transform, 0.0, 0.0)
    assert center and center["height_m"] > 5.0

    def scene(day: str, level: float) -> Scene:
        maps = {k: np.full((N, N), v, np.float32) for k, v in
                dict(blue=0.08, green=0.1, red=0.15, nir=0.3, swir16=0.25, scl=4).items()}
        maps["swir16"][site_masks(150.0)[0]] = level
        return {**maps, "date": day, "id": day}

    previous = {y: [scene(f"{y}-08-10", 0.25)] for y in range(2021, 2026)}
    current = [scene("2026-08-10", 0.45), scene("2026-09-10", 0.45)]
    assert evaluate(current, previous, 150.0)["alert"]
    with tempfile.TemporaryDirectory() as tmp:
        _change_png(current, previous, Path(tmp) / "c.png")
        assert (Path(tmp) / "c.png").stat().st_size > 0
    print("[SELF_CHECK] heritage_watch OK")


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Class C heritage watch (0 PU)")
    p.add_argument("--self-check", action="store_true")
    p.add_argument("--dry-run", action="store_true", help="score only: write nothing, send nothing")
    p.add_argument("--data-repo", default=os.environ.get("DATA_REPO_DIR", "data_repo"))
    p.add_argument("--province", default="", help="province name or prefix from known_mounds.json")
    p.add_argument("--max-k", type=int, default=5, help="alerts per run; built_on_mound has its own cap of 2")
    p.add_argument("--max-sites", type=int, default=0, help="score at most N sites this run (0 = unlimited); finished sites are skipped next run")
    p.add_argument("--urgent-days", type=int, default=0, help="rolling window of 90-120 days instead of Aug-Sep")
    args = p.parse_args(argv)
    if args.urgent_days and not 90 <= args.urgent_days <= 120:
        p.error("--urgent-days must be between 90 and 120")
    # GDAL warnings can echo COG URLs, which name the MGRS tile
    logging.getLogger("rasterio").setLevel(logging.CRITICAL)
    try:
        if args.self_check:
            self_check()
            return 0
        _load_dotenv()
        dry = args.dry_run or os.environ.get("DRY_RUN", "").strip().lower() in {"1", "true", "yes"}
        salt = os.environ.get("IGNORE_SALT", "").strip() or os.environ.get("COORD_SECRET", "").strip()
        require_secret(salt, "COORD_SECRET")
        summary = run_watch(args.data_repo, salt=salt, province=args.province, max_k=max(args.max_k, 0),
                            urgent_days=args.urgent_days, dry_run=dry, max_sites=max(args.max_sites, 0))
    except Exception as exc:
        print(f"ERROR: {exc.__class__.__name__}", file=sys.stderr)
        return 1
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
