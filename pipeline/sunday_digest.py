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
import os
import sys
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
                    "region": cand.get("region", "Niğde / Orta Anadolu"),
                    "kind": cand.get("kind", "Geometrik ekin izi"),
                    "confidence_pct": int(cand.get("confidence_pct", 0)),
                    "size_label": cand.get("size_label", ""),
                }
            )

    new_candidates.sort(key=lambda item: -int(item.get("confidence_pct", 0)))
    return new_candidates, clear_passes, pending_count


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
    date_label = format_tr_day_month(now.astimezone(TR_TZ))
    message = format_weekly_digest(
        date_label=date_label,
        new_candidates=new_candidates,
        clear_passes_scanned=clear_passes,
        pending_count=pending_count,
        pack_target=FIELD_PACK_TARGET,
        html_mode=not dry_run,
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
