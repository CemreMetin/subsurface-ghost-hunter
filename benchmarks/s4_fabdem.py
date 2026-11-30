"""
Experiment S4 (pre-registered in journal/research/results_ledger.md): FABDEM vs GLO-30 under the production finder.
  python -m benchmarks.s4_fabdem
"""
import glob
import json

from rasterio.merge import merge
import rasterio

from benchmarks.s2_candidate_budget import OUT, log, positives
from benchmarks.s3_rerank import NIGDE, bboxes
from benchmarks.s5_detrend import PROD, hits

FABDEM = "data/fabdem_cache/*_FABDEM_V1-2.tif"


def load_fabdem(bb):
    from pipeline.dem import BBOX_PAD_M, pad_bbox
    pb = pad_bbox(bb, BBOX_PAD_M)
    srcs = [rasterio.open(p) for p in glob.glob(FABDEM)]
    try:
        arr, tr = merge(srcs, bounds=pb, nodata=float("nan"))
    finally:
        for s in srcs:
            s.close()
    return arr[0], tr


def main() -> None:
    from pipeline.dem import find_mounds_in_array, find_plain_mounds
    kw = {k: v for k, v in PROD.items()}
    rows = []
    for code, bb in bboxes().items():
        pos = positives(bb)
        a = find_plain_mounds(bb, **kw)
        dem, tr = load_fabdem(bb)
        b = find_mounds_in_array(dem, tr, bb, **kw)
        ha, hb = hits(a, pos), hits(b, pos)
        row = dict(cell=code, group="nigde" if code in NIGDE else "outside", positives=len(pos), glo30_cands=len(a),
                   fabdem_cands=len(b), glo30_hits=len(ha), fabdem_hits=len(hb), gained=sorted(set(hb) - set(ha)),
                   lost=sorted(set(ha) - set(hb)))
        rows.append(row)
        log(str(row))
    (OUT / "s4_result.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for g in ("outside", "nigde"):
        rs = [r for r in rows if r["group"] == g]
        P, ha, hb = (sum(r[k] for r in rs) for k in ("positives", "glo30_hits", "fabdem_hits"))
        ca, cb = sum(r["glo30_cands"] for r in rs), sum(r["fabdem_cands"] for r in rs)
        log(f"{g}: positives {P} | recall GLO-30 {ha} -> FABDEM {hb} | candidates {ca} -> {cb} ({(cb - ca) / max(ca, 1):+.0%})")


if __name__ == "__main__":
    main()
