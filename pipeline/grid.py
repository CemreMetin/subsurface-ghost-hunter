import math
from dataclasses import dataclass
from typing import List, Tuple


@dataclass(frozen=True)
class GridTile:
    index: int
    row: int
    col: int
    bbox: Tuple[float, float, float, float]  # (min_lon, min_lat, max_lon, max_lat)


def parse_bbox(raw_bbox: str) -> Tuple[float, float, float, float]:
    parts = [float(x.strip()) for x in raw_bbox.split(",")]
    if len(parts) != 4:
        raise ValueError("TARGET_BBOX must be 4 comma-separated floats: min_lon,min_lat,max_lon,max_lat")
    min_lon, min_lat, max_lon, max_lat = parts
    if min_lon >= max_lon or min_lat >= max_lat:
        raise ValueError("Invalid TARGET_BBOX: min values must be smaller than max values.")
    return (min_lon, min_lat, max_lon, max_lat)


def generate_grid_tiles(
    bbox: Tuple[float, float, float, float],
    tile_km: float = 2.0,
    overlap_ratio: float = 0.10,
) -> List[GridTile]:
    """
    Deterministically slice the secret TARGET_BBOX into tile_km x tile_km tiles.
    Adds a 10% overlap so a buried structure sitting on a tile boundary never gets cut in half.
    Only the integer cursor index is committed to Git — never any raw coordinates.
    """
    min_lon, min_lat, max_lon, max_lat = bbox
    mid_lat = (min_lat + max_lat) / 2.0

    deg_per_km_lat = 1.0 / 111.32
    deg_per_km_lon = 1.0 / max(111.32 * math.cos(math.radians(mid_lat)), 10.0)

    tile_dlat = tile_km * deg_per_km_lat
    tile_dlon = tile_km * deg_per_km_lon

    step_dlat = tile_dlat * (1.0 - overlap_ratio)
    step_dlon = tile_dlon * (1.0 - overlap_ratio)

    tiles: List[GridTile] = []
    idx = 0
    row = 0
    lat = min_lat

    while lat < max_lat - 1e-6:
        lat_top = min(lat + tile_dlat, max_lat)
        lat_bot = max(min_lat, lat_top - tile_dlat)

        col = 0
        lon = min_lon
        while lon < max_lon - 1e-6:
            lon_right = min(lon + tile_dlon, max_lon)
            lon_left = max(min_lon, lon_right - tile_dlon)

            tiles.append(
                GridTile(
                    index=idx,
                    row=row,
                    col=col,
                    bbox=(lon_left, lat_bot, lon_right, lat_top),
                )
            )
            idx += 1
            col += 1
            if lon_right >= max_lon - 1e-6:
                break
            lon += step_dlon

        row += 1
        if lat_top >= max_lat - 1e-6:
            break
        lat += step_dlat

    return tiles


Corridor = List[Tuple[float, float]]  # polyline vertices as (lon, lat)


def parse_corridors(raw: str) -> List[Corridor]:
    """
    Parse TARGET_CORRIDORS: corridors separated by ';', vertices by ':', each vertex 'lon,lat'.
    Two vertices give a straight corridor; more vertices follow a bending ancient route.
    Example: "34.50,37.83:34.71,37.95;34.40,37.70:34.55,37.60:34.70,37.55"
    """
    corridors: List[Corridor] = []
    for chunk in raw.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        vertices: Corridor = []
        for vertex in chunk.split(":"):
            parts = [p.strip() for p in vertex.split(",")]
            if len(parts) != 2:
                raise ValueError("TARGET_CORRIDORS vertices must be 'lon,lat' pairs separated by ':'.")
            lon, lat = float(parts[0]), float(parts[1])
            if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
                raise ValueError("TARGET_CORRIDORS contains an out-of-range coordinate.")
            vertices.append((lon, lat))
        if len(vertices) < 2:
            raise ValueError("Each TARGET_CORRIDORS entry needs at least two vertices.")
        corridors.append(vertices)
    if not corridors:
        raise ValueError("TARGET_CORRIDORS is set but contains no corridors.")
    return corridors


def _point_to_polyline_km(px: float, py: float, pts: List[Tuple[float, float]]) -> Tuple[float, float]:
    """Return (distance, along-track position) of a point to a polyline, all in local km."""
    best_d, best_t, walked = float("inf"), 0.0, 0.0
    for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
        dx, dy = bx - ax, by - ay
        seg_len = math.hypot(dx, dy)
        u = 0.0 if seg_len == 0.0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg_len**2))
        d = math.hypot(px - (ax + u * dx), py - (ay + u * dy))
        if d < best_d:
            best_d, best_t = d, walked + u * seg_len
        walked += seg_len
    return best_d, best_t


def generate_corridor_tiles(
    corridors: List[Corridor],
    tile_km: float = 2.0,
    overlap_ratio: float = 0.10,
    corridor_width_km: float = 6.0,
    exclude_ends_km: float = 3.0,
) -> List[GridTile]:
    """
    Tile the empty land along ancient routes between known (already excavated) sites.

    All corridors share one grid laid over their combined bounding box, so tiles where corridors
    overlap are identical and kept once. A tile is kept if its centre lies within
    corridor_width_km / 2 of a corridor and farther than exclude_ends_km from that corridor's
    two end sites. Tiles are ordered along each corridor and interleaved round-robin, so every
    nightly batch advances on several corridors at once. Indices are positions in that order.
    """
    lons = [lon for c in corridors for lon, _ in c]
    lats = [lat for c in corridors for _, lat in c]
    margin_lat = corridor_width_km / 111.32
    lat0 = (min(lats) + max(lats)) / 2.0
    km_per_deg_lon = max(111.32 * math.cos(math.radians(lat0)), 10.0)
    margin_lon = corridor_width_km / km_per_deg_lon
    union = (min(lons) - margin_lon, min(lats) - margin_lat, max(lons) + margin_lon, max(lats) + margin_lat)

    def to_km(lon: float, lat: float) -> Tuple[float, float]:
        return (lon - union[0]) * km_per_deg_lon, (lat - union[1]) * 111.32

    corridors_km = [[to_km(lon, lat) for lon, lat in c] for c in corridors]
    half_width = corridor_width_km / 2.0

    per_corridor: List[List[Tuple[float, GridTile]]] = [[] for _ in corridors]
    for tile in generate_grid_tiles(union, tile_km=tile_km, overlap_ratio=overlap_ratio):
        cx, cy = to_km((tile.bbox[0] + tile.bbox[2]) / 2.0, (tile.bbox[1] + tile.bbox[3]) / 2.0)
        best = None
        for ci, pts in enumerate(corridors_km):
            d, t = _point_to_polyline_km(cx, cy, pts)
            near_end = min(math.hypot(cx - pts[0][0], cy - pts[0][1]), math.hypot(cx - pts[-1][0], cy - pts[-1][1]))
            if d <= half_width and near_end > exclude_ends_km and (best is None or d < best[0]):
                best = (d, ci, t)
        if best is not None:
            per_corridor[best[1]].append((best[2], tile))

    queues = [[tile for _, tile in sorted(items, key=lambda it: it[0])] for items in per_corridor]
    ordered: List[GridTile] = []
    for rank in range(max((len(q) for q in queues), default=0)):
        for q in queues:
            if rank < len(q):
                t = q[rank]
                ordered.append(GridTile(index=len(ordered), row=t.row, col=t.col, bbox=t.bbox))
    return ordered
