"""
Pre-registered backtest of pipeline.heritage_watch on known events (0 PU).

Year t = event_year (August-September) against t-1..t-5, with the production verify_center / evaluate chain.
Decision rule, fixed before the first live run: at z = 3.0 the top K=5 alerts by score must contain
>= 60 % of the damaged sites and at most 1 undamaged site. Unscored sites count as not detected.
The z sweep is descriptive: a threshold picked from it is fitted to these same events.

Labels and per-site results stay in the private data repo; the console never gets coordinates.

Usage: python -m benchmarks.heritage_watch_backtest --events data_repo/backtest_events.json \\
           --out data_repo/backtest_results.json
Sites already in --out without an error are not fetched again; delete the file after a code change.
"""
import argparse
import datetime
import json
import logging
import sys
import time
import warnings
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from core.data_store import _atomic_write_json, utc_now_iso
from pipeline import heritage_watch as hw

THRESHOLDS = (2.0, 2.5, 3.0, 3.5)
K = 5
MIN_RECALL = 0.60
MAX_FP = 1


def score_event(event: Dict, fetch_fn: Callable, dem_fn: Callable) -> Dict:
    started = time.monotonic()
    row = {k: event[k] for k in ("label", "damaged", "event_year")}
    row.update(center_verified=False, dome_height_m=None, fwhm_m=None, n_prior_years=0, n_curr_scenes=0,
               z_bsi=None, z_ndvi=None, max_z_bsi=None, max_z_ndvi=None, score=0.0, alerted=False,
               status="B2_CANDIDATE")
    try:
        lat, lon = float(event["lat"]), float(event["lon"])
        center = hw.verify_center(*dem_fn(lat, lon), lat, lon)
        if center:
            row.update(center_verified=True, dome_height_m=center["height_m"], fwhm_m=round(center["fwhm_m"], 1))
            year, spans = hw.windows(datetime.date(int(event["event_year"]), 12, 1))
            scenes = {y: fetch_fn(center["lat"], center["lon"], *span) for y, span in spans.items()}
            current = scenes.pop(year)
            res = hw.evaluate(current, scenes, center["fwhm_m"])
            row.update(n_prior_years=res["n_prior_years"], n_curr_scenes=res["n_current"], z_bsi=res["z_bsi"],
                       z_ndvi=res["z_ndvi"], score=res["score"], alerted=res["alert"], status=res["status"])
            for k in ("bsi", "ndvi"):  # largest single-scene z, sign kept; alerts use the confirmed z above
                row[f"max_z_{k}"] = max(res.get(f"scene_z_{k}", []), key=abs, default=None)
    except Exception as exc:  # class name only: messages may carry URLs or coordinates
        row.update(status="ERROR", error=exc.__class__.__name__)
    row["elapsed_s"] = round(time.monotonic() - started, 1)
    return row


def sweep(rows: Sequence[Dict]) -> List[Dict]:
    positives = sum(bool(r["damaged"]) for r in rows)
    out = []
    for z in THRESHOLDS:
        alerts = sorted((r for r in rows if r["score"] >= z), key=lambda r: -r["score"])
        tp_k = sum(bool(r["damaged"]) for r in alerts[:K])
        fp_k = len(alerts[:K]) - tp_k
        tp = sum(bool(r["damaged"]) for r in alerts)
        recall = tp_k / positives if positives else 0.0
        out.append(dict(z=z, tp=tp, fp=len(alerts) - tp, tp_k=tp_k, fp_k=fp_k, positives=positives,
                        negatives=len(rows) - positives, recall_k=round(recall, 2),
                        passes=recall >= MIN_RECALL and fp_k <= MAX_FP))
    return out


def report(rows: Sequence[Dict]) -> None:
    def show(v):
        return "-" if v is None else f"{v:+.2f}" if isinstance(v, float) else str(v)

    cols = ("center_verified", "n_prior_years", "n_curr_scenes", "z_bsi", "z_ndvi", "max_z_bsi", "max_z_ndvi")
    print(f"{'site':<18}{'center':>7}{'yrs':>4}{'scn':>4}{'z_bsi':>8}{'z_ndvi':>8}{'max_bsi':>8}{'max_ndvi':>9}"
          f"{'alert':>7}{'sec':>8}  status")
    for damaged, title in ((True, "POSITIVES (damaged)"), (False, "NEGATIVES (undamaged)")):
        print(f"-- {title}")
        for r in rows:
            if bool(r["damaged"]) == damaged:
                center, yrs, scn, zb, zn, mb, mn = (r[c] for c in cols)
                print(f"{r['label'][:17]:<18}{'yes' if center else 'NO':>7}{yrs:>4}{scn:>4}{show(zb):>8}{show(zn):>8}"
                      f"{show(mb):>8}{show(mn):>9}{'YES' if r['alerted'] else 'no':>7}{r['elapsed_s']:>8.1f}"
                      f"  {r['status']}")
    total = sum(r["elapsed_s"] for r in rows)
    print(f"\nSites {len(rows)} | total {total:.0f} s | mean {total / max(len(rows), 1):.1f} s/site")
    print(f"\n{'z':>4} {'recall@K5':>10} {'FP@K5':>6} {'all TP':>7} {'all FP':>7}  rule")
    for s in sweep(rows):
        print(f"{s['z']:>4.1f} {s['tp_k']}/{s['positives']} {s['recall_k']:>5.0%} {s['fp_k']:>6} {s['tp']:>7} "
              f"{s['fp']:>7}  {'PASS' if s['passes'] else 'FAIL'}")
    verdict = next(s for s in sweep(rows) if s["z"] == hw.Z_THRESHOLD)
    print(f"\nPre-registered verdict at z={hw.Z_THRESHOLD}: {'PASS' if verdict['passes'] else 'FAIL'} "
          f"(recall >= {MIN_RECALL:.0%} and FP <= {MAX_FP} within K={K})")


def run(events: Sequence[Dict], out_path: Path, fetch_fn: Callable = hw.fetch_scenes,
        dem_fn: Callable = hw.site_dem) -> List[Dict]:
    out_path = Path(out_path)
    old = json.loads(out_path.read_text(encoding="utf-8"))["results"] if out_path.exists() else []
    done = {r["label"]: r for r in old if r["status"] != "ERROR"}
    rows = []
    for i, event in enumerate(events, 1):
        row = done.get(event["label"]) or score_event(event, fetch_fn, dem_fn)
        rows.append(row)
        _atomic_write_json(out_path, {"updated_at": utc_now_iso(), "z_threshold": hw.Z_THRESHOLD,
                                      "results": rows, "sweep": sweep(rows)})
        print(f"[{i}/{len(events)}] {row['status']} {row['elapsed_s']:.0f} s", flush=True)
    report(rows)
    return rows


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Class C heritage watch backtest (0 PU)")
    p.add_argument("--events", default="data_repo/backtest_events.json")
    p.add_argument("--out", default="data_repo/backtest_results.json")
    args = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    logging.getLogger("rasterio").setLevel(logging.CRITICAL)
    warnings.simplefilter("ignore", RuntimeWarning)
    try:
        rows = run(json.loads(Path(args.events).read_text(encoding="utf-8"))["events"], Path(args.out))
    except Exception as exc:
        print(f"ERROR: {exc.__class__.__name__}", file=sys.stderr)
        return 1
    return 1 if any(r["status"] == "ERROR" for r in rows) else 0


if __name__ == "__main__":
    raise SystemExit(main())
