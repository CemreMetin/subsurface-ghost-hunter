import datetime
import gc
import hashlib
import hmac
import json
import os
import sys
from typing import List

import numpy as np

from core.crypto import coord_hash, encrypt_coords, require_secret
from core.notifier import send_telegram_summary
from core.state import append_csv_rows, load_cursor, save_cursor
from pipeline.cdse import CdseApiError, CdseAuth, fetch_multiyear_stack, target_years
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


def _save_candidates_npz(
    candidates: List[GhostCandidate],
    coord_secret: str,
    ignore_salt: str,
) -> str:
    os.makedirs(PENDING_DIR, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
    out_path = os.path.join(PENDING_DIR, f"ghost_batch_{stamp}.npz")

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
) -> tuple[int, int]:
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

    append_csv_rows(PALEO_CSV, BYPRODUCT_FIELDS, paleo_rows)
    append_csv_rows(SPRINGS_CSV, BYPRODUCT_FIELDS, spring_rows)
    return len(paleo_rows), len(spring_rows)


def run_batch() -> None:
    client_id = os.environ["CDSE_CLIENT_ID"]
    client_secret = os.environ["CDSE_CLIENT_SECRET"]
    coord_secret = require_secret(os.environ.get("COORD_SECRET", "").strip(), "COORD_SECRET")
    # GitHub Actions passes an unset secret as "", so a plain .get() default never kicks in.
    ignore_salt = require_secret(
        os.environ.get("IGNORE_SALT", "").strip() or coord_secret, "IGNORE_SALT"
    )

    tile_km = float(os.environ.get("TILE_KM", "2.0"))
    batch_tiles = int(os.environ.get("BATCH_TILES", "5"))
    num_years = int(os.environ.get("STACK_YEARS", "5"))
    dry_run = os.environ.get("DRY_RUN", "").strip().lower() in {"1", "true", "yes"}

    corridors_raw = os.environ.get("TARGET_CORRIDORS", "").strip()
    if corridors_raw:
        corridors = parse_corridors(corridors_raw)
        tiles = generate_corridor_tiles(corridors, tile_km=tile_km)
        cursor_file = CORRIDOR_CURSOR_FILE
        # Keyed HMAC: ties the cursor to this exact tile list without revealing the corridors.
        spec = json.dumps({"corridors": corridors, "tile_km": tile_km}, sort_keys=True)
        fingerprint = hmac.new(coord_secret.encode("utf-8"), spec.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
        print(f"Corridor mode: {len(corridors)} corridors.")
    else:
        tiles = generate_grid_tiles(parse_bbox(os.environ.get("TARGET_BBOX", "")), tile_km=tile_km)
        cursor_file, fingerprint = CURSOR_FILE, ""
    total_tiles = len(tiles)
    if total_tiles == 0:
        raise ValueError("Tile list is empty: check TARGET_CORRIDORS width/end exclusions or TARGET_BBOX.")
    start_idx = load_cursor(cursor_file, fingerprint)

    if start_idx >= total_tiles:
        print(f"Full grid sweep complete ({total_tiles} tiles). Wrapping cursor back to 0.")
        start_idx = 0

    batch = tiles[start_idx : start_idx + batch_tiles]
    years = target_years(num_years=num_years)
    print(
        f"Starting Subsurface Ghost Hunter: tiles {start_idx}..{start_idx + len(batch) - 1} "
        f"(total={total_tiles}), years={years}"
    )

    auth = CdseAuth(client_id, client_secret)
    all_candidates: List[GhostCandidate] = []
    all_byproducts: List[ByproductDetection] = []
    total_vetos: dict[str, int] = {}
    next_cursor = start_idx
    batch_error = None
    osm_unavailable = 0

    # One Overpass request for the whole batch; failure only means analysing without OSM masks.
    ways, osm_status = fetch_osm_ways([tile.bbox for tile in batch])
    if ways is None:
        print(f"OSM masks unavailable for this batch ({osm_status}); continuing without them.")

    for tile in batch:
        try:
            got_years, stack, transform = fetch_multiyear_stack(auth, tile.bbox, years, size=256)
            if transform is None or len(got_years) < 3:
                print(f"Tile #{tile.index}: too few clear seasons ({len(got_years)}), skipping.")
            else:
                if ways is None:
                    osm_unavailable += 1
                    infra_mask = settlement_mask = None
                else:
                    infra_mask = rasterize_infra(ways, transform, stack.shape[-2:])
                    settlement_mask = rasterize_settlement(ways, transform, stack.shape[-2:])
                cands, bps, vetos = analyze_multiyear_tile(
                    tile.index, got_years, stack, transform,
                    infra_mask=infra_mask, settlement_mask=settlement_mask,
                )
                all_candidates.extend(cands)
                all_byproducts.extend(bps)
                for k, v in vetos.items():
                    total_vetos[k] = total_vetos.get(k, 0) + v
                print(
                    f"Tile #{tile.index}: stacked {len(got_years)} seasons -> "
                    f"{len(cands)} ghost candidates, {len(bps)} byproducts."
                )
            next_cursor = tile.index + 1
        except CdseApiError as err:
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
        if batch_error:
            sys.exit(2)
        return

    if next_cursor == start_idx:
        if batch_error:
            sys.exit(2)
        return

    out_npz = None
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
                "tile_end": next_cursor - 1,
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

    summary = (
        f"🏺 *Subsurface Ghost Hunter Summary*\n"
        f"Tiles scanned: `{start_idx}-{next_cursor - 1}` / `{total_tiles}`\n"
        f"👻 New Ghost Candidates: `{len(all_candidates)}`\n"
        f"🌊 Paleochannels: `{paleo_n}` | 💧 Subsurface Springs: `{spring_n}`\n"
    )
    if out_npz:
        summary += "\nSunday review ready: `git pull && python triage.py`"
    if batch_error:
        summary += "\n⚠️ Batch stopped early on a CDSE/analysis error; see the Actions log."
    send_telegram_summary(summary)
    if batch_error:
        sys.exit(2)


if __name__ == "__main__":
    try:
        run_batch()
    except (CdseApiError, ValueError, KeyError) as exc:
        print(f"ERROR: {exc.__class__.__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"ERROR: {exc.__class__.__name__}", file=sys.stderr)
        sys.exit(1)
