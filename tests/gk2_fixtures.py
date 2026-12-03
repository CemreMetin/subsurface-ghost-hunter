"""Tiny synthetic GÖKTÜRK-2 bundles (KML + LZMA zip + 4-band UTM GeoTIFF) for offline tests."""
import zipfile
from pathlib import Path
from typing import Optional, Tuple

import numpy as np
import rasterio
from rasterio.transform import from_origin
from rasterio.warp import transform

UTM = "EPSG:32636"
X0, Y0 = 500000.0, 4200000.0  # synthetic UTM origin, not a site
PX = 2.5

KML = """<?xml version="1.0" encoding="utf-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><ExtendedData><SchemaData>
<SimpleData name="date">{date}</SimpleData><SimpleData name="cloud">{cloud}</SimpleData>
</SchemaData></ExtendedData><Polygon><outerBoundaryIs><LinearRing><coordinates>{coords}</coordinates>
</LinearRing></outerBoundaryIs></Polygon></Placemark></Document></kml>
"""


def utm_to_lonlat(xs, ys):
    return transform(UTM, "EPSG:4326", list(xs), list(ys))


def bbox_lonlat(x_min: float, y_min: float, x_max: float, y_max: float) -> Tuple[float, float, float, float]:
    lons, lats = utm_to_lonlat([x_min, x_max, x_min, x_max], [y_min, y_min, y_max, y_max])
    return min(lons), min(lats), max(lons), max(lats)


def write_tif(path: Path, data: np.ndarray, x_min: float, y_max: float, crs: str = UTM, px=(PX, PX)) -> Path:
    bands = data if data.ndim == 3 else data[None]
    with rasterio.open(path, "w", driver="GTiff", width=bands.shape[2], height=bands.shape[1], count=bands.shape[0],
                       dtype=bands.dtype, crs=crs, transform=from_origin(x_min, y_max, px[0], px[1]), nodata=0) as ds:
        ds.write(bands)
    return path


def write_scene(bundle: Path, stem: str, date: Optional[str], x_min: float, y_min: float, w_px: int, h_px: int,
                cloud: float = 0.0, field: Optional[np.ndarray] = None) -> Path:
    """One tile: KML footprint + '<stem>-L3.zip' holding '<stem>.tif' (R, G, B, NIR int16)."""
    bundle.mkdir(parents=True, exist_ok=True)
    y_max = y_min + h_px * PX
    x_max = x_min + w_px * PX
    data = np.empty((4, h_px, w_px), dtype=np.int16)
    base = np.full((h_px, w_px), 200.0) if field is None else field
    data[0], data[1], data[2], data[3] = base, base * 1.2, base * 1.1, base * 2.0
    tif = write_tif(bundle / f"{stem}.tif", data, x_min, y_max)
    with zipfile.ZipFile(bundle / f"{stem}-L3.zip", "w", compression=zipfile.ZIP_LZMA) as zf:
        zf.write(tif, f"{stem}.tif")
    tif.unlink()
    lons, lats = utm_to_lonlat([x_min, x_max, x_max, x_min, x_min], [y_min, y_min, y_max, y_max, y_min])
    coords = " ".join(f"{lo:.7f},{la:.7f}" for lo, la in zip(lons, lats))
    date_tag = f"{date} 00:00:00" if date else "unknown"
    (bundle / f"{stem}.kml").write_text(KML.format(date=date_tag, cloud=cloud, coords=coords), encoding="utf-8")
    return bundle / f"{stem}.kml"
