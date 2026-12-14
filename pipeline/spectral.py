"""Shared pure spectral / geometry helpers (arrays in, arrays out; no network, no files)."""
from typing import Dict, List, Tuple

import numpy as np


def band_scale_offset(item: Dict, asset: Dict) -> Tuple[float, float]:
    """(scale, offset) for one STAC band. Earth Search items flagged boa_offset_applied already had the
    -1000 DN removed from the COG, but raster:bands still lists offset -0.1."""
    rb = (asset.get("raster:bands") or [{}])[0]
    applied = item.get("properties", {}).get("earthsearch:boa_offset_applied")
    return float(rb.get("scale", 1.0)), 0.0 if applied else float(rb.get("offset", 0.0))


def disc_ring_masks(shape: Tuple[int, int], px_m: float, core_m: float,
                    ring_in_m: float, ring_out_m: float) -> Tuple[np.ndarray, np.ndarray]:
    """Core disc (r <= core_m) and annulus (ring_in_m <= r <= ring_out_m) around the array centre."""
    h, w = shape
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - (w - 1) / 2.0, yy - (h - 1) / 2.0) * px_m
    return r <= core_m, (r >= ring_in_m) & (r <= ring_out_m)


def sector_masks(ring: np.ndarray, n: int = 8) -> List[np.ndarray]:
    """Split an annulus around the array centre into n equal angular sectors."""
    h, w = ring.shape
    yy, xx = np.mgrid[0:h, 0:w]
    angle = np.arctan2(yy - (h - 1) / 2.0, xx - (w - 1) / 2.0) + np.pi
    index = np.floor(angle / (2.0 * np.pi / n)).astype(int) % n
    return [ring & (index == i) for i in range(n)]


def ratio0(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """(a - b) / (a + b), 0 where a + b == 0."""
    with np.errstate(all="ignore"):
        return np.where(a + b != 0, (a - b) / (a + b), 0.0)


def ring_z(core: np.ndarray, ring: np.ndarray) -> float:
    """(median core - median ring) / (1.4826 * MAD ring): a patchwork of parcels in the ring inflates
    the pooled SD of Cohen's d, while the ring median and MAD ignore the odd bright or dark field."""
    core, ring = core[np.isfinite(core)], ring[np.isfinite(ring)]
    if core.size < 10 or ring.size < 10:
        return float("nan")
    ring_med = float(np.median(ring))
    mad = 1.4826 * float(np.median(np.abs(ring - ring_med)))
    return float((np.median(core) - ring_med) / mad) if mad > 0 else float("nan")


def spectral_maps(raw: np.ndarray, bands: int) -> Dict[str, np.ndarray]:
    """
    raw: (T, bands, H, W) with NaN where no clear sample. Returns {NDMI, BSI, NDBI, VIS[, TCB, TCW]}.
    The 7-band stack has no B08/B11, so they are rebuilt from R and the NDVI/NDMI medians; each
    per-band median can come from a different date, so 7-band BSI is an approximation.
    """
    if bands == 12:
        from benchmarks.a3_real_sites import B, metric_maps  # a3 imports this module

        out = {k: v for k, v in metric_maps(raw).items() if k in ("NDMI", "BSI", "TCB", "TCW")}
        b = {k: raw[:, B[k]] for k in ("B02", "B03", "B04", "B08", "B11")}
    else:
        r, g, bl, ndvi, _ndre, ndmi, _ndbi = (raw[:, i] for i in range(7))
        with np.errstate(all="ignore"):
            b08 = r * (1 + ndvi) / (1 - ndvi)
            b11 = b08 * (1 - ndmi) / (1 + ndmi)
        b = {"B02": bl, "B03": g, "B04": r, "B08": b08, "B11": b11}
        out = {"NDMI": ndmi, "BSI": ratio0(b["B11"] + b["B04"], b["B08"] + b["B02"])}
    out["NDBI"] = ratio0(b["B11"], b["B08"])
    out["VIS"] = (b["B02"] + b["B03"] + b["B04"]) / 3.0
    valid = np.all(np.isfinite(raw), axis=1)
    return {k: np.where(valid, v, np.nan).astype(np.float32) for k, v in out.items()}


def yearly_zmaps(cube: np.ndarray, ring: np.ndarray) -> np.ndarray:
    """(T, H, W) -> per-year (x - ring median) / (1.4826 MAD ring)."""
    out = np.full(cube.shape, np.nan, np.float32)
    for t in range(cube.shape[0]):
        ref = cube[t][ring & np.isfinite(cube[t])]
        if ref.size < 10:
            continue
        med = np.median(ref)
        mad = 1.4826 * np.median(np.abs(ref - med))
        if mad > 0:
            out[t] = (cube[t] - med) / mad
    return out
