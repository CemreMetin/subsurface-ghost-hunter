"""
Itiner-e (2025, de Soto et al., Scientific Data, CC BY 4.0) Roman road corridor &
lost station search-window annotator.

Core rule (Plan v3 / AI_HAFIZA.md):
  Priority layers ONLY rank and annotate — they NEVER veto or discard candidates.
"""
from __future__ import annotations

import json
import math
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ZENODO_ITINERE_GEOJSON = (
    "https://zenodo.org/api/records/17122148/files/itinere_roads.geojson/content"
)
DEFAULT_CACHE = Path("data/roads_cache/anatolia_itinere.geojson")
ANATOLIA_BBOX = (32.0, 36.5, 36.5, 40.0)  # (min_lon, min_lat, max_lon, max_lat)
ROMAN_MILE_KM = 1.48


@dataclass(frozen=True)
class RoadSegment:
    seg_id: str
    road_type: str  # e.g. "Main Road", "Secondary Road"
    certainty: str  # e.g. "Certain", "Conjectured", "Hypothetical"
    coords: Tuple[Tuple[float, float], ...]  # (lon, lat)
    bbox: Tuple[float, float, float, float]


@dataclass(frozen=True)
class StationWindow:
    name: str
    route: str
    anchor_lon: float
    anchor_lat: float
    target_km: float
    tol_km: float
    bearing_deg: float  # approximate azimuth from anchor (0=N, 90=E, 180=S, 270=W)
    bearing_tol_deg: float = 35.0
    note: str = ""


# Derived from journal/research/02_roman_roads_notes.md (Peutinger, Bordeaux, Antoninus)
# Anchors are published public historical cities (Tyana/Kemerhisar, Eski Andaval, Aksaray/Archelais).
LOST_STATION_WINDOWS: Tuple[StationWindow, ...] = (
    StationWindow(
        name="Scolla",
        route="Tyana-Mazaka",
        anchor_lon=34.717,
        anchor_lat=38.017,  # Eski Andaval (Addavalis)
        target_km=15.0 * ROMAN_MILE_KM,  # 22.2 km
        tol_km=7.0,  # wide due to Peutinger XVII->XXVII copy uncertainty
        bearing_deg=35.0,  # NE toward Mazaka (Kayseri)
        note="15 m.p. NE of Addavalis (Peutinger); wide window.",
    ),
    StationWindow(
        name="Tracias",
        route="Archelais-Tyana",
        anchor_lon=34.570,
        anchor_lat=37.826,  # Tyana (Kemerhisar)
        target_km=16.0 * ROMAN_MILE_KM,  # 23.7 km
        tol_km=6.0,
        bearing_deg=315.0,  # NW toward Archelais
        note="16 m.p. NW of Tyana (Peutinger); near Kinik Hoyuk basin.",
    ),
    StationWindow(
        name="Caena",
        route="Archelais-Tyana",
        anchor_lon=34.570,
        anchor_lat=37.826,  # Tyana (Kemerhisar)
        target_km=32.0 * ROMAN_MILE_KM,  # 47.4 km
        tol_km=7.0,
        bearing_deg=315.0,
        note="32 m.p. NW of Tyana / 16 m.p. beyond Tracias (Altunhisar flank).",
    ),
    StationWindow(
        name="Salaberina",
        route="Archelais-Tyana",
        anchor_lon=34.030,
        anchor_lat=38.368,  # Colonia Archelais (Aksaray)
        target_km=20.0 * ROMAN_MILE_KM,  # 29.6 km
        tol_km=6.0,
        bearing_deg=135.0,  # SE toward Tyana
        note="20 m.p. SE of Colonia Archelais (Peutinger).",
    ),
)


def _haversine_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def _bearing_deg(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


def _angle_diff_deg(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def _point_to_polyline_km(lon: float, lat: float, coords: Sequence[Tuple[float, float]]) -> float:
    cos_lat = max(math.cos(math.radians(lat)), 0.1)
    px, py = lon * 111.32 * cos_lat, lat * 111.32
    best = float("inf")
    for (ax, ay), (bx, by) in zip(coords[:-1], coords[1:]):
        x1, y1 = ax * 111.32 * cos_lat, ay * 111.32
        x2, y2 = bx * 111.32 * cos_lat, by * 111.32
        dx, dy = x2 - x1, y2 - y1
        seg2 = dx * dx + dy * dy
        u = 0.0 if seg2 == 0.0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / seg2))
        d = math.hypot(px - (x1 + u * dx), py - (y1 + u * dy))
        if d < best:
            best = d
    return best


def _extract_linestrings(geom: Dict) -> List[List[Tuple[float, float]]]:
    gtype = geom.get("type", "")
    coords = geom.get("coordinates", [])
    if gtype == "LineString":
        return [[(float(c[0]), float(c[1])) for c in coords if len(c) >= 2]]
    if gtype == "MultiLineString":
        return [[(float(c[0]), float(c[1])) for c in line if len(c) >= 2] for line in coords]
    return []


def load_roads(geojson_path: Path | str = DEFAULT_CACHE) -> List[RoadSegment]:
    p = Path(geojson_path)
    if not p.exists():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    segs: List[RoadSegment] = []
    for idx, feat in enumerate(data.get("features", [])):
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        seg_id = str(props.get("Name") or props.get("id") or props.get("fid") or idx)
        rtype = str(props.get("Type") or props.get("type") or props.get("road_type") or "unknown")
        cert = str(props.get("Segment_s") or props.get("certainty") or props.get("confidence") or "unknown")
        for line in _extract_linestrings(geom):
            if len(line) < 2:
                continue
            lons = [c[0] for c in line]
            lats = [c[1] for c in line]
            segs.append(RoadSegment(
                seg_id=seg_id,
                road_type=rtype,
                certainty=cert,
                coords=tuple(line),
                bbox=(min(lons), min(lats), max(lons), max(lats)),
            ))
    return segs


def download_and_clip_itinere(
    out_path: Path = DEFAULT_CACHE,
    bbox: Tuple[float, float, float, float] = ANATOLIA_BBOX,
    url: str = ZENODO_ITINERE_GEOJSON,
) -> int:
    """Download Itiner-e 2025 GeoJSON from Zenodo and save only features intersecting bbox."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".full.tmp")
    req = urllib.request.Request(url, headers={"User-Agent": "subsurface-ghost-hunter/1.0"})
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp_path, "wb") as f:
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)

    raw = json.loads(tmp_path.read_text(encoding="utf-8"))
    crs_name = ((raw.get("crs") or {}).get("properties") or {}).get("name", "")
    src_crs = "EPSG:3395" if "3395" in crs_name else ("EPSG:3857" if "3857" in crs_name else "EPSG:4326")

    min_lon, min_lat, max_lon, max_lat = bbox
    if src_crs != "EPSG:4326":
        from rasterio.warp import transform, transform_bounds

        bx0, by0, bx1, by1 = transform_bounds("EPSG:4326", src_crs, min_lon, min_lat, max_lon, max_lat)
    else:
        bx0, by0, bx1, by1 = min_lon, min_lat, max_lon, max_lat

    kept = []
    for feat in raw.get("features", []):
        geom = feat.get("geometry") or {}
        lines = _extract_linestrings(geom)
        if not any(bx0 <= x <= bx1 and by0 <= y <= by1 for line in lines for x, y in line):
            continue
        if src_crs != "EPSG:4326":
            new_lines = []
            for line in lines:
                xs = [p[0] for p in line]
                ys = [p[1] for p in line]
                lons, lats = transform(src_crs, "EPSG:4326", xs, ys)
                new_lines.append([[round(lo, 6), round(la, 6)] for lo, la in zip(lons, lats)])
            feat = {
                "type": "Feature",
                "properties": feat.get("properties") or {},
                "geometry": {"type": "MultiLineString", "coordinates": new_lines},
            }
        kept.append(feat)
    out_path.write_text(
        json.dumps({"type": "FeatureCollection", "features": kept}, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp_path.unlink(missing_ok=True)
    return len(kept)


def nearest_road(
    lon: float,
    lat: float,
    segments: Sequence[RoadSegment],
    pad_deg: float = 0.25,
) -> Optional[Dict[str, object]]:
    """Return nearest Roman road segment info in km, or None if no segments loaded."""
    if not segments:
        return None
    best_d = float("inf")
    best_seg: Optional[RoadSegment] = None
    # Fast bbox pre-pass
    for seg in segments:
        b = seg.bbox
        if lon < b[0] - pad_deg or lon > b[2] + pad_deg or lat < b[1] - pad_deg or lat > b[3] + pad_deg:
            continue
        d = _point_to_polyline_km(lon, lat, seg.coords)
        if d < best_d:
            best_d, best_seg = d, seg
    if best_seg is None:
        # Fallback full scan
        for seg in segments:
            d = _point_to_polyline_km(lon, lat, seg.coords)
            if d < best_d:
                best_d, best_seg = d, seg
    if best_seg is None:
        return None
    return {
        "road_dist_km": round(best_d, 2),
        "road_type": best_seg.road_type,
        "road_certainty": best_seg.certainty,
        "road_id": best_seg.seg_id,
    }


def matching_station_windows(
    lon: float,
    lat: float,
    windows: Sequence[StationWindow] = LOST_STATION_WINDOWS,
) -> List[str]:
    """Return names of lost Roman station search windows containing (lon, lat)."""
    hits: List[str] = []
    for w in windows:
        d = _haversine_km(w.anchor_lon, w.anchor_lat, lon, lat)
        if abs(d - w.target_km) > w.tol_km:
            continue
        brg = _bearing_deg(w.anchor_lon, w.anchor_lat, lon, lat)
        if _angle_diff_deg(brg, w.bearing_deg) <= w.bearing_tol_deg:
            hits.append(w.name)
    return hits


def annotate_point(
    lon: float,
    lat: float,
    segments: Sequence[RoadSegment],
    windows: Sequence[StationWindow] = LOST_STATION_WINDOWS,
) -> Dict[str, object]:
    """Non-vetoing priority annotation for a candidate coordinate."""
    info = nearest_road(lon, lat, segments) or {
        "road_dist_km": None,
        "road_type": None,
        "road_certainty": None,
        "road_id": None,
    }
    info["station_windows"] = matching_station_windows(lon, lat, windows)
    return info
