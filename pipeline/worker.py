import argparse
import datetime
import gc
import hashlib
import hmac
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from core.crypto import coord_hash, encrypt_coords, require_secret
from core.data_store import FIELD_PACK_TARGET, PrivateDataStore, render_candidate_png, utc_now_iso
from core.notifier import format_candidate_alert, send_telegram_photo
from core.state import append_csv_rows, load_cursor, save_cursor
from pipeline.cdse import (
    CdseApiError,
    CdseAuth,
    fetch_multiyear_stack,
    fetch_recent_clear_scenes,
    target_years,
)
from pipeline.ghost_math import ByproductDetection, GhostCandidate, analyze_multiyear_tile
from pipeline.grid import generate_corridor_tiles, generate_grid_tiles, parse_bbox, parse_corridors
from pipeline.osm import fetch_osm_ways, rasterize_infra, rasterize_settlement

DATA_DIR = "data"
PENDING_DIR = "pending_candidates"
CURSOR_FILE = os.path.join(DATA_DIR, "cursor.txt")
CORRIDOR_CURSOR_FILE = os.path.join(DATA_DIR, "cursor_corridors.txt")
PALEO_CSV = os.path.join(DATA_DIR, "paleochannels.csv")
SPRINGS_CSV = os.path.join(DATA_DIR, "subsurface_springs.csv")
RUN_LOG_CSV = os.path.join(DATA_DIR, "run_log.csv")

DEFAULT_REGION_NAME = "Niğde / Orta Anadolu"
PX_METERS_APPROX = 2000.0 / 256.0  # ~7.81 m/px for 2 km tile at 256x256

RUN_LOG_FIELDS = [
    "run_date",
    "tile_start",
    "tile_end",
    "candidates",
    "paleochannels",
    "springs",
    "veto_built_up",
    "veto_surface_visible",
    "veto_ephemeral",
    "veto_no_geometry",
    "veto_low_ghost",
]

BYPRODUCT_FIELDS = [
    "hash_id",
    "encrypted_coords",
    "tile_index",
    "area_px",
    "persistence",
    "ndmi_z",
    "elongation",
    "detected_at",
]


def _estimate_size_label(candidate: GhostCandidate) -> str:
    """Estimate approximate structure footprint in meters from the detected edge overlay."""
    ys, xs = np.nonzero(candidate.crop_edges > 0)
    if ys.size >= 4:
        h_m = max(20, int(round((int(ys.max()) - int(ys.min()) + 1) * PX_METERS_APPROX)))
        w_m = max(20, int(round((int(xs.max()) - int(xs.min()) + 1) * PX_METERS_APPROX)))
        short_m, long_m = sorted((min(w_m, 400), min(h_m, 400)))
        return f"~{short_m}×{long_m} m"
    return "~60×60 m"


def _candidate_kind(candidate: GhostCandidate) -> str:
    if candidate.ortho_pairs > 0 and candidate.parallel_pairs > 0:
        return "Geometrik ekin izi (dik + paralel)"
    if candidate.ortho_pairs > 0:
        return "Geometrik ekin izi"
    if candidate.parallel_pairs > 0:
        return "Paralel yeraltı izi"
    return "Doğrusal yeraltı izi"


def _candidate_confidence_pct(candidate: GhostCandidate) -> int:
    raw = 42.0 + float(candidate.ghost_index) * 14.0 + float(candidate.temporal_persistence) * 22.0
    return max(50, min(99, int(round(raw))))


def _multi_pass_count(candidate: GhostCandidate) -> int:
    finite_years = int(np.sum(np.isfinite(candidate.yearly_profile)))
    return max(1, finite_years)


def build_candidate_record(
    candidate: GhostCandidate,
    *,
    cand_id: str,
    region: str,
    png_rel_path: str,
) -> Dict[str, Any]:
    return {
        "id": cand_id,
        "detected_at": utc_now_iso(),
        "region": region,
        "lat": round(float(candidate.lat), 6),
        "lon": round(float(candidate.lon), 6),
        "tile_index": int(candidate.tile_index),
        "kind": _candidate_kind(candidate),
        "size_label": _estimate_size_label(candidate),
        "confidence_pct": _candidate_confidence_pct(candidate),
        "multi_pass_count": _multi_pass_count(candidate),
        "ghost_index": round(float(candidate.ghost_index), 3),
        "persistence": round(float(candidate.temporal_persistence), 3),
        "line_count": int(candidate.line_count),
        "ortho_pairs": int(candidate.ortho_pairs),
        "parallel_pairs": int(candidate.parallel_pairs),
        "png_path": png_rel_path,
        "status": "pending",
    }


def _save_candidates_npz(
    candidates: List[GhostCandidate],
    coord_secret: str,
    ignore_salt: str,
    *,
    out_dir: str = PENDING_DIR,
) -> str:
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
    out_path = os.path.join(out_dir, f"ghost_batch_{stamp}.npz")

    hash_ids = [coord_hash(c.lat, c.lon, ignore_salt)[:16] for c in candidates]
    enc_coords = [encrypt_coords(c.lat, c.lon, coord_secret) for c in candidates]

    # scalars: [ghost_index, persistence, rgb_vis, ndbi, line_count, ortho_pairs, parallel_pairs, tile_index]
    scalars = np.array(
        [
            [
                c.ghost_index,
                c.temporal_persistence,
                c.rgb_visibility,
                c.mean_ndbi,
                float(c.line_count),
                float(c.ortho_pairs),
                float(c.parallel_pairs),
                float(c.tile_index),
            ]
            for c in candidates
        ],
        dtype=np.float32,
    )

    np.savez_compressed(
        out_path,
        hash_ids=np.array(hash_ids),
        encrypted_coords=np.array(enc_coords),
        rgb_patches=np.stack([c.crop_rgb for c in candidates], axis=0),
        cropmark_patches=np.stack([c.crop_cropmark for c in candidates], axis=0),
        ndmi_patches=np.stack([c.crop_ndmi for c in candidates], axis=0),
        persistence_patches=np.stack([c.crop_persistence for c in candidates], axis=0),
        edge_overlays=np.stack([c.crop_edges for c in candidates], axis=0),
        yearly_profiles=np.stack([c.yearly_profile for c in candidates], axis=0),
        years=np.stack([c.years for c in candidates], axis=0),
        scalars=scalars,
    )
    return out_path


def _save_byproducts(
    byproducts: List[ByproductDetection],
    coord_secret: str,
    ignore_salt: str,
    *,
    paleo_csv: str = PALEO_CSV,
    springs_csv: str = SPRINGS_CSV,
) -> Tuple[int, int]:
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    paleo_rows = []
    spring_rows = []

    for bp in byproducts:
        row = {
            "hash_id": coord_hash(bp.lat, bp.lon, ignore_salt)[:16],
            "encrypted_coords": encrypt_coords(bp.lat, bp.lon, coord_secret),
            "tile_index": bp.tile_index,
            "area_px": bp.area_px,
            "persistence": bp.persistence,
            "ndmi_z": bp.ndmi_z,
            "elongation": bp.elongation,
            "detected_at": now_iso,
        }
        if bp.kind == "paleochannel":
            paleo_rows.append(row)
        else:
            spring_rows.append(row)

    append_csv_rows(paleo_csv, BYPRODUCT_FIELDS, paleo_rows)
    append_csv_rows(springs_csv, BYPRODUCT_FIELDS, spring_rows)
    return len(paleo_rows), len(spring_rows)


def _union_bbox(tiles: list) -> Tuple[float, float, float, float]:
    return (
        min(t.bbox[0] for t in tiles),
        min(t.bbox[1] for t in tiles),
        max(t.bbox[2] for t in tiles),
        max(t.bbox[3] for t in tiles),
    )


def run_demo_alert(region: str = DEFAULT_REGION_NAME) -> None:
    """Offline dry-run self-check: renders a synthetic PNG cutout and prints the Telegram alert."""
    rng = np.random.default_rng(42)
    rgb = rng.integers(75, 125, size=(96, 96, 3), dtype=np.uint8)
    cropmark = rng.normal(0.0, 0.5, size=(96, 96)).astype(np.float32)
    ndmi = rng.normal(0.0, 0.5, size=(96, 96)).astype(np.float32)
    pers = np.zeros((96, 96), dtype=np.float32)
    edges = np.zeros((96, 96), dtype=np.uint8)
    edges[28:68, 30:32] = 255
    edges[28:68, 66:68] = 255
    edges[28:30, 30:68] = 255
    edges[66:68, 30:68] = 255
    pers[28:68, 30:68] = 0.85

    png_bytes = render_candidate_png(rgb, cropmark, ndmi, pers, edges)
    # Example synthetic coordinates in Central Anatolia (demo only, not a real site)
    demo_lat, demo_lon = 37.90000, 34.60000
    preview = format_candidate_alert(
        region=region,
        lat=demo_lat,
        lon=demo_lon,
        kind="Geometrik ekin izi",
        size_label="~85×95 m",
        confidence_pct=84,
        multi_pass_count=5,
        pack_count=1,
        pack_target=FIELD_PACK_TARGET,
        html_mode=False,
        redact_coords=os.environ.get("GITHUB_ACTIONS", "").strip().lower() == "true",
    )
    print(f"[DRY_RUN] Sentetik PNG kesiti oluşturuldu ({len(png_bytes)} byte).")
    send_telegram_photo(preview, photo_bytes=png_bytes, dry_run=True, preview_text=preview)


def run_batch(
    *,
    dry_run_override: Optional[bool] = None,
    data_repo_override: Optional[str] = None,
    batch_tiles_override: Optional[int] = None,
    region_override: Optional[str] = None,
) -> None:
    client_id = os.environ["CDSE_CLIENT_ID"]
    client_secret = os.environ["CDSE_CLIENT_SECRET"]
    coord_secret = require_secret(os.environ.get("COORD_SECRET", "").strip(), "COORD_SECRET")
    # GitHub Actions passes an unset secret as "", so a plain .get() default never kicks in.
    ignore_salt = require_secret(
        os.environ.get("IGNORE_SALT", "").strip() or coord_secret, "IGNORE_SALT"
    )

    tile_km = float(os.environ.get("TILE_KM", "2.0"))
    batch_tiles = (
        int(batch_tiles_override)
        if batch_tiles_override is not None
        else int(os.environ.get("BATCH_TILES", "5"))
    )
    num_years = int(os.environ.get("STACK_YEARS", "5"))
    dry_run = (
        bool(dry_run_override)
        if dry_run_override is not None
        else os.environ.get("DRY_RUN", "").strip().lower() in {"1", "true", "yes"}
    )
    region_name = (
        region_override
        if region_override is not None
        else (os.environ.get("REGION_NAME", "").strip() or DEFAULT_REGION_NAME)
    )
    data_repo_dir = (
        data_repo_override
        if data_repo_override is not None
        else os.environ.get("DATA_REPO_DIR", "").strip()
    )
    store: Optional[PrivateDataStore] = PrivateDataStore(data_repo_dir) if data_repo_dir else None
    state = store.load_state() if store is not None else None

    corridors_raw = os.environ.get("TARGET_CORRIDORS", "").strip()
    if corridors_raw:
        corridors = parse_corridors(corridors_raw)
        tiles = generate_corridor_tiles(corridors, tile_km=tile_km)
        cursor_file = CORRIDOR_CURSOR_FILE
        cursor_key = "corridors"
        # Keyed HMAC: ties the cursor to this exact tile list without revealing the corridors.
        spec = json.dumps({"corridors": corridors, "tile_km": tile_km}, sort_keys=True)
        fingerprint = hmac.new(coord_secret.encode("utf-8"), spec.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
        print(f"Corridor mode: {len(corridors)} corridors.")
    else:
        tiles = generate_grid_tiles(parse_bbox(os.environ.get("TARGET_BBOX", "")), tile_km=tile_km)
        cursor_file, cursor_key, fingerprint = CURSOR_FILE, "grid", ""
    total_tiles = len(tiles)
    if total_tiles == 0:
        raise ValueError("Tile list is empty: check TARGET_CORRIDORS width/end exclusions or TARGET_BBOX.")

    if store is not None:
        start_idx = store.get_cursor(cursor_key, fingerprint)
    else:
        start_idx = load_cursor(cursor_file, fingerprint)

    if start_idx >= total_tiles:
        print(f"Full grid sweep complete ({total_tiles} tiles). Wrapping cursor back to 0.")
        start_idx = 0

    batch = tiles[start_idx : start_idx + batch_tiles]
    years = target_years(num_years=num_years)
    years_key = "-".join(str(y) for y in years)
    print(
        f"Starting Subsurface Ghost Hunter: tiles {start_idx}..{start_idx + len(batch) - 1} "
        f"(total={total_tiles}), years={years}"
    )

    # 0-PU CDSE OData catalog check for new cloud-free Sentinel-2 passes over this batch AOI.
    # Transient failures return None and never permanently reject any scene.
    recent_scenes = fetch_recent_clear_scenes(_union_bbox(batch), days_back=10, max_cloud_cover=20.0)
    unseen_scenes: List[dict] = []
    if recent_scenes is None:
        print("CDSE catalog check unavailable; continuing without pass counter update.")
    else:
        for sc in recent_scenes:
            s_key = f"s2:{sc['scene_id']}"
            if store is None or state is None or not store.is_scene_processed(state, s_key):
                unseen_scenes.append(sc)
        print(f"CDSE catalog: {len(recent_scenes)} recent clear scenes ({len(unseen_scenes)} new).")

    auth = CdseAuth(client_id, client_secret)
    all_candidates: List[GhostCandidate] = []
    all_byproducts: List[ByproductDetection] = []
    total_vetos: dict[str, int] = {}
    next_cursor = start_idx
    batch_error = None
    osm_unavailable = 0
    tiles_scanned = 0

    # One Overpass request for the whole batch; failure only means analysing without OSM masks.
    ways, osm_status = fetch_osm_ways([tile.bbox for tile in batch])
    if ways is None:
        print(f"OSM masks unavailable for this batch ({osm_status}); continuing without them.")

    for tile in batch:
        tile_scene_key = f"tile:{tile.index}:years:{years_key}"
        if store is not None and state is not None and store.is_scene_processed(state, tile_scene_key):
            print(f"Tile #{tile.index}: already processed for {years_key}, skipping.")
            next_cursor = tile.index + 1
            continue

        try:
            got_years, stack, transform = fetch_multiyear_stack(auth, tile.bbox, years, size=256)
            if transform is None or len(got_years) < 3:
                print(f"Tile #{tile.index}: too few clear seasons ({len(got_years)}), skipping.")
                tile_cands = 0
            else:
                if ways is None:
                    osm_unavailable += 1
                    infra_mask = settlement_mask = None
                else:
                    infra_mask = rasterize_infra(ways, transform, stack.shape[-2:])
                    settlement_mask = rasterize_settlement(ways, transform, stack.shape[-2:])
                cands, bps, vetos = analyze_multiyear_tile(
                    tile.index,
                    got_years,
                    stack,
                    transform,
                    infra_mask=infra_mask,
                    settlement_mask=settlement_mask,
                )
                all_candidates.extend(cands)
                all_byproducts.extend(bps)
                for k, v in vetos.items():
                    total_vetos[k] = total_vetos.get(k, 0) + v
                tile_cands = len(cands)
                print(
                    f"Tile #{tile.index}: stacked {len(got_years)} seasons -> "
                    f"{len(cands)} ghost candidates, {len(bps)} byproducts."
                )
            tiles_scanned += 1
            next_cursor = tile.index + 1
            if store is not None and state is not None:
                store.mark_scene_processed(
                    state,
                    tile_scene_key,
                    tile_index=tile.index,
                    candidates_found=tile_cands,
                )
        except CdseApiError as err:
            # Never mark failed tiles in state so the next scheduled run retries them.
            batch_error = f"CDSE API failure on tile #{tile.index}: {err}"
            break
        except Exception as err:
            # Message text is not logged: public Actions logs must never carry derived geometry.
            batch_error = f"Analysis failure on tile #{tile.index}: {err.__class__.__name__}"
            break
        finally:
            gc.collect()

    if batch_error:
        print(f"{batch_error}. Stopping batch; cursor stays at tile #{next_cursor}.")

    all_candidates.sort(key=lambda c: -c.ghost_index)
    print(
        f"Batch summary: candidates={len(all_candidates)}, byproducts={len(all_byproducts)}, "
        f"vetos={total_vetos}, osm_unavailable_tiles={osm_unavailable}"
    )

    if dry_run:
        print("[DRY_RUN] Nothing written to disk.")
        if all_candidates:
            top = all_candidates[0]
            preview = format_candidate_alert(
                region=region_name,
                lat=top.lat,
                lon=top.lon,
                kind=_candidate_kind(top),
                size_label=_estimate_size_label(top),
                confidence_pct=_candidate_confidence_pct(top),
                multi_pass_count=_multi_pass_count(top),
                pack_count=(store.pending_count() + 1) if store is not None else 1,
                html_mode=False,
                redact_coords=os.environ.get("GITHUB_ACTIONS", "").strip().lower() == "true",
            )
            send_telegram_photo(preview, dry_run=True, preview_text=preview)
        if batch_error:
            sys.exit(2)
        return

    if next_cursor == start_idx and not unseen_scenes:
        if batch_error:
            sys.exit(2)
        return

    # Save outputs strictly inside the private data repo when configured.
    if store is not None and state is not None:
        new_records: List[Dict[str, Any]] = []
        png_map: Dict[str, bytes] = {}
        for cand in all_candidates:
            cid = coord_hash(cand.lat, cand.lon, ignore_salt)[:16]
            rel_png = f"candidates/png/{cid}.png"
            png_bytes = render_candidate_png(
                cand.crop_rgb,
                cand.crop_cropmark,
                cand.crop_ndmi,
                cand.crop_persistence,
                cand.crop_edges,
                out_path=store.root / rel_png,
            )
            png_map[cid] = png_bytes
            new_records.append(
                build_candidate_record(
                    cand,
                    cand_id=cid,
                    region=region_name,
                    png_rel_path=rel_png,
                )
            )

        added_records = store.append_candidates(new_records)
        if all_candidates:
            _save_candidates_npz(
                all_candidates,
                coord_secret,
                ignore_salt,
                out_dir=str(store.pending_dir),
            )

        paleo_n, spring_n = _save_byproducts(
            all_byproducts,
            coord_secret,
            ignore_salt,
            paleo_csv=str(store.root / "paleochannels.csv"),
            springs_csv=str(store.root / "subsurface_springs.csv"),
        )
        append_csv_rows(
            str(store.root / "run_log.csv"),
            RUN_LOG_FIELDS,
            [
                {
                    "run_date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"),
                    "tile_start": start_idx,
                    "tile_end": max(start_idx, next_cursor - 1),
                    "candidates": len(all_candidates),
                    "paleochannels": paleo_n,
                    "springs": spring_n,
                    "veto_built_up": total_vetos.get("BUILT_UP", 0),
                    "veto_surface_visible": total_vetos.get("SURFACE_VISIBLE", 0),
                    "veto_ephemeral": total_vetos.get("EPHEMERAL", 0),
                    "veto_no_geometry": total_vetos.get("NO_GEOMETRY", 0),
                    "veto_low_ghost": total_vetos.get("LOW_GHOST_INDEX", 0),
                }
            ],
        )

        # Mark newly observed cloud-free Sentinel-2 passes only when the scan completed cleanly.
        recorded_clear_passes = 0
        if batch_error is None:
            for sc in unseen_scenes:
                store.mark_scene_processed(
                    state,
                    f"s2:{sc['scene_id']}",
                    sensing_date=sc.get("sensing_date", ""),
                    cloud_cover=sc.get("cloud_cover"),
                )
                recorded_clear_passes += 1

        store.set_cursor(state, cursor_key, next_cursor, fingerprint)
        store.record_run(
            state,
            clear_passes=recorded_clear_passes,
            tiles_scanned=tiles_scanned,
            candidates_found=len(added_records),
            status="partial" if batch_error else "ok",
        )
        store.save_state(state)

        # Instant Telegram photo alerts ONLY for newly detected strong candidates.
        pending_total = store.pending_count()
        for idx, rec in enumerate(added_records):
            pack_num = max(1, pending_total - len(added_records) + idx + 1)
            caption = format_candidate_alert(
                region=rec["region"],
                lat=rec["lat"],
                lon=rec["lon"],
                kind=rec["kind"],
                size_label=rec["size_label"],
                confidence_pct=rec["confidence_pct"],
                multi_pass_count=rec["multi_pass_count"],
                pack_count=pack_num,
                pack_target=FIELD_PACK_TARGET,
                html_mode=True,
                redact_coords=False,
            )
            send_telegram_photo(
                caption,
                photo_bytes=png_map.get(rec["id"]),
                parse_mode="HTML",
                dry_run=False,
            )
    else:
        # Legacy local mode (no DATA_REPO_DIR configured): save encrypted batches locally.
        if all_candidates:
            out_npz = _save_candidates_npz(all_candidates, coord_secret, ignore_salt)
            print(f"Saved: {out_npz} ({len(all_candidates)} ghost candidates)")
        paleo_n, spring_n = _save_byproducts(all_byproducts, coord_secret, ignore_salt)
        append_csv_rows(
            RUN_LOG_CSV,
            RUN_LOG_FIELDS,
            [
                {
                    "run_date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"),
                    "tile_start": start_idx,
                    "tile_end": max(start_idx, next_cursor - 1),
                    "candidates": len(all_candidates),
                    "paleochannels": paleo_n,
                    "springs": spring_n,
                    "veto_built_up": total_vetos.get("BUILT_UP", 0),
                    "veto_surface_visible": total_vetos.get("SURFACE_VISIBLE", 0),
                    "veto_ephemeral": total_vetos.get("EPHEMERAL", 0),
                    "veto_no_geometry": total_vetos.get("NO_GEOMETRY", 0),
                    "veto_low_ghost": total_vetos.get("LOW_GHOST_INDEX", 0),
                }
            ],
        )
        save_cursor(cursor_file, next_cursor, fingerprint)

    if batch_error:
        sys.exit(2)


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Subsurface Ghost Hunter cloud scanner")
    parser.add_argument("--dry-run", action="store_true", help="Run without writing files or sending Telegram")
    parser.add_argument(
        "--demo-alert",
        action="store_true",
        help="Offline dry-run preview of the instant Turkish Telegram alert + PNG cutout",
    )
    parser.add_argument("--data-repo", default=None, help="Path to private data repository checkout")
    parser.add_argument("--batch-tiles", type=int, default=None, help="Number of 2x2 km tiles to scan")
    parser.add_argument("--region-name", default=None, help="Human-readable region label for Telegram alerts")
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    try:
        if args.demo_alert:
            run_demo_alert(region=args.region_name or os.environ.get("REGION_NAME", "").strip() or DEFAULT_REGION_NAME)
        else:
            run_batch(
                dry_run_override=True if args.dry_run else None,
                data_repo_override=args.data_repo,
                batch_tiles_override=args.batch_tiles,
                region_override=args.region_name,
            )
    except (CdseApiError, ValueError, KeyError) as exc:
        print(f"ERROR: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"ERROR: {exc.__class__.__name__}", file=sys.stderr)
        sys.exit(1)
