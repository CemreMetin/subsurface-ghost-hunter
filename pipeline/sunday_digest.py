"""
Weekly Sunday 12:00 TR Telegram digest for Subsurface Ghost Hunter.

Reads lightweight JSON state and candidate metadata from the private data repository
(`data_repo/`), summarizes the last 7 days in plain Turkish, and sends a calm weekly update.
Never logs raw coordinates.

Usage:
  python -m pipeline.sunday_digest --data-repo data_repo --dry-run
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.data_store import FIELD_PACK_TARGET, PrivateDataStore
from core.notifier import format_tr_day_month, format_weekly_digest, send_telegram_summary

TR_TZ = datetime.timezone(datetime.timedelta(hours=3))


def _parse_iso_utc(raw: str) -> Optional[datetime.datetime]:
    if not raw:
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone.utc)


def collect_weekly_metrics(
    store: PrivateDataStore,
    *,
    days: int = 7,
    now_utc: Optional[datetime.datetime] = None,
) -> Tuple[List[Dict[str, Any]], int, int]:
    """Return `(new_candidates, clear_passes_scanned, pending_count)` for the last `days` days."""
    now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(days=max(1, int(days)))

    state = store.load_state()
    candidates = store.load_candidates()

    clear_passes = 0
    for run in state.get("recent_runs", []):
        run_dt = _parse_iso_utc(str(run.get("run_at", "")))
        if run_dt is not None and run_dt >= cutoff:
            clear_passes += int(run.get("clear_passes", 0))

    new_candidates: List[Dict[str, Any]] = []
    pending_count = 0
    for cand in candidates:
        if cand.get("status", "pending") == "pending":
            pending_count += 1
        det_dt = _parse_iso_utc(str(cand.get("detected_at", "")))
        if det_dt is not None and det_dt >= cutoff:
            # Strip raw coordinates from the digest summary payload.
            new_candidates.append(
                {
                    "id": cand.get("id", ""),
                    "cell": cand.get("cell", ""),
                    "region": cand.get("region", "Niğde / Orta Anadolu"),
                    "kind": cand.get("kind", "Geometrik ekin izi"),
                    "confidence_pct": int(cand.get("confidence_pct", 0)),
                    "size_label": cand.get("size_label", ""),
                    "status": cand.get("status", "pending"),
                }
            )

    new_candidates.sort(key=lambda item: -int(item.get("confidence_pct", 0)))
    return new_candidates, clear_passes, pending_count


def _read_json_safe(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def collect_extra_digest_stats(
    store: PrivateDataStore,
    *,
    days: int = 7,
    now_utc: Optional[datetime.datetime] = None,
) -> Dict[str, Any]:
    """Collect coordinate-free operational progress for the Sunday briefing."""
    now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(days=max(1, int(days)))

    state = store.load_state()
    candidates = store.load_candidates()

    cells_scanned_week = 0
    for run in state.get("recent_runs", []):
        run_dt = _parse_iso_utc(str(run.get("run_at", "")))
        if run_dt is not None and run_dt >= cutoff:
            cells_scanned_week += int(run.get("tiles_scanned", 0))

    flagged_count = sum(1 for c in candidates if str(c.get("status", "")).lower() == "flagged")

    # Active province progress from coverage_grid.json + state.json cell:* keys
    province_progress = None
    grid = _read_json_safe(store.root / "coverage_grid.json")
    if isinstance(grid, dict):
        done_cells = {
            k.split(":", 1)[1]
            for k in state.get("processed_scenes", {})
            if isinstance(k, str) and k.startswith("cell:")
        }
        surveyed_statuses = {"DONE", "DONE_V81", "DEM_DONE"}
        for prov in grid.get("provinces", []):
            cells = prov.get("cells", [])
            if not cells:
                continue
            done_n = sum(
                1
                for c in cells
                if str(c.get("status", "")).upper() in surveyed_statuses or c.get("code") in done_cells
            )
            if 0 <= done_n < len(cells):
                name = prov.get("province") or prov.get("name") or prov.get("prefix", "")
                province_progress = f"{name} {done_n} / {len(cells)} hücre"
                break

    # Heritage Watch (Class C) summary
    heritage_summary = None
    km = _read_json_safe(store.root / "known_mounds.json")
    hs = _read_json_safe(store.root / "heritage" / "status.json")
    if isinstance(km, dict) and isinstance(hs, dict):
        total_mounds = len(km.get("sites", []))
        checked_n = len(hs)
        if total_mounds > 0:
            heritage_summary = f"{checked_n} / {total_mounds} tescilli höyük tarandı"

    return {
        "cells_scanned_week": cells_scanned_week,
        "province_progress": province_progress,
        "heritage_summary": heritage_summary,
        "flagged_count": flagged_count,
    }


def run_digest(
    *,
    data_repo_dir: str,
    days: int = 7,
    dry_run: bool = False,
    now_utc: Optional[datetime.datetime] = None,
) -> str:
    now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    store = PrivateDataStore(data_repo_dir)
    new_candidates, clear_passes, pending_count = collect_weekly_metrics(
        store, days=days, now_utc=now
    )
    extra = collect_extra_digest_stats(store, days=days, now_utc=now)
    date_label = format_tr_day_month(now.astimezone(TR_TZ))
    message = format_weekly_digest(
        date_label=date_label,
        new_candidates=new_candidates,
        clear_passes_scanned=clear_passes,
        pending_count=pending_count,
        pack_target=FIELD_PACK_TARGET,
        html_mode=not dry_run,
        **extra,
    )
    send_telegram_summary(message, parse_mode="HTML", dry_run=dry_run)
    return message


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Copernicus Sunday 12:00 TR weekly Telegram digest")
    parser.add_argument(
        "--data-repo",
        default=os.environ.get("DATA_REPO_DIR", "data_repo"),
        help="Path to private data repository checkout (default: data_repo)",
    )
    parser.add_argument("--days", type=int, default=7, help="Lookback window in days (default: 7)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print digest message without sending to Telegram",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    args = _parse_args()
    env_dry = os.environ.get("DRY_RUN", "").strip().lower() in {"1", "true", "yes"}
    try:
        run_digest(
            data_repo_dir=args.data_repo,
            days=args.days,
            dry_run=bool(args.dry_run or env_dry),
        )
    except Exception as exc:
        print(f"ERROR: {exc.__class__.__name__}", file=sys.stderr)
        sys.exit(1)
