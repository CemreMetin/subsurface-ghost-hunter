"""
0-PU check of DEM candidates against open archaeological inventories (Wikidata, OSM, Vici.org).

Records: {name, lat, lon, source, kind, kulturenvanteri_id}. kind is "site" (a known archaeological
place), "peak", "volcano", "quarry", "industrial" or "tower" (power pylon). Only sources that answered are cached, so a
source that timed out is retried on the next run. Log lines never contain coordinates.
"""
import json
import math
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import requests

from pipeline.osm import USER_AGENT, overpass_elements

INVENTORY_CACHE = Path("data/inventory_cache.json")
# Part of the cache key: bump it whenever a query asks for new tags, so old entries are not reused.
CACHE_VERSION = "v2"
WIKIDATA_URL = "https://query.wikidata.org/sparql"
VICI_URL = "https://vici.org/data.php"
SITE_TYPES = ("Q839954", "Q575759", "Q15661340", "Q34023")  # archaeological site, tell, ancient city, tumulus
# Many Anatolian mounds are mapped in OSM as natural=peak named "... Höyük / Höyüğü / Hüyük"; those are sites, not hills.
MOUND_NAME = re.compile(r"h[öoüu]y[üu][kğg]|tell|t[üu]m[üu]l[üu]s|tumulus", re.IGNORECASE)

Bbox = Tuple[float, float, float, float]


def _wikidata_query(bbox: Bbox) -> str:
    min_lon, min_lat, max_lon, max_lat = bbox
    types = " ".join(f"wd:{q}" for q in SITE_TYPES)
    return f"""
SELECT DISTINCT ?item ?itemLabel ?coord ?ke WHERE {{
  SERVICE wikibase:box {{
    ?item wdt:P625 ?coord .
    bd:serviceParam wikibase:cornerSouthWest "Point({min_lon} {min_lat})"^^geo:wktLiteral .
    bd:serviceParam wikibase:cornerNorthEast "Point({max_lon} {max_lat})"^^geo:wktLiteral .
  }}
  {{ ?item wdt:P11729 ?ke0 . }} UNION {{ VALUES ?t {{ {types} }} ?item wdt:P31 ?t . }}
  OPTIONAL {{ ?item wdt:P11729 ?ke . }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "tr,en". }}
}}"""


def fetch_wikidata(bbox: Bbox, timeout_s: int = 60) -> Tuple[Optional[List[Dict]], str]:
    try:
        resp = requests.get(
            WIKIDATA_URL,
            params={"query": _wikidata_query(bbox), "format": "json"},
            headers={"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"},
            timeout=timeout_s,
        )
    except requests.RequestException as err:
        return None, f"network error ({err.__class__.__name__})"
    if not resp.ok:
        return None, f"HTTP {resp.status_code}"
    try:
        rows = resp.json()["results"]["bindings"]
    except (ValueError, KeyError):
        return None, "unreadable response"
    out: Dict[str, Dict] = {}
    for row in rows:
        m = re.match(r"Point\(([-\d.eE]+) ([-\d.eE]+)\)", row.get("coord", {}).get("value", ""))
        if not m:
            continue
        item = row["item"]["value"]
        rec = out.setdefault(item, dict(name=row.get("itemLabel", {}).get("value", item.rsplit("/", 1)[-1]),
                                        lat=float(m.group(2)), lon=float(m.group(1)), source="wikidata",
                                        kind="site", kulturenvanteri_id=""))
        rec["kulturenvanteri_id"] = rec["kulturenvanteri_id"] or row.get("ke", {}).get("value", "")
    return list(out.values()), "ok"


def _osm_kind(tags: Dict) -> Optional[str]:
    if tags.get("historic") == "archaeological_site" or "archaeological_site" in tags:
        return "site"
    natural, landuse = tags.get("natural"), tags.get("landuse")
    if natural == "volcano":
        return "volcano"
    if natural == "peak":
        return "site" if MOUND_NAME.search(tags.get("name", "")) else "peak"
    if landuse in ("quarry", "industrial"):
        return landuse
    if tags.get("power") == "tower":
        return "tower"
    return None


def fetch_osm_inventory(bbox: Bbox, timeout_s: int = 60, splits: int = 1) -> Tuple[Optional[List[Dict]], str]:
    """OSM records in bbox. A busy Overpass answers HTTP 502/504 for a whole ~25 km cell but serves its
    quarters, so a failed call is retried as four quarter queries (splits times); all must answer."""
    out, status = _osm_inventory_once(bbox, timeout_s)
    if out is not None or splits <= 0:
        return out, status
    min_lon, min_lat, max_lon, max_lat = bbox
    mx, my = (min_lon + max_lon) / 2.0, (min_lat + max_lat) / 2.0
    merged: Dict[Tuple, Dict] = {}
    for q in ((min_lon, min_lat, mx, my), (mx, min_lat, max_lon, my), (min_lon, my, mx, max_lat), (mx, my, max_lon, max_lat)):
        part, part_status = fetch_osm_inventory(q, timeout_s, splits - 1)
        if part is None:
            return None, f"{status}; quarter retry {part_status}"
        for r in part:  # a way crossing two quarters comes back from both
            merged[(r["name"], round(r["lat"], 6), round(r["lon"], 6))] = r
    return list(merged.values()), "ok"


def _osm_inventory_once(bbox: Bbox, timeout_s: int) -> Tuple[Optional[List[Dict]], str]:
    min_lon, min_lat, max_lon, max_lat = bbox
    box = f"{min_lat},{min_lon},{max_lat},{max_lon}"
    query = (
        f"[out:json][timeout:{timeout_s}];("
        f'nwr["historic"="archaeological_site"]({box});nwr["archaeological_site"]({box});'
        f'nwr["natural"~"^(peak|volcano)$"]({box});nwr["landuse"~"^(quarry|industrial)$"]({box});'
        f'node["power"="tower"]({box});'
        ");out center tags;"
    )
    elements, status = overpass_elements(query, timeout_s)
    if elements is None:
        return None, status
    out = []
    for el in elements:
        tags = el.get("tags") or {}
        kind = _osm_kind(tags)
        pos = el if "lat" in el else el.get("center") or {}
        if kind is None or "lat" not in pos:
            continue
        out.append(dict(name=tags.get("name", f"osm {el.get('type', '')}/{el.get('id', '')}"), lat=float(pos["lat"]),
                        lon=float(pos["lon"]), source="osm", kind=kind,
                        kulturenvanteri_id=tags.get("ref:kulturenvanteri", "")))
    return out, "ok"


def fetch_vici(bbox: Bbox, timeout_s: int = 30) -> Tuple[Optional[List[Dict]], str]:
    """Optional source; any failure is just reported. The bounds order is west,south,east,north."""
    try:
        resp = requests.get(VICI_URL, params={"bounds": ",".join(str(v) for v in bbox)},
                            headers={"User-Agent": USER_AGENT}, timeout=timeout_s)
        resp.raise_for_status()
        features = resp.json().get("features", [])
    except (requests.RequestException, ValueError, AttributeError) as err:
        return None, f"skipped ({err.__class__.__name__})"
    out = []
    for f in features:
        coords = (f.get("geometry") or {}).get("coordinates") or []
        props = f.get("properties") or {}
        if len(coords) >= 2:
            out.append(dict(name=str(props.get("title") or props.get("name") or "vici"), lat=float(coords[1]),
                            lon=float(coords[0]), source="vici", kind="site", kulturenvanteri_id=""))
    return out, "ok"


FETCHERS = {"wikidata": fetch_wikidata, "osm": fetch_osm_inventory, "vici": fetch_vici}


def fetch_inventory(bbox: Bbox, cache_path: Path = INVENTORY_CACHE) -> Tuple[List[Dict], Dict[str, str]]:
    """All inventory records in bbox from every source that answers; (records, {source: status})."""
    cache_path = Path(cache_path)
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    key = ",".join(f"{v:.4f}" for v in bbox) + f"|{CACHE_VERSION}"
    entry = cache.setdefault(key, {})
    statuses = {}
    for name, fetch in FETCHERS.items():
        if name in entry:
            statuses[name] = "cached"
            continue
        records, status = fetch(bbox)
        statuses[name] = status
        if records is not None:
            entry[name] = records
    if any(s != "cached" for s in statuses.values()):
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    for name in FETCHERS:
        print(f"Inventory {name}: {statuses[name]} ({len(entry.get(name, []))} records)")
    return [r for name in FETCHERS for r in entry.get(name, [])], statuses


REQUIRED_SOURCES = ("wikidata", "osm")  # Vici is optional


def inventory_complete(statuses: Dict[str, str]) -> bool:
    """True only when every required source answered, so a miss really means UNLISTED (fail closed)."""
    return all(statuses.get(src) in ("ok", "cached") for src in REQUIRED_SOURCES)


def unlisted_status(statuses: Dict[str, str]) -> str:
    """Label for a candidate no inventory record matched: UNLISTED, or INVENTORY_INCOMPLETE if a source failed."""
    return "UNLISTED" if inventory_complete(statuses) else "INVENTORY_INCOMPLETE"


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    k = 111320.0
    return math.hypot((lat2 - lat1) * k, (lon2 - lon1) * k * math.cos(math.radians((lat1 + lat2) / 2.0)))


def match_inventory(lat: float, lon: float, sites: Sequence[Dict], radius_m: float = 450.0,
                    kinds: Sequence[str] = ("site",)) -> Optional[Dict]:
    """Nearest record of the given kinds within radius_m, or None (UNLISTED)."""
    best = None
    for s in sites:
        if s.get("kind", "site") not in kinds:
            continue
        d = distance_m(lat, lon, s["lat"], s["lon"])
        if d <= radius_m and (best is None or d < best["dist_m"]):
            best = dict(name=s["name"], dist_m=round(d, 1), source=s["source"],
                        kulturenvanteri_id=s.get("kulturenvanteri_id", ""))
    return best
