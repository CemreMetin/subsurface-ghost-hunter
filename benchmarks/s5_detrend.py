"""
Experiment S5 (pre-registered in journal/research/results_ledger.md): plane-detrended plain level vs production.
  python -m benchmarks.s5_detrend
"""
import json

from benchmarks.s1_bare_soil import dist_m
from benchmarks.s2_candidate_budget import MATCH_M, OUT, log, positives
from benchmarks.s3_rerank import NIGDE, bboxes

PROD = dict(min_height_m=3.5, max_height_m=25, max_plain_sd_m=3.0, max_slope_deg=18.5, top_n=None,
            min_dome_px=6, max_elongation=2.5, min_fill_ratio=0.08)


def hits(cands, pos):
    return [p["name"] for p in pos if any(dist_m((p["lat"], p["lon"]), (c["lat"], c["lon"])) <= MATCH_M for c in cands)]


def main() -> None:
    from pipeline.dem import find_plain_mounds
    rows = []
    for code, bb in bboxes().items():
        pos = positives(bb)
        a = find_plain_mounds(bb, **PROD)
        b = find_plain_mounds(bb, detrend=True, **PROD)
        ha, hb = hits(a, pos), hits(b, pos)
        row = dict(cell=code, group="nigde" if code in NIGDE else "outside", positives=len(pos), prod_cands=len(a),
                   detrend_cands=len(b), prod_hits=len(ha), detrend_hits=len(hb), gained=sorted(set(hb) - set(ha)),
                   lost=sorted(set(ha) - set(hb)))
        rows.append(row)
        log(str(row))
    (OUT / "s5_result.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for g in ("outside", "nigde"):
        rs = [r for r in rows if r["group"] == g]
        P, ha, hb = (sum(r[k] for r in rs) for k in ("positives", "prod_hits", "detrend_hits"))
        ca, cb = sum(r["prod_cands"] for r in rs), sum(r["detrend_cands"] for r in rs)
        log(f"{g}: positives {P} | recall prod {ha} -> detrend {hb} | candidates {ca} -> {cb} (+{(cb - ca) / max(ca, 1):.0%})")


if __name__ == "__main__":
    main()
