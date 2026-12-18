"""
Build the private Class C `known_mounds.json` target list from open inventories (0 PU).

Reads cells from `coverage_grid.json` (filtered by `--provinces`), pulls cached/live Wikidata + OSM + Vici
records via `pipeline.inventory.fetch_inventory`, filters to mound-like sites (`MOUND_NAME` by default),
deduplicates pins within 300 m, optionally tags `built_on_mound` via ESA WorldCover 10 m, and writes the
schema expected by `pipeline/heritage_watch.py`:

    {"generated_at": "...", "sites": [{"province": "NIG", "name": "...", "source": "wikidata",
     "kulturenvanteri_id": "...", "lat": 0.0, "lon": 0.0, "built_on_mound": false}]}

Law No. 2863 rule: stdout prints only coordinate-free [OZET] province counts; raw coordinates are written
solely to `--out` (inside the private data repository or a gitignored local path).

Usage:
    python -m tools.build_known_mounds --grid data/coverage_grid.json --provinces NIG AKS NEV \\
        --out data_repo/known_mounds.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from core.data_store import _atomic_write_json, utc_now_iso
from pipeline.inventory import INVENTORY_CACHE, MOUND_NAME, distance_m, fetch_inventory

DEDUP_RADIUS_M = 300.0
BUILT_FRAC_THRESHOLD = 0.25


def is_mound_record(rec: Dict, all_sites: bool = False) -> bool:
    """Keep archaeological sites (not peaks/volcanoes/quarries/towers), optionally filtered to mound names."""
    if rec.get("kind", "site") != "site":
        return False
    if all_sites:
        return True
    return bool(MOUND_NAME.search(str(rec.get("name") or "")))


def _record_priority(rec: Dict) -> Tuple[int, int, int]:
    """Higher tuple wins when deduplicating two pins within 300 m."""
    has_ke = 1 if rec.get("kulturenvanteri_id") else 0
    src_rank = {"wikidata": 2, "osm": 1, "vici": 0}.get(str(rec.get("source", "")), 0)
    has_nice_name = 0 if str(rec.get("name", "")).startswith("osm ") else 1
    return (has_ke, src_rank, has_nice_name)


def deduplicate_mounds(records: Sequence[Dict], radius_m: float = DEDUP_RADIUS_M) -> List[Dict]:
    """Merge mound pins within `radius_m`, keeping the highest-priority metadata."""
    kept: List[Dict] = []
    for rec in sorted(records, key=_record_priority, reverse=True):
        lat, lon = float(rec["lat"]), float(rec["lon"])
        duplicate = False
        for existing in kept:
            if distance_m(lat, lon, float(existing["lat"]), float(existing["lon"])) <= radius_m:
                if not existing.get("kulturenvanteri_id") and rec.get("kulturenvanteri_id"):
                    existing["kulturenvanteri_id"] = rec["kulturenvanteri_id"]
                duplicate = True
                break
        if not duplicate:
            kept.append(dict(rec))
    return kept


def _province_code(cell: Dict) -> str:
    cid = str(cell.get("code") or cell.get("id") or cell.get("cell_id") or "")
    if "-" in cid:
        return cid.split("-", 1)[0].upper()
    return str(cell.get("province") or "UNK").upper()[:3]


def _cell_bbox(cell: Dict) -> Optional[Tuple[float, float, float, float]]:
    bbox = cell.get("bbox")
    if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
        return tuple(float(v) for v in bbox)  # type: ignore[return-value]
    if all(k in cell for k in ("min_lon", "min_lat", "max_lon", "max_lat")):
        return (float(cell["min_lon"]), float(cell["min_lat"]), float(cell["max_lon"]), float(cell["max_lat"]))
    return None


def load_grid_cells(grid_path: Path, provinces: Optional[Sequence[str]] = None) -> List[Dict]:
    raw = json.loads(Path(grid_path).read_text(encoding="utf-8"))
    if isinstance(raw, list):
        cells = raw
    elif "provinces" in raw:  # real coverage_grid.json: provinces[].cells[]
        cells = [c for prov in raw["provinces"] for c in prov.get("cells", [])]
    else:
        cells = raw.get("cells", [])
    wanted = {p.upper() for p in provinces} if provinces else None
    out = []
    for cell in cells:
        if _cell_bbox(cell) is None:
            continue
        if wanted and _province_code(cell) not in wanted:
            continue
        out.append(cell)
    return out


def build_known_mounds(
    cells: Sequence[Dict],
    fetch_fn: Callable = fetch_inventory,
    cache_path: Path = INVENTORY_CACHE,
    all_sites: bool = False,
    built_checker: Optional[Callable[[float, float], bool]] = None,
) -> Dict:
    """Collect, filter, deduplicate, and tag known mounds across `cells`."""
    raw_mounds: List[Dict] = []
    for cell in cells:
        bbox = _cell_bbox(cell)
        if bbox is None:
            continue
        prov = _province_code(cell)
        records, _statuses = fetch_fn(bbox, cache_path=cache_path)
        for rec in records:
            if not is_mound_record(rec, all_sites=all_sites):
                continue
            lat, lon = float(rec["lat"]), float(rec["lon"])
            # Keep records that fall inside the cell's own bbox to avoid double-tagging border provinces
            if not (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]):
                continue
            raw_mounds.append({
                "province": prov,
                "name": str(rec.get("name") or "").strip() or "unnamed",
                "source": str(rec.get("source") or "unknown"),
                "kulturenvanteri_id": str(rec.get("kulturenvanteri_id") or ""),
                "lat": round(lat, 6),
                "lon": round(lon, 6),
            })

    deduped = deduplicate_mounds(raw_mounds)
    sites: List[Dict] = []
    for rec in sorted(deduped, key=lambda r: (r["province"], r["name"])):
        built = bool(built_checker(rec["lat"], rec["lon"])) if built_checker else False
        sites.append({
            "province": rec["province"],
            "name": rec["name"],
            "source": rec["source"],
            "kulturenvanteri_id": rec["kulturenvanteri_id"],
            "lat": rec["lat"],
            "lon": rec["lon"],
            "built_on_mound": built,
        })

    return {"generated_at": utc_now_iso(), "count": len(sites), "sites": sites}


def _make_worldcover_checker() -> Callable[[float, float], bool]:
    from pipeline.worldcover import landcover_fractions

    def _check(lat: float, lon: float) -> bool:
        fracs = landcover_fractions(lat, lon, r_core_m=100.0)
        return bool(fracs and float(fracs.get("built_frac", 0.0)) >= BUILT_FRAC_THRESHOLD)

    return _check


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Build private Class C known_mounds.json from open inventories (0 PU)")
    ap.add_argument("--grid", type=Path, default=Path("data/coverage_grid.json"))
    ap.add_argument("--provinces", nargs="+", default=None, help="Province prefixes (e.g. NIG AKS NEV)")
    ap.add_argument("--cache", type=Path, default=INVENTORY_CACHE)
    ap.add_argument("--out", type=Path, required=True, help="Output path (must stay in private repo / gitignored)")
    ap.add_argument("--all-sites", action="store_true", help="Include all archaeological_site records, not just mounds")
    ap.add_argument("--check-worldcover", action="store_true", help="Tag built_on_mound via ESA WorldCover 10 m")
    args = ap.parse_args(argv)

    cells = load_grid_cells(args.grid, args.provinces)
    if not cells:
        print("[OZET] known_mounds: 0 matching cells")
        return 1

    checker = _make_worldcover_checker() if args.check_worldcover else None
    payload = build_known_mounds(
        cells,
        cache_path=args.cache,
        all_sites=args.all_sites,
        built_checker=checker,
    )
    _atomic_write_json(args.out, payload)

    by_prov = Counter(s["province"] for s in payload["sites"])
    built_n = sum(1 for s in payload["sites"] if s["built_on_mound"])
    prov_summary = ", ".join(f"{k}:{v}" for k, v in sorted(by_prov.items())) or "none"
    print(f"[OZET] known_mounds written: {payload['count']} sites ({prov_summary}; built_on_mound={built_n})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
