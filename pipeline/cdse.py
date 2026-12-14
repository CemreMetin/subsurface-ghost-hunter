import io
import time
from datetime import datetime, timezone
from typing import List, Optional, Tuple

import numpy as np
import rasterio
import rasterio.errors
import requests

TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
PROCESS_URL = "https://sh.dataspace.copernicus.eu/api/v1/process"
CATALOG_ODATA_URL = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"

# Ripening / early senescence, when the A3 known sites and the live Nigde benchmark show the strongest
# persistent contrast; it ends before most July stubble. CDSE bills processing units per acquisition,
# so the window length is also the quota lever.
SEASON_START = "06-08"
SEASON_END = "07-12"

# 7 output bands: [R, G, B, NDVI, NDRE, NDMI, NDBI]
# Per-pixel median over every clear acquisition in the season window. A single least-cloudy scene
# lands on an arbitrary date (green in one year, ripening in the next), and crop-marks change sign
# with phenology; the median pins every year to the same mid-window state.
EVALSCRIPT_7BAND = """
//VERSION=3
function setup() {
  return {
    input: [{
      bands: ["B02", "B03", "B04", "B05", "B08", "B8A", "B11", "SCL", "dataMask"]
    }],
    output: { bands: 7, sampleType: "FLOAT32" },
    mosaicking: "ORBIT"
  };
}
// Swath edge, saturated, cloud shadow, cloud medium/high, cirrus, snow
var BAD_SCL = [0, 1, 3, 8, 9, 10, 11];
function safeIndex(a, b) {
  var d = a + b;
  return d === 0 ? 0 : (a - b) / d;
}
function median(v) {
  v.sort(function (a, b) { return a - b; });
  var m = v.length >> 1;
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}
function evaluatePixel(samples) {
  var cols = [[], [], [], [], [], [], []];
  for (var i = 0; i < samples.length; i++) {
    var s = samples[i];
    if (s.dataMask === 0 || BAD_SCL.indexOf(Math.round(s.SCL)) !== -1) continue;
    var vals = [s.B04, s.B03, s.B02, safeIndex(s.B08, s.B04), safeIndex(s.B8A, s.B05),
                safeIndex(s.B08, s.B11), safeIndex(s.B11, s.B08)];
    for (var b = 0; b < 7; b++) cols[b].push(vals[b]);
  }
  if (cols[0].length === 0) {
    return [0, 0, 0, -9999, -9999, -9999, -9999];
  }
  return cols.map(median);
}
"""


class CdseApiError(RuntimeError):
    """CDSE refused or failed a request; the batch must stop without advancing the cursor."""


def get_cdse_token(client_id: str, client_secret: str) -> str:
    try:
        resp = requests.post(
            TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            },
            timeout=25,
        )
    except requests.RequestException as err:
        raise CdseApiError(f"token request failed ({err.__class__.__name__})") from None
    if not resp.ok:
        raise CdseApiError(f"token request failed (HTTP {resp.status_code})")
    return resp.json()["access_token"]


class CdseAuth:
    """Holds the OAuth token and refreshes it when CDSE answers 401 (tokens expire after ~10 min)."""

    def __init__(self, client_id: str, client_secret: str):
        self._client_id = client_id
        self._client_secret = client_secret
        self.token = get_cdse_token(client_id, client_secret)

    def refresh(self) -> None:
        self.token = get_cdse_token(self._client_id, self._client_secret)


def target_years(num_years: int = 5, reference_year: Optional[int] = None) -> List[int]:
    """Return the last `num_years` crop-mark seasons; the current year counts once its window has closed."""
    now = datetime.now(timezone.utc)
    if reference_year is None:
        end_month, end_day = (int(v) for v in SEASON_END.split("-"))
        end_year = now.year if (now.month, now.day) > (end_month, end_day) else now.year - 1
    else:
        end_year = reference_year
    return [end_year - i for i in range(num_years - 1, -1, -1)]


def fetch_yearly_composite(
    auth: CdseAuth,
    bbox: Tuple[float, float, float, float],
    year: int,
    width: int = 256,
    height: int = 256,
    season_start: str = SEASON_START,
    season_end: str = SEASON_END,
    max_cloud_cover: float = 20.0,
) -> Tuple[np.ndarray, rasterio.Affine]:
    """
    Pull a per-pixel median composite of all clear Sentinel-2 L2A acquisitions in one season
    window directly into RAM via the CDSE Process API. The window stays a parameter until it is
    calibrated against real positive controls.

    Raises CdseApiError on any non-recoverable API failure. Cloudy seasons are not errors:
    they come back as a valid image with masked pixels.
    Error messages never include the response body, which can echo the tile geometry.
    """
    payload = {
        "input": {
            "bounds": {
                "bbox": list(bbox),
                "properties": {"crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84"},
            },
            "data": [
                {
                    "type": "sentinel-2-l2a",
                    "dataFilter": {
                        "timeRange": {
                            "from": f"{year}-{season_start}T00:00:00Z",
                            "to": f"{year}-{season_end}T23:59:59Z",
                        },
                        "maxCloudCoverage": max_cloud_cover,
                    },
                    # Default NEAREST turns 20 m bands into blocky pixels whose staircase edges
                    # look like fake right angles to Canny/Hough.
                    "processing": {"upsampling": "BICUBIC"},
                }
            ],
        },
        "output": {
            "width": width,
            "height": height,
            "responses": [{"identifier": "default", "format": {"type": "image/tiff"}}],
        },
        "evalscript": EVALSCRIPT_7BAND,
    }

    refreshed = False
    last_error = "unknown error"
    for attempt in range(1, 4):
        try:
            resp = requests.post(
                PROCESS_URL,
                headers={"Authorization": f"Bearer {auth.token}"},
                json=payload,
                timeout=60,
            )
        except requests.RequestException as err:
            last_error = f"network error ({err.__class__.__name__})"
            if attempt < 3:
                time.sleep(2 * attempt)
            continue

        if resp.ok:
            try:
                with rasterio.open(io.BytesIO(resp.content)) as src:
                    return src.read().astype(np.float32), src.transform
            except rasterio.errors.RasterioError as err:
                raise CdseApiError(f"unreadable GeoTIFF for {year} ({err.__class__.__name__})") from None

        status = resp.status_code
        if status == 401 and not refreshed:
            auth.refresh()
            refreshed = True
            continue
        if status == 403:
            raise CdseApiError(f"HTTP 403 for {year} (access denied or processing quota exhausted)")
        if status == 429 or status >= 500:
            last_error = f"HTTP {status}"
            if attempt < 3:
                time.sleep((4 if status == 429 else 2) * attempt)
            continue
        raise CdseApiError(f"HTTP {status} for {year}")

    raise CdseApiError(f"{last_error} for {year} after retries")


def fetch_multiyear_stack(
    auth: CdseAuth,
    bbox: Tuple[float, float, float, float],
    years: List[int],
    size: int = 256,
    season: Tuple[str, str] = (SEASON_START, SEASON_END),
) -> Tuple[List[int], np.ndarray, Optional[rasterio.Affine]]:
    """Download a 5-year (T, 7, H, W) multi-temporal stack for a single grid tile."""
    collected_years: List[int] = []
    arrays: List[np.ndarray] = []
    transform: Optional[rasterio.Affine] = None

    for y in years:
        arr, tf = fetch_yearly_composite(auth, bbox, y, width=size, height=size,
                                         season_start=season[0], season_end=season[1])
        valid_ratio = float(np.mean((arr[3] > -1.0) & np.isfinite(arr[3])))
        if valid_ratio < 0.40:
            continue
        collected_years.append(y)
        arrays.append(arr)
        if transform is None:
            transform = tf

    if not arrays:
        return [], np.empty((0, 7, size, size), dtype=np.float32), None

    return collected_years, np.stack(arrays, axis=0), transform


def fetch_recent_clear_scenes(
    bbox: Tuple[float, float, float, float],
    *,
    days_back: int = 10,
    max_cloud_cover: float = 20.0,
    top: int = 25,
) -> Optional[List[dict]]:
    """
    Query the free (0-PU) public CDSE OData Catalog for recent cloud-free Sentinel-2 L2A
    acquisitions intersecting `bbox`.

    Returns a list of lightweight dicts `[{"scene_id", "sensing_date", "cloud_cover"}]`,
    or `None` on transient API/network errors (so callers never mark scenes as rejected on error).
    Never logs coordinates or response payloads.
    """
    from datetime import timedelta

    min_lon, min_lat, max_lon, max_lat = bbox
    end_dt = datetime.now(timezone.utc)
    start_dt = end_dt - timedelta(days=max(1, int(days_back)))
    wkt = (
        f"POLYGON(({min_lon:.5f} {min_lat:.5f},{max_lon:.5f} {min_lat:.5f},"
        f"{max_lon:.5f} {max_lat:.5f},{min_lon:.5f} {max_lat:.5f},{min_lon:.5f} {min_lat:.5f}))"
    )
    odata_filter = (
        "Collection/Name eq 'SENTINEL-2' "
        "and Attributes/OData.CSC.StringAttribute/any(att:att/Name eq 'productType' and att/OData.CSC.StringAttribute/Value eq 'S2MSI2A') "
        f"and Attributes/OData.CSC.DoubleAttribute/any(att:att/Name eq 'cloudCover' and att/OData.CSC.DoubleAttribute/Value le {float(max_cloud_cover):.1f}) "
        f"and ContentDate/Start gt {start_dt.strftime('%Y-%m-%dT%H:%M:%SZ')} "
        f"and ContentDate/Start lt {end_dt.strftime('%Y-%m-%dT%H:%M:%SZ')} "
        f"and OData.CSC.Intersects(area=geography'SRID=4326;{wkt}')"
    )
    params = {
        "$filter": odata_filter,
        "$orderby": "ContentDate/Start desc",
        "$top": str(int(top)),
        "$expand": "Attributes",
    }
    try:
        resp = requests.get(CATALOG_ODATA_URL, params=params, timeout=25)
        if not resp.ok:
            return None
        payload = resp.json()
    except (requests.RequestException, ValueError):
        return None

    scenes: List[dict] = []
    for item in payload.get("value", []):
        scene_id = str(item.get("Name") or item.get("Id") or "").strip()
        if not scene_id:
            continue
        start_iso = str((item.get("ContentDate") or {}).get("Start") or "")
        sensing_date = start_iso[:10] if len(start_iso) >= 10 else ""
        cloud = None
        for att in item.get("Attributes") or []:
            if att.get("Name") == "cloudCover":
                try:
                    cloud = float(att.get("Value"))
                except (TypeError, ValueError):
                    cloud = None
                break
        scenes.append(
            {
                "scene_id": scene_id,
                "sensing_date": sensing_date,
                "cloud_cover": cloud,
            }
        )
    return scenes
