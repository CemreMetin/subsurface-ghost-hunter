"""
Experiment S3 (pre-registered in journal/research/results_ledger.md): does the Aug-Sep spectral score move known
mounds up the DEM candidate list? Ranking A = prominence_z; ranking B = rank sum of prominence_z and spectral score.

  python -m benchmarks.s3_rerank
"""
import json
import math
from typing import Dict, List, Sequence

import numpy as np

from benchmarks.s2_candidate_budget import MATCH_M, OUT as S2_OUT, grid, log, positives, spectral_map
from benchmarks.s1_bare_soil import dist_m

OUTSIDE = ("AKS-C2", "AKS-C3", "KON-F5", "KON-G5", "KAY-C2", "AKS-B2", "AKS-B3", "AKS-D2", "KON-E4", "KON-H5",
           "KON-I5", "KON-J5", "NEV-B4", "NEV-C4", "KAY-B3", "KAY-B4", "KAY-C4", "KAY-D2")
NIGDE = ("Z01", "Z02", "Z03", "Z05", "Z06", "Z07", "Z08")
BUDGET = 2


def bboxes() -> Dict[str, tuple]:
    g = json.load(open("data/coverage_grid.json", encoding="utf-8"))
    out = {c["code"]: tuple(c["bbox"]) for p in g["provinces"] for c in p["cells"] if c["code"] in OUTSIDE}
    for z in json.load(open("data/priority_zones.json", encoding="utf-8"))["zones"]:
        if z["id"] in NIGDE:
            out[z["id"]] = tuple(z["bbox"])
    return out


def rank_sum_order(prom: Sequence[float], spec: Sequence[float]) -> List[int]:
    """Indices ordered by rank(prom desc) + rank(spec desc); ties broken by prominence. NaN spectral ranks last."""
    n = len(prom)
    rp = np.argsort(np.argsort(-np.asarray(prom, float)))
    s = np.nan_to_num(np.asarray(spec, float), nan=-np.inf)
    rs = np.argsort(np.argsort(-s))
    return sorted(range(n), key=lambda i: (rp[i] + rs[i], rp[i]))


def sample_max(score: np.ndarray, tr, crs, lat: float, lon: float, r_px: int = 5) -> float:
    from rasterio.warp import transform as warp
    xs, ys = warp("EPSG:4326", crs, [lon], [lat])
    c, r = ~tr * (xs[0], ys[0])
    r, c = int(r), int(c)
    win = score[max(r - r_px, 0):r + r_px + 1, max(c - r_px, 0):c + r_px + 1]
    return float(np.nanmax(win)) if win.size and np.isfinite(win).any() else float("nan")


def evaluate(order: List[int], cands: List[Dict], pos: List[Dict], k: int):
    hits, ranks = 0, []
    for p in pos:
        idx = [j for j, i in enumerate(order) if dist_m((p["lat"], p["lon"]), (cands[i]["lat"], cands[i]["lon"])) <= MATCH_M]
        if idx:
            ranks.append(idx[0] / len(order))
            hits += idx[0] < k
    return hits, ranks


def main() -> None:
    from pipeline.dem import find_plain_mounds
    tot = {"A": 0, "B": 0}
    ranks = {"A": [], "B": []}
    rows = []
    for code, bb in bboxes().items():
        area = (bb[3] - bb[1]) * 111.32 * (bb[2] - bb[0]) * 111.32 * math.cos(math.radians((bb[1] + bb[3]) / 2))
        k = max(1, round(BUDGET * area / 100))
        cands = find_plain_mounds(bb, min_height_m=3.5, max_height_m=25, max_plain_sd_m=3.0, max_slope_deg=18.5,
                                  top_n=None, min_dome_px=6, max_elongation=2.5, min_fill_ratio=0.08)
        pos = positives(bb)
        if len(cands) <= k or not pos:
            log(f"{code}: skipped (cands {len(cands)}, K {k}, positives {len(pos)})")
            continue
        score, tr, crs = spectral_map(code, bb)
        spec = [sample_max(score, tr, crs, c["lat"], c["lon"]) for c in cands]
        orders = {"A": sorted(range(len(cands)), key=lambda i: -cands[i]["prominence_z"]),
                  "B": rank_sum_order([c["prominence_z"] for c in cands], spec)}
        row = {"cell": code, "K": k, "cands": len(cands), "positives": len(pos)}
        for m, order in orders.items():
            h, rk = evaluate(order, cands, pos, k)
            tot[m] += h
            ranks[m] += rk
            row[f"{m}_hits"], row[f"{m}_ranks"] = h, [round(x, 3) for x in rk]
        rows.append(row)
        log(f"{code}: {row}")
    (S2_OUT / "s3_result.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    for m in ("A", "B"):
        med = float(np.median(ranks[m])) if ranks[m] else float("nan")
        log(f"{m}: recall@K {tot[m]} | matched positives {len(ranks[m])} | median normalized rank {med:.3f}")


if __name__ == "__main__":
    main()
