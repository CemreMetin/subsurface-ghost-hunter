import time
from typing import Dict, List, Optional, Tuple

import cv2
import numpy as np
import requests

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "subsurface-ghost-hunter/1.0 (research pipeline)"

# Wide roads and waterways: carriageway + shoulders + OSM position error exceed +/-2 px at ~7.8 m/px.
WIDE_FEATURES = {"motorway", "trunk", "primary", "motorway_link", "trunk_link", "canal", "river"}
NARROW_BUFFER_PX = 2
WIDE_BUFFER_PX = 4


def fetch_infra_ways(
    bbox: Tuple[float, float, float, float],
    timeout_s: int = 25,
    retry_wait_s: float = 3.0,
) -> Tuple[Optional[List[Dict]], str]:
    """
    Download OSM highway + waterway geometries for one tile.
    Never raises: returns (ways, "ok") or (None, reason). Reasons never contain coordinates,
    so they are safe for public Actions logs. Makes at most one retry.
    """
    min_lon, min_lat, max_lon, max_lat = bbox
    box = f"{min_lat},{min_lon},{max_lat},{max_lon}"
    query = (
        f"[out:json][timeout:{timeout_s}];"
        f'(way["highway"]({box});way["waterway"]({box}););'
        "out geom;"
    )

    reason = "unknown error"
    for attempt in range(2):
        if attempt:
            time.sleep(retry_wait_s)
        try:
            resp = requests.post(
                OVERPASS_URL,
                data={"data": query},
                headers={"User-Agent": USER_AGENT},
                timeout=timeout_s + 5,
            )
        except requests.RequestException as err:
            reason = f"network error ({err.__class__.__name__})"
            continue
        if not resp.ok:
            reason = f"HTTP {resp.status_code}"
            if resp.status_code == 429 or resp.status_code >= 500:
                continue
            return None, reason
        try:
            return resp.json().get("elements", []), "ok"
        except ValueError:
            # Overpass reports server-side timeouts as an HTML/XML body with status 200.
            reason = "non-JSON response"
    return None, reason


def rasterize_infra(ways: List[Dict], transform, shape: Tuple[int, int]) -> np.ndarray:
    """Burn OSM ways into a boolean (H, W) mask aligned with the CDSE tile transform."""
    inverse = ~transform
    masks = {NARROW_BUFFER_PX: np.zeros(shape, np.uint8), WIDE_BUFFER_PX: np.zeros(shape, np.uint8)}
    for way in ways:
        geom = way.get("geometry") or []
        if len(geom) < 2:
            continue
        tags = way.get("tags") or {}
        kind = tags.get("highway") or tags.get("waterway") or ""
        buffer_px = WIDE_BUFFER_PX if kind in WIDE_FEATURES else NARROW_BUFFER_PX
        pts = np.array([inverse @ (p["lon"], p["lat"]) for p in geom], dtype=np.float64)
        cv2.polylines(masks[buffer_px], [np.round(pts).astype(np.int32)], False, 1, 1)

    out = np.zeros(shape, dtype=bool)
    for buffer_px, mask in masks.items():
        k = 2 * buffer_px + 1
        out |= cv2.dilate(mask, np.ones((k, k), np.uint8), iterations=1) > 0
    return out
