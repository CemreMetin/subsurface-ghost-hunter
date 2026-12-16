"""
0-PU V8.1 Autonomous Cloud Mound Hunter (Copernicus GLO-30 DEM + ESA WorldCover +
Open Inventory + 5-Year AWS Sentinel-2 L2A COGs).

Designed for zero-touch GitHub Actions execution:
  - Spends 0 CDSE Processing Units (uses public AWS Copernicus DEM, WorldCover, and sentinel-cogs).
  - Never re-scans completed cells; never permanently rejects cells that hit transient API/OSM errors.
  - Writes all candidate coordinates, PNG cutouts, and GÖKTÜRK-2 / CORONA download boxes strictly
    inside the private data repository (`data_repo/`).
  - Emits only coordinate-free `[OZET]` lines for public GitHub Actions logs.
  - Sends instant plain Turkish Telegram photo alerts with exact GÖKTÜRK-2 / CORONA download boxes
    whenever a strong unlisted multi-year candidate survives every veto.

Usage:
  python -m pipeline.cloud_mound_hunter --self-check
  python -m pipeline.cloud_mound_hunter --dry-run --demo-alert
  python -m pipeline.cloud_mound_hunter --data-repo data_repo --max-cells 2
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from benchmarks.a3_real_sites import ring_z
from benchmarks.s1_bare_soil import N, masks, search
from core.crypto import coord_hash, require_secret
from core.data_store import FIELD_PACK_TARGET, PrivateDataStore, render_mound_png, utc_now_iso
from core.notifier import format_candidate_alert, send_telegram_photo
from pipeline.dem import find_plain_mounds, load_dem
from pipeline.grid import generate_grid_tiles, parse_bbox
from pipeline.inventory import fetch_inventory, match_inventory, unlisted_status
from pipeline.worldcover import landcover_fractions, landcover_veto
from tools.aksaray_sweep import (
    BRIGHT_MAX,
    DRY_MIN,
    INV_RADIUS_M,
    ISO_MIN,
    WC_BUILT_MAX,
    WC_TREE_MAX,
    WC_WATER_MAX,
    dem_isolation,
)
from tools.champions_audit import AUDIT_YEARS, indices, pers_dry, read_6band, volcanic_flag

DEFAULT_REGION_NAME = "Orta Anadolu"
MIN_PERS_DRY_YEARS = 3
SKIP_STATUSES = {"DONE", "DONE_V81", "DEM_DONE"}
DOWNLOAD_HALF_KM = 2.0


def download_bbox_for_point(
    lat: float,
    lon: float,
    half_km: float = DOWNLOAD_HALF_KM,
) -> Tuple[float, float, float, float]:
    """Return a `(min_lon, min_lat, max_lon, max_lat)` download box (±half_km) for GÖKTÜRK-2 / CORONA."""
    dlat = half_km / 111.32
    dlon = half_km / max(111.32 * math.cos(math.radians(lat)), 10.0)
    return (
        round(lon - dlon, 4),
        round(lat - dlat, 4),
        round(lon + dlon, 4),
        round(lat + dlat, 4),
    )


def format_download_hint(
    lat: float,
    lon: float,
    cell_code: str = "",
    half_km: float = DOWNLOAD_HALF_KM,
) -> str:
    min_lon, min_lat, max_lon, max_lat = download_bbox_for_point(lat, lon, half_km=half_km)
    cell_prefix = f"{cell_code} · " if cell_code else ""
    return f"{cell_prefix}±{half_km:g} km kutu: {min_lon:.4f}, {min_lat:.4f}, {max_lon:.4f}, {max_lat:.4f}"


def _mound_confidence_pct(height_m: float, iso_frac: float, dry_score: float, n_dry: int) -> int:
    raw = (
        45.0
        + min(float(height_m), 15.0) * 1.1
        + max(0.0, float(iso_frac) - 0.5) * 28.0
        + max(0.0, float(dry_score)) * 10.0
        + int(n_dry) * 3.0
    )
    return max(55, min(98, int(round(raw))))


def _load_target_cells(
    store: PrivateDataStore,
    *,
    province_filter: str = "",
) -> List[Dict[str, Any]]:
    """
    Load target cells from `data_repo/coverage_grid.json` if present; otherwise slice `TARGET_BBOX`
    into 15x15 km cells. Never logs coordinates.
    """
    grid_path = store.root / "coverage_grid.json"
    if grid_path.exists():
        grid = json.loads(grid_path.read_text(encoding="utf-8"))
        cells: List[Dict[str, Any]] = []
        pref = province_filter.strip().upper()
        for prov in grid.get("provinces", []):
            p_code = str(prov.get("prefix", "")).upper()
            p_name = str(prov.get("province") or prov.get("name") or DEFAULT_REGION_NAME)
            if pref and p_code != pref:
                continue
            for cell in prov.get("cells", []):
                if str(cell.get("status", "")).upper() in SKIP_STATUSES:
                    continue
                bbox = cell.get("bbox")
                if not bbox or len(bbox) != 4:
                    continue
                cells.append(
                    {
                        "code": str(cell.get("code", f"{p_code}-{len(cells):02d}")),
                        "region": p_name,
                        "bbox": tuple(float(v) for v in bbox),
                    }
                )
        return cells

    raw_bbox = os.environ.get("TARGET_BBOX", "").strip()
    if not raw_bbox:
        return []
    bbox = parse_bbox(raw_bbox)
    tiles = generate_grid_tiles(bbox, tile_km=15.0, overlap_ratio=0.05)
    region = os.environ.get("REGION_NAME", "").strip() or DEFAULT_REGION_NAME
    return [
        {
            "code": f"CELL-{t.index:03d}",
            "region": region,
            "bbox": t.bbox,
        }
        for t in tiles
    ]


def _stretch_s2_rgb(scenes: Sequence[Dict[str, np.ndarray]]) -> np.ndarray:
    """Build a uint8 (H, W, 3) median true-color RGB composite from AWS Sentinel-2 scenes."""
    r = np.nanmedian(np.stack([s["red"] for s in scenes]), axis=0)
    g = np.nanmedian(np.stack([s["green"] for s in scenes]), axis=0)
    b = np.nanmedian(np.stack([s["blue"] for s in scenes]), axis=0)
    rgb = np.stack([r, g, b], axis=-1)
    rgb = np.nan_to_num(rgb, nan=0.0)
    scaled = np.clip(rgb * 3.2, 0.0, 1.0)
    gamma = np.power(scaled, 1.0 / 1.25)
    return np.clip(gamma * 255.0, 0, 255).astype(np.uint8)


class SceneReadError(RuntimeError):
    """Sentinel-2 could not be read: unknown, not "no trace". The cell must be retried."""


def _audit_mound_0pu(lat: float, lon: float) -> Dict[str, Any]:
    """
    Run 5-year (AUDIT_YEARS) 0-PU AWS Sentinel-2 audit for one unlisted isolated mound.
    Returns audit metrics + visual arrays; raises SceneReadError on any failed or empty read.
    """
    core, ring = masks(N)
    yr_ndmi: List[Optional[float]] = []
    yr_bsi: List[Optional[float]] = []
    all_scenes: List[Dict[str, np.ndarray]] = []
    seen_scene_ids: set[str] = set()

    for year in AUDIT_YEARS:
        try:
            items = search(lat, lon, f"{year}-08-01", f"{year}-09-30")
        except Exception as exc:
            raise SceneReadError(exc.__class__.__name__) from None
        yr_scenes = []
        for it in items:
            sid = str(it.get("id", ""))
            try:
                sc = read_6band(it, lat, lon)
            except Exception as exc:
                raise SceneReadError(exc.__class__.__name__) from None
            if sc is not None:
                yr_scenes.append(sc)
                if sid:
                    seen_scene_ids.add(sid)
        all_scenes.extend(yr_scenes)
        if yr_scenes:
            idx = indices(yr_scenes)
            zn = float(ring_z(idx["NDMI"][core], idx["NDMI"][ring]))
            zb = float(ring_z(idx["BSI"][core], idx["BSI"][ring]))
            yr_ndmi.append(round(zn, 2) if math.isfinite(zn) else None)
            yr_bsi.append(round(zb, 2) if math.isfinite(zb) else None)
        else:
            yr_ndmi.append(None)
            yr_bsi.append(None)

    if not all_scenes:
        raise SceneReadError("no scenes")

    idx5 = indices(all_scenes)
    z5 = {k: float(ring_z(idx5[k][core], idx5[k][ring])) for k in ("NDMI", "BSI", "TCB", "TCW", "VIS")}
    n_dry = pers_dry(yr_ndmi, yr_bsi)
    dry_score = (z5["BSI"] - z5["NDMI"]) / 2.0
    bright_core = float(np.nanmedian(idx5["VIS"][core]))
    volc = volcanic_flag(z5["TCB"], z5["TCW"], z5["VIS"])

    dlat, dlon = 600.0 / 111320.0, 600.0 / max(111320.0 * math.cos(math.radians(lat)), 10.0)
    dem_patch, _ = load_dem((lon - dlon, lat - dlat, lon + dlon, lat + dlat))

    return {
        "scene_ids": sorted(seen_scene_ids),
        "n_scenes": len(all_scenes),
        "n_dry": int(n_dry),
        "dry_score": round(dry_score, 2) if math.isfinite(dry_score) else 0.0,
        "bright_core": round(bright_core, 3) if math.isfinite(bright_core) else 1.0,
        "volcanic": bool(volc),
        "z5": {k.lower(): round(v, 2) if math.isfinite(v) else None for k, v in z5.items()},
        "rgb_u8": _stretch_s2_rgb(all_scenes),
        "bsi_map": idx5["BSI"],
        "ndmi_map": idx5["NDMI"],
        "dem_map": dem_patch,
    }


def _candidate_id(lat: float, lon: float) -> str:
    salt = os.environ.get("IGNORE_SALT", "").strip() or os.environ.get("COORD_SECRET", "").strip()
    if len(salt) >= 16:
        return coord_hash(lat, lon, salt)[:16]
    # Fallback deterministic hash when running in 0-secret local mode
    raw = f"{round(lat, 4):.4f},{round(lon, 4):.4f}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def run_demo_alert(region: str = "Kayseri / Orta Anadolu") -> None:
    """Offline dry-run preview of the 0-PU V8.1 mound + GÖKTÜRK-2 download alert."""
    rng = np.random.default_rng(7)
    rgb = rng.integers(85, 135, size=(120, 120, 3), dtype=np.uint8)
    bsi = rng.normal(0.0, 0.08, size=(120, 120)).astype(np.float32)
    ndmi = rng.normal(0.0, 0.08, size=(120, 120)).astype(np.float32)
    yy, xx = np.mgrid[0:120, 0:120]
    r = np.hypot(xx - 60, yy - 60)
    bsi[r < 12] += 0.22
    ndmi[r < 12] -= 0.22
    dem = (1050.0 + 7.4 * np.exp(-(r**2) / (2 * 9.0**2))).astype(np.float32)

    png_bytes = render_mound_png(rgb, bsi, ndmi, dem)
    preview = format_candidate_alert(
        region=region,
        candidate_id="demo8a4f2c1b",
        cell_code="KAY-B2",
        kind="Düzleşmiş olası bir höyük",
        size_label="+7.4 m, çevre izolasyonu %94",
        confidence_pct=86,
        multi_pass_count=5,
        pack_count=1,
        pack_target=FIELD_PACK_TARGET,
        html_mode=False,
    )
    print(f"[DRY_RUN] 0-PU V8.1 PNG kesiti oluşturuldu ({len(png_bytes)} byte).")
    send_telegram_photo(preview, photo_bytes=png_bytes, dry_run=True, preview_text=preview)


def self_check() -> None:
    """Fast offline self-check for CI (zero network calls)."""
    box = download_bbox_for_point(38.0, 35.0, half_km=2.0)
    assert len(box) == 4 and box[0] < box[2] and box[1] < box[3], "Invalid download bbox"
    hint = format_download_hint(38.0, 35.0, cell_code="TEST-A1")
    assert "TEST-A1" in hint and "kutu" in hint
    arr = np.zeros((64, 64), dtype=np.float32)
    rgb = np.zeros((64, 64, 3), dtype=np.uint8)
    png = render_mound_png(rgb, arr, arr, arr)
    assert png.startswith(b"\x89PNG\r\n\x1a\n"), "Invalid PNG header"
    assert _mound_confidence_pct(8.0, 0.9, 1.5, 4) >= 75
    print("[SELF_CHECK] cloud_mound_hunter OK")


def _scan_cell(
    store: PrivateDataStore,
    state: Dict[str, Any],
    cell: Dict[str, Any],
    png_map: Dict[str, bytes],
    *,
    dry_run: bool,
) -> Optional[Tuple[List[Dict[str, Any]], List[Dict[str, Any]], int]]:
    """(candidates, downloads, clear_passes) for one cell; None when the inventory is incomplete."""
    cell_code = cell["code"]
    cell_region = cell["region"]
    cell_bbox = cell["bbox"]
    mounds = find_plain_mounds(cell_bbox, mask_landcover=True)
    inv_records, inv_statuses = fetch_inventory(cell_bbox)
    # Fail-closed: if OSM or Wikidata failed for this cell, do NOT mark cell as processed.
    if unlisted_status(inv_statuses) != "UNLISTED":
        return None

    candidates: List[Dict[str, Any]] = []
    downloads: List[Dict[str, Any]] = []
    clear_passes = 0
    for m in mounds:
        m_lat = float(m["lat"])
        m_lon = float(m["lon"])
        m_height = float(m["height_m"])

        wc = landcover_fractions(m_lat, m_lon)
        if landcover_veto(wc, WC_BUILT_MAX, WC_TREE_MAX, WC_WATER_MAX):
            continue

        match = match_inventory(m_lat, m_lon, inv_records, radius_m=INV_RADIUS_M)
        if match is not None:
            continue

        iso = dem_isolation(m_lat, m_lon)
        if iso < ISO_MIN:
            continue

        audit = _audit_mound_0pu(m_lat, m_lon)

        for sid in audit["scene_ids"]:
            s_key = f"s2:{sid}"
            if not store.is_scene_processed(state, s_key):
                store.mark_scene_processed(state, s_key)
                clear_passes += 1

        if (
            audit["volcanic"]
            or audit["n_dry"] < MIN_PERS_DRY_YEARS
            or audit["dry_score"] < DRY_MIN
            or audit["bright_core"] > BRIGHT_MAX
        ):
            continue

        cid = _candidate_id(m_lat, m_lon)
        rel_png = f"candidates/png/{cid}.png"
        png_bytes = render_mound_png(
            audit["rgb_u8"],
            audit["bsi_map"],
            audit["ndmi_map"],
            audit["dem_map"],
            out_path=None if dry_run else (store.root / rel_png),
        )
        png_map[cid] = png_bytes
        dl_bbox = download_bbox_for_point(m_lat, m_lon)
        dl_hint = format_download_hint(m_lat, m_lon, cell_code=cell_code)
        conf = _mound_confidence_pct(m_height, iso, audit["dry_score"], audit["n_dry"])
        size_lbl = f"+{m_height:.1f} m, çevre izolasyonu %{int(round(iso * 100))}"

        candidates.append(
            {
                "id": cid,
                "detected_at": utc_now_iso(),
                "cell": cell_code,
                "region": cell_region,
                "lat": round(m_lat, 6),
                "lon": round(m_lon, 6),
                "kind": "Düzleşmiş olası bir höyük",
                "size_label": size_lbl,
                "height_m": round(m_height, 2),
                "iso_frac": round(float(iso), 3),
                "dry_score": audit["dry_score"],
                "confidence_pct": conf,
                "multi_pass_count": audit["n_dry"],
                "download_bbox": list(dl_bbox),
                "download_hint": dl_hint,
                "png_path": rel_png,
                "status": "pending",
            }
        )
        downloads.append(
            {
                "id": cid,
                "cell": cell_code,
                "region": cell_region,
                "lat": round(m_lat, 6),
                "lon": round(m_lon, 6),
                "download_bbox": list(dl_bbox),
                "sources": ["gezgin.gov.tr (GÖKTÜRK-2 L3B 2.5m)", "CAST 1968 CORONA KH-4B"],
                "added_at": utc_now_iso(),
                "status": "to_download",
            }
        )

    return candidates, downloads, clear_passes


def _send_alerts(store: PrivateDataStore, records: List[Dict[str, Any]], png_map: Dict[str, bytes]) -> None:
    pending_total = store.pending_count()
    for idx, rec in enumerate(records):
        caption = format_candidate_alert(
            region=rec["region"],
            candidate_id=rec["id"],
            cell_code=rec.get("cell", ""),
            kind=rec["kind"],
            size_label=rec["size_label"],
            confidence_pct=rec["confidence_pct"],
            multi_pass_count=rec["multi_pass_count"],
            pack_count=max(1, pending_total - len(records) + idx + 1),
            pack_target=FIELD_PACK_TARGET,
            html_mode=True,
        )
        send_telegram_photo(caption, photo_bytes=png_map.get(rec["id"]), parse_mode="HTML", dry_run=False)


def run_cloud_hunt(
    *,
    data_repo_dir: str,
    max_cells: int = 2,
    province_filter: str = "",
    dry_run: bool = False,
) -> Dict[str, int]:
    """
    Scan up to `max_cells` unvisited cells with the 0-PU V8.1 funnel.
    Prints only coordinate-free `[OZET]` summary lines to stdout.
    """
    store = PrivateDataStore(data_repo_dir)
    state = store.load_state()
    cells = _load_target_cells(store, province_filter=province_filter)

    if not cells:
        print("[OZET] Taranacak hücre bulunamadı (coverage_grid.json veya TARGET_BBOX tanımlı değil).")
        return {"cells_scanned": 0, "clear_passes": 0, "candidates_found": 0, "cells_retried": 0}

    pending_cells = [c for c in cells if not store.is_scene_processed(state, f"cell:{c['code']}")]
    deferred = state.setdefault("deferred_cells", {})
    # Previously deferred cells go to the back of the queue (stable sort keeps grid order otherwise)
    pending_cells.sort(key=lambda c: int(deferred.get(c["code"], 0)))
    wanted = max(1, int(max_cells))

    cells_scanned = 0
    cells_retried = 0
    new_clear_passes = 0
    candidates_found = 0
    new_candidates: List[Dict[str, Any]] = []
    png_map: Dict[str, bytes] = {}
    run_entry: Optional[Dict[str, Any]] = None

    # A deferred cell does not use up a slot; the attempt cap bounds the runtime during an outage
    for cell in pending_cells[: wanted * 3]:
        if cells_scanned >= wanted:
            break
        cell_code = cell["code"]
        added: List[Dict[str, Any]] = []
        try:
            result = _scan_cell(store, state, cell, png_map, dry_run=dry_run)
            reason = "envanter eksik"
        except Exception as exc:  # class name only: messages may carry URLs or coordinates
            result, reason = None, exc.__class__.__name__

        if result is None:
            cells_retried += 1
            deferred[cell_code] = int(deferred.get(cell_code, 0)) + 1
            print(f"[OZET] Hücre ertelendi: {reason}")
        else:
            candidates, downloads, clear_passes = result
            cells_scanned += 1
            new_clear_passes += clear_passes
            new_candidates.extend(candidates)
            deferred.pop(cell_code, None)
            store.mark_scene_processed(state, f"cell:{cell_code}", candidates_found=len(candidates))

        # Saved after every cell, so a timeout or crash later in the run loses nothing
        if not dry_run:
            if result is not None:
                added = store.append_candidates(candidates)
                store.append_download_queue(downloads)
                candidates_found += len(added)
            if run_entry is None:
                store.record_run(state, clear_passes=0, tiles_scanned=0, candidates_found=0)
                run_entry = state["recent_runs"][-1]
            run_entry.update(
                clear_passes=new_clear_passes,
                tiles_scanned=cells_scanned,
                candidates_found=candidates_found,
                status="partial" if cells_retried else "ok",
            )
            store.save_state(state)
            _send_alerts(store, added, png_map)
        gc.collect()

    if dry_run:
        for rec in new_candidates[:1]:
            preview = format_candidate_alert(
                region=rec["region"],
                candidate_id=rec["id"],
                cell_code=rec.get("cell", ""),
                kind=rec["kind"],
                size_label=rec["size_label"],
                confidence_pct=rec["confidence_pct"],
                multi_pass_count=rec["multi_pass_count"],
                pack_count=store.pending_count() + 1,
                pack_target=FIELD_PACK_TARGET,
                html_mode=False,
            )
            send_telegram_photo(preview, photo_bytes=png_map.get(rec["id"]), dry_run=True, preview_text=preview)

    summary = {
        "cells_scanned": cells_scanned,
        "clear_passes": new_clear_passes,
        "candidates_found": candidates_found if not dry_run else len(new_candidates),
        "cells_retried": cells_retried,
    }
    print(
        f"[OZET] Hücre tarandı: {summary['cells_scanned']} | "
        f"Yeni bulutsuz S2 sahnesi: {summary['clear_passes']} | "
        f"Yeni güçlü aday: {summary['candidates_found']} | "
        f"Tekrar denenecek hücre: {summary['cells_retried']}"
    )
    return summary


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="0-PU V8.1 Cloud Mound Hunter")
    parser.add_argument("--self-check", action="store_true", help="Run fast offline self-check")
    parser.add_argument("--dry-run", action="store_true", help="Run without writing or sending Telegram")
    parser.add_argument("--demo-alert", action="store_true", help="Offline preview of V8.1 Telegram alert")
    parser.add_argument("--data-repo", default=os.environ.get("DATA_REPO_DIR", "data_repo"))
    parser.add_argument("--max-cells", type=int, default=int(os.environ.get("MAX_CELLS", "2")))
    parser.add_argument("--province", default=os.environ.get("PROVINCE_FILTER", ""))
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    env_dry = os.environ.get("DRY_RUN", "").strip().lower() in {"1", "true", "yes"}
    try:
        if args.self_check:
            self_check()
        elif args.demo_alert:
            run_demo_alert()
        else:
            run_cloud_hunt(
                data_repo_dir=args.data_repo,
                max_cells=args.max_cells,
                province_filter=args.province,
                dry_run=bool(args.dry_run or env_dry),
            )
    except Exception as exc:
        print(f"ERROR: {exc.__class__.__name__}", file=sys.stderr)
        sys.exit(1)
