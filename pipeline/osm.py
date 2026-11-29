import time
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import requests

# Tried in order, one request each: the main instance answered 502 or timed out on 5 of 8 tiles.
OVERPASS_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
)
USER_AGENT = "subsurface-ghost-hunter/1.0 (research pipeline)"

# Wide roads and waterways: carriageway + shoulders + OSM position error exceed +/-2 px at ~7.8 m/px.
WIDE_FEATURES = {"motorway", "trunk", "primary", "motorway_link", "trunk_link", "canal", "river"}
NARROW_BUFFER_PX = 2
WIDE_BUFFER_PX = 4
SETTLEMENT_LANDUSE = ("residential", "industrial", "commercial")
SETTLEMENT_BUFFER_PX = 2

Bbox = Tuple[float, float, float, float]


def fetch_osm_ways(
    bboxes: Sequence[Bbox],
    timeout_s: int = 60,
    retry_wait_s: float = 2.0,
) -> Tuple[Optional[List[Dict]], str]:
    """
    Download OSM roads, waterways, buildings and settlement landuse for several tiles in one request
    (one query per nightly batch instead of one per tile). Each mirror is tried once.
    Never raises: returns (ways, "ok") or (None, reason). Reasons never contain coordinates,
    so they are safe for public Actions logs.
    """
    if bboxes and isinstance(bboxes[0], (int, float)):
        bboxes = [bboxes]  # a single bbox
    landuse = "|".join(SETTLEMENT_LANDUSE)
    parts = []
    for min_lon, min_lat, max_lon, max_lat in bboxes:
        box = f"{min_lat},{min_lon},{max_lat},{max_lon}"
        parts.append(
            f'way["highway"]({box});way["waterway"]({box});'
            f'way["building"]({box});way["landuse"~"^({landuse})$"]({box});'
        )
    query = f"[out:json][timeout:{timeout_s}];({''.join(parts)});out geom;"
    return overpass_elements(query, timeout_s, retry_wait_s)


def overpass_elements(query: str, timeout_s: int = 60, retry_wait_s: float = 2.0) -> Tuple[Optional[List[Dict]], str]:
    """POST an Overpass QL query to each mirror once. Never raises: (elements, "ok") or (None, reason)."""
    reason = "unknown error"
    for attempt, url in enumerate(OVERPASS_URLS):
        if attempt:
            time.sleep(retry_wait_s)
        try:
            resp = requests.post(
                url,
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
            return None, reason  # a malformed query fails on every mirror
        try:
            return resp.json().get("elements", []), "ok"
        except ValueError:
            # Overpass reports server-side timeouts as an HTML/XML body with status 200.
            reason = "non-JSON response"
    return None, reason


def _pixel_points(geom: List[Dict], inverse) -> np.ndarray:
    pts = np.array([inverse @ (p["lon"], p["lat"]) for p in geom], dtype=np.float64)
    return np.round(pts).astype(np.int32)


def rasterize_infra(ways: List[Dict], transform, shape: Tuple[int, int]) -> np.ndarray:
    """Burn OSM roads and waterways into a boolean (H, W) mask aligned with the CDSE tile transform."""
    inverse = ~transform
    masks = {NARROW_BUFFER_PX: np.zeros(shape, np.uint8), WIDE_BUFFER_PX: np.zeros(shape, np.uint8)}
    for way in ways:
        geom = way.get("geometry") or []
        tags = way.get("tags") or {}
        kind = tags.get("highway") or tags.get("waterway")
        if len(geom) < 2 or not kind:
            continue
        buffer_px = WIDE_BUFFER_PX if kind in WIDE_FEATURES else NARROW_BUFFER_PX
        cv2.polylines(masks[buffer_px], [_pixel_points(geom, inverse)], False, 1, 1)

    out = np.zeros(shape, dtype=bool)
    for buffer_px, mask in masks.items():
        k = 2 * buffer_px + 1
        out |= cv2.dilate(mask, np.ones((k, k), np.uint8), iterations=1) > 0
    return out


def rasterize_settlement(ways: List[Dict], transform, shape: Tuple[int, int]) -> np.ndarray:
    """Fill OSM buildings and residential/industrial/commercial landuse polygons into a boolean mask."""
    inverse = ~transform
    mask = np.zeros(shape, np.uint8)
    for way in ways:
        geom = way.get("geometry") or []
        tags = way.get("tags") or {}
        if len(geom) < 3 or not ("building" in tags or tags.get("landuse") in SETTLEMENT_LANDUSE):
            continue
        cv2.fillPoly(mask, [_pixel_points(geom, inverse)], 1)
    k = 2 * SETTLEMENT_BUFFER_PX + 1
    return cv2.dilate(mask, np.ones((k, k), np.uint8), iterations=1) > 0
