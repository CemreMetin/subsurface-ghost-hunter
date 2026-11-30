"""
Experiment S6 (pre-registered in journal/research/results_ledger.md): GLO-30 candidates kept only where FABDEM also
sees a mound, at a fixed budget of 2 candidates / 100 km2.
  python -m benchmarks.s6_intersection
"""
import json
import math

from benchmarks.s1_bare_soil import dist_m
from benchmarks.s2_candidate_budget import MATCH_M, OUT, log, positives
from benchmarks.s3_rerank import NIGDE, bboxes
from benchmarks.s4_fabdem import load_fabdem
from benchmarks.s5_detrend import PROD, hits

BUDGET = 2


def intersect(a, b):
    return [c for c in a if any(dist_m((c["lat"], c["lon"]), (f["lat"], f["lon"])) <= MATCH_M for f in b)]


def main() -> None:
    from pipeline.dem import find_mounds_in_array, find_plain_mounds
    rows = []
    for code, bb in bboxes().items():
        area = (bb[3] - bb[1]) * 111.32 * (bb[2] - bb[0]) * 111.32 * math.cos(math.radians((bb[1] + bb[3]) / 2))
        k = max(1, round(BUDGET * area / 100))
        pos = positives(bb)
        a = sorted(find_plain_mounds(bb, **PROD), key=lambda m: -m["prominence_z"])
        dem, tr = load_fabdem(bb)
        b = intersect(a, find_mounds_in_array(dem, tr, bb, **PROD))
        row = dict(cell=code, group="nigde" if code in NIGDE else "outside", K=k, positives=len(pos),
                   A_cands=len(a), B_cands=len(b), A_hits=len(hits(a[:k], pos)), B_hits=len(hits(b[:k], pos)))
        rows.append(row)
        log(str(row))
    (OUT / "s6_result.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    for g in ("outside", "nigde"):
        rs = [r for r in rows if r["group"] == g]
        s = {k: sum(r[k] for r in rs) for k in ("positives", "A_cands", "B_cands", "A_hits", "B_hits")}
        log(f"{g}: {s}")


if __name__ == "__main__":
    main()
