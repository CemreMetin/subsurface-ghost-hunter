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
