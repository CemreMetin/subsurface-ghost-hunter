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

# 7 output bands: [R, G, B, NDVI, NDRE, NDMI, NDBI]
EVALSCRIPT_7BAND = """
//VERSION=3
function setup() {
  return {
    input: [{
      bands: ["B02", "B03", "B04", "B05", "B08", "B8A", "B11", "SCL", "dataMask"]
    }],
    output: { bands: 7, sampleType: "FLOAT32" }
  };
}
function safeIndex(a, b) {
  let d = a + b;
  return d === 0 ? 0 : (a - b) / d;
}
function evaluatePixel(s) {
  // Mask out swath edges, clouds, cloud shadows, cirrus, and snow
  if (s.dataMask === 0 || [0, 1, 3, 8, 9, 10, 11].includes(s.SCL)) {
    return [0, 0, 0, -9999, -9999, -9999, -9999];
  }
  let ndvi = safeIndex(s.B08, s.B04);
  let ndre = safeIndex(s.B8A, s.B05);
  let ndmi = safeIndex(s.B08, s.B11);
  let ndbi = safeIndex(s.B11, s.B08);
  return [s.B04, s.B03, s.B02, ndvi, ndre, ndmi, ndbi];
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
    """Return the last `num_years` spring/early-summer crop-mark seasons."""
    now = datetime.now(timezone.utc)
    if reference_year is None:
        end_year = now.year if (now.month > 5 or (now.month == 5 and now.day >= 20)) else now.year - 1
    else:
        end_year = reference_year
    return [end_year - i for i in range(num_years - 1, -1, -1)]


def fetch_yearly_composite(
    auth: CdseAuth,
    bbox: Tuple[float, float, float, float],
    year: int,
    width: int = 256,
    height: int = 256,
    season_start: str = "05-10",
    season_end: str = "07-10",
    max_cloud_cover: float = 20.0,
) -> Tuple[np.ndarray, rasterio.Affine]:
    """
    Pull the least-cloudy Sentinel-2 L2A composite for one dry-transition season (May-July)
    directly into RAM via the CDSE Process API.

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
                        "mosaickingOrder": "leastCC",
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
) -> Tuple[List[int], np.ndarray, Optional[rasterio.Affine]]:
    """Download a 5-year (T, 7, H, W) multi-temporal stack for a single grid tile."""
    collected_years: List[int] = []
    arrays: List[np.ndarray] = []
    transform: Optional[rasterio.Affine] = None

    for y in years:
        arr, tf = fetch_yearly_composite(auth, bbox, y, width=size, height=size)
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
