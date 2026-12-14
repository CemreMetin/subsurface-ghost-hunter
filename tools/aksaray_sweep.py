"""
0-PU province sweep (any coverage_grid.json prefix, default AKS) and the Aksaray recheck.

  sweep    GLO-30 DEM plain mounds (peaks on WorldCover built-up/water masked before the search),
           WorldCover core veto (fails closed), open inventory (fails closed: a cell whose OSM or Wikidata
           call failed gives INVENTORY_INCOMPLETE, not UNLISTED), Itiner-e roads, local GK2 coverage,
           then the 0-PU AWS Sentinel-2 W2_dry (Aug-Sep) dry-core screen.
  recheck  No Sentinel-2. Re-asks the inventory for every cell (failed sources are retried, answered ones
           come from the cache), re-matches the saved finalists and runs the real WorldCover veto on them.

Outputs go to the gitignored data/v8_hunt/ (AKS sweep writes aksaray_v2_*, so the 2026-12-09 A### ranks stay valid;
other provinces write <province>_*, e.g. nevsehir_*). Coordinates are stored only encrypted
with COORD_SECRET (read from .env) and never printed.
Usage: python -m tools.aksaray_sweep sweep|recheck [--province NEV] [--gk2-dir DIR]
"""
import argparse
import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

from benchmarks.a3_real_sites import ring_z
from benchmarks.injection_recovery import _load_dotenv
from benchmarks.s1_bare_soil import YEARS, composites, masks, read_scene, search
from core.crypto import coord_hash, decrypt_coords, encrypt_coords, require_secret
from pipeline.dem import find_plain_mounds, load_dem
from pipeline.gokturk import index_bundle, scenes_covering
from pipeline.inventory import fetch_inventory, match_inventory, unlisted_status
from pipeline.roads import annotate_point, load_roads
from pipeline.worldcover import landcover_fractions, landcover_veto

GRID = Path("data/coverage_grid.json")
OUT_DIR = Path("data/v8_hunt")
SHORTLIST = OUT_DIR / "aksaray_finalists_shortlist.json"
RECHECKED = OUT_DIR / "aksaray_finalists_rechecked.json"
GK2_DIR_ENV = "GK2_BUNDLE_DIR"

WC_BUILT_MAX, WC_TREE_MAX, WC_WATER_MAX = 0.15, 0.20, 0.25
INV_RADIUS_M = 450.0
DEDUP_M = 300.0
# Finalist gate on the S2 dry core and DEM isolation (same as the 2026-12-09 run).
# BRIGHT_MAX was 0.21 on reflectance that had the BOA offset subtracted twice (0.1 too low); 0.31 is the same cut.
DRY_MIN, ISO_MIN, BRIGHT_MAX = 0.45, 0.70, 0.31
# A positive control counts as a mound only by its name; mosques, bridges, khans and tombs do not.
MOUND_WORD = re.compile(r"h[öo]y[üu][kğg]|tepe|t[öo]me[kğg]|tell|t[üu]m[üu]l", re.IGNORECASE)
# Village names carry "tepe" too (Yeşiltepe Ulu Cami), so a building word wins over a mound word.
BUILDING_WORD = re.compile(r"cami|mescit|k[öo]pr[üu]|han[ıi]?|t[üu]rbe|kervansaray|kilise|kale", re.IGNORECASE)


def is_mound_name(name: str) -> bool:
    return bool(MOUND_WORD.search(name or "")) and not BUILDING_WORD.search(name or "")


def province(prefix: str) -> Dict:
    grid = json.loads(GRID.read_text(encoding="utf-8"))
    return next(p for p in grid["provinces"] if p["prefix"] == prefix)


def aks_cells() -> List[Dict]:
    return province("AKS")["cells"]


def out_stem(prefix: str, name: str) -> str:
    """File prefix of a sweep; AKS keeps aksaray_v2 so it never overwrites the shortlist the A### ranks refer to."""
    if prefix == "AKS":
        return "aksaray_v2"
    return name.lower().translate(str.maketrans("çğıöşü", "cgiosu"))


def dist_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    return math.hypot((lat1 - lat2) * 111320.0, (lon1 - lon2) * 111320.0 * math.cos(math.radians(lat1)))


def dem_isolation(lat: float, lon: float) -> float:
    """Share of the 240-480 m ring lying more than 0.5 m below the core's 90th-percentile height."""
    dlat, dlon = 600.0 / 111320.0, 600.0 / (111320.0 * math.cos(math.radians(lat)))
    dem, tf = load_dem((lon - dlon, lat - dlat, lon + dlon, lat + dlat))
    h, w = dem.shape
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot((xx - (w - 1) / 2.0) * abs(tf.a) * 111320.0 * math.cos(math.radians(lat)),
                 (yy - (h - 1) / 2.0) * abs(tf.e) * 111320.0)
    core, ring = dem[r <= 90.0], dem[(r >= 240.0) & (r <= 480.0)]
    core, ring = core[np.isfinite(core)], ring[np.isfinite(ring)]
    if core.size == 0 or ring.size == 0:
        return 0.0
    return round(float(np.mean(ring < np.percentile(core, 90) - 0.5)), 3)


def s2_dry_screen(lat: float, lon: float) -> Dict:
    """0-PU AWS Sentinel-2 W2_dry (Aug-Sep of YEARS): core-vs-ring robust z of BSI and NDMI."""
    scenes = []
    for y in YEARS:
        try:
            scenes += [sc for it in search(lat, lon, f"{y}-08-01", f"{y}-09-30")
                       if (sc := read_scene(it, lat, lon)) is not None]
        except Exception as err:  # one failed year leaves the others usable; the count is reported
            print(f"  S2 {y}: {err.__class__.__name__}", flush=True)
    out = dict(s2_n=len(scenes), s2_bsi_z=None, s2_ndmi_z=None, s2_dry_score=None, s2_bright_core=None)
    if not scenes:
        return out
    comp = composites(scenes)["all"]
    core, ring = masks()
    zb = float(ring_z(comp["BSI"][core], comp["BSI"][ring]))
    zm = float(ring_z(comp["NDMI"][core], comp["NDMI"][ring]))
    bright = [np.nanmedian(0.5 * (s["red"][v] + s["blue"][v])) for s in scenes
              if np.any(v := np.isin(s["scl"], (4, 5)) & core)]
    vals = dict(s2_bsi_z=zb, s2_ndmi_z=zm, s2_dry_score=(zb - zm) / 2.0,
                s2_bright_core=float(np.nanmedian(bright)) if bright else float("nan"))
    out.update({k: (round(v, 3 if k == "s2_bright_core" else 2) if np.isfinite(v) else None) for k, v in vals.items()})
    return out


def finalist_score(c: Dict) -> Optional[float]:
    """Priority of a screened mound, or None if it fails the dry-core / isolation / brightness gate."""
    dry, br = c.get("s2_dry_score"), c.get("s2_bright_core")
    if dry is None or (c.get("dem_iso_frac") or 0.0) < ISO_MIN or dry < DRY_MIN or (br is not None and br >= BRIGHT_MAX):
        return None
    road = c.get("road_dist_km")
    return round(dry + 0.35 * c["prominence_z"] + (0.5 if road is not None and road <= 3.0 else 0.0), 2)


def sweep(gk2_dir: Optional[Path], secret: str, prefix: str = "AKS") -> Dict:
    t0 = time.time()
    prov = province(prefix)
    cells, stem = prov["cells"], out_stem(prefix, prov["province"])
    roads = load_roads()
    gk2 = index_bundle(gk2_dir) if gk2_dir and gk2_dir.exists() else []
    print(f"{prefix} sweep: {len(cells)} cells, {len(roads)} road segments, {len(gk2)} GK2 scenes.", flush=True)
    kept: List[Dict] = []
    controls: List[Dict] = []
    incomplete_cells = []
    for i, cell in enumerate(cells, 1):
        code, bbox = cell["code"], tuple(cell["bbox"])
        mounds = find_plain_mounds(bbox, min_height_m=3.0, max_plain_sd_m=3.0, top_n=None, mask_landcover=True)
        sites, statuses = fetch_inventory(bbox)
        label = unlisted_status(statuses)
        if label != "UNLISTED":
            incomplete_cells.append(code)
        n_wc = n_known = n_new = 0
        for m in mounds:
            lat, lon = m["lat"], m["lon"]
            if landcover_veto(landcover_fractions(lat, lon), WC_BUILT_MAX, WC_TREE_MAX, WC_WATER_MAX):
                n_wc += 1
                continue
            hit = match_inventory(lat, lon, sites, radius_m=INV_RADIUS_M)
            if hit:
                n_known += 1
                controls.append(dict(cell=code, name=hit["name"], source=hit["source"], height_m=m["height_m"]))
                continue
            if any(dist_m(lat, lon, k["_lat"], k["_lon"]) <= DEDUP_M for k in kept):
                continue
            hits = scenes_covering(lon, lat, gk2)
            kept.append(dict(
                _lat=lat, _lon=lon, coord_hash=coord_hash(lat, lon, secret), enc_coords=encrypt_coords(lat, lon, secret),
                status=f"{label} ({code})", cell=code, cell_name=cell.get("name", ""),
                height_m=m["height_m"], plain_sd_m=m["plain_sd_m"], prominence_z=m["prominence_z"],
                max_slope_deg=m["max_slope_deg"],
                diam_m=round(2.0 * math.sqrt(max(m["dome_px"], 1) * 900.0 / math.pi), 1),
                circularity=round(min(1.0, 1.0 / max(m["elongation"], 1.0)), 2),
                road_dist_km=annotate_point(lon, lat, roads).get("road_dist_km"), dem_iso_frac=dem_isolation(lat, lon),
                gk2_count=len(hits), gk2_scenes=[s.zip_path.stem for s in hits[:2]]))
            n_new += 1
        print(f"[{i:02d}/{len(cells)}] {code}: raw={len(mounds)} wc_veto={n_wc} known={n_known} kept={n_new} "
              f"inventory={label}", flush=True)

    print(f"S2 W2_dry screen on {len(kept)} mounds ...", flush=True)
    with ThreadPoolExecutor(max_workers=10) as ex:
        for c, s2 in zip(kept, ex.map(lambda c: s2_dry_screen(c["_lat"], c["_lon"]), kept)):
            c.update(s2)
    public = [{k: v for k, v in c.items() if not k.startswith("_")} for c in kept]
    finalists = []
    for c in public:
        if (score := finalist_score(c)) is not None:
            finalists.append({**c, "priority_score": score, "status": c["status"].replace("UNLISTED", "S2_DRY_PASS")})
    finalists.sort(key=lambda c: -c["priority_score"])
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{stem}_all_hd_triage.json").write_text(json.dumps(public, indent=2, ensure_ascii=False), "utf-8")
    (OUT_DIR / f"{stem}_finalists_shortlist.json").write_text(json.dumps(finalists, indent=2, ensure_ascii=False), encoding="utf-8")
    summary = dict(cells=len(cells), inventory_incomplete_cells=incomplete_cells,
                   positive_controls=summarise_controls(controls), clean_rural=len(public),
                   finalists=len(finalists), finalists_with_gk2=sum(c["gk2_count"] > 0 for c in finalists),
                   elapsed_s=round(time.time() - t0, 1))
    (OUT_DIR / f"{stem}_sweep_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), "utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
    return summary


def summarise_controls(controls: List[Dict]) -> Dict:
    names = sorted({c["name"] for c in controls})
    mounds = [n for n in names if is_mound_name(n)]
    unnamed = [n for n in names if n.startswith("osm ")]
    return dict(hits=len(controls), unique=len(names), mounds=mounds,
                other=[n for n in names if n not in mounds and n not in unnamed], unnamed=unnamed)


def recheck(secret: str) -> List[Dict]:
    """Re-match the saved finalists against a fresh inventory and the real WorldCover veto."""
    finalists = json.loads(SHORTLIST.read_text(encoding="utf-8"))
    cells = {c["code"]: tuple(c["bbox"]) for c in aks_cells()}
    inv: Dict[str, Tuple[List[Dict], Dict[str, str]]] = {}
    for code in sorted({f["cell"] for f in finalists}):
        inv[code] = fetch_inventory(cells[code])
        print(f"{code}: inventory {unlisted_status(inv[code][1])} {inv[code][1]}", flush=True)
    out = []
    for rank, f in enumerate(finalists, 1):
        lat, lon = decrypt_coords(f["enc_coords"], secret)
        sites, statuses = inv[f["cell"]]
        wc = landcover_fractions(lat, lon)
        hit = match_inventory(lat, lon, sites, radius_m=INV_RADIUS_M)
        veto = landcover_veto(wc, WC_BUILT_MAX, WC_TREE_MAX, WC_WATER_MAX)
        if hit:
            final = "KNOWN"
        elif veto:
            final = veto
        else:
            final = "CLEAN" if unlisted_status(statuses) == "UNLISTED" else "INVENTORY_INCOMPLETE"
        out.append({**f, "rank": f"A{rank:03d}", "recheck": final,
                    "known_name": hit["name"] if hit else "", "known_dist_m": hit["dist_m"] if hit else None,
                    **{f"wc_{k}": (round(v, 3) if math.isfinite(v) else None) for k, v in wc.items()}})
    RECHECKED.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    counts: Dict[str, int] = {}
    for r in out:
        counts[r["recheck"]] = counts.get(r["recheck"], 0) + 1
    print(f"Recheck of {len(out)} finalists: {counts}", flush=True)
    for r in out:
        if r["recheck"] == "KNOWN":
            print(f"  {r['rank']} {r['cell']} KNOWN: {r['known_name']} ({r['known_dist_m']} m)", flush=True)
    return out


def main(argv: Optional[List[str]] = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("sweep", "recheck"))
    ap.add_argument("--province", default="AKS", help="coverage_grid.json prefix for sweep (AKS, NEV, ...)")
    ap.add_argument("--gk2-dir", type=Path, default=None, help=f"GÖKTÜRK-2 KML + zip bundle (default: ${GK2_DIR_ENV})")
    args = ap.parse_args(argv)
    _load_dotenv()
    secret = require_secret(os.environ.get("COORD_SECRET", "").strip(), "COORD_SECRET")
    if args.mode == "sweep":
        env_dir = os.environ.get(GK2_DIR_ENV, "").strip()
        sweep(args.gk2_dir or (Path(env_dir) if env_dir else None), secret, args.province)
    else:
        recheck(secret)


if __name__ == "__main__":
    main()
