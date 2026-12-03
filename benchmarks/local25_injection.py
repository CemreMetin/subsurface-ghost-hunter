"""
Offline injection-recovery benchmark for the local 2.5 m multi-epoch detector (tools/local_25m_hunt.py).

Background (5 m working grid, 2 x 2 km, units of per-pixel noise sigma): a grid of farm parcels whose
offset is redrawn every epoch (crop rotation, sigma 1.5), plus pixel noise. A flat disc of the given
diameter and contrast is injected with the same sign in every epoch. Each epoch goes through the real
robust_local_z -> unsigned_sign_pure_persistence -> extract_compact_blobs chain; a disc counts as
recovered if a blob centre lies within max(diameter / 2, 20 m) of it. Every other blob is a false positive.

Synthetic only: it measures what the chain can resolve, not what real GÖKTÜRK-2 fields look like.
Usage: python -m benchmarks.local25_injection
"""
import argparse
import math
from typing import Dict, Sequence

import numpy as np

from tools.local_25m_hunt import (
    SCAN_PX_M,
    extract_compact_blobs,
    robust_local_z,
    unsigned_sign_pure_persistence,
)

SIZE_PX = 400
PARCEL_PX = 50  # 250 m parcels
DIAMETERS_M = (40.0, 80.0, 120.0, 160.0, 240.0, 320.0)


def _background(rng: np.random.Generator) -> np.ndarray:
    n = SIZE_PX // PARCEL_PX + 1
    parcels = rng.normal(0.0, 1.5, (n, n))
    field = np.kron(parcels, np.ones((PARCEL_PX, PARCEL_PX)))[:SIZE_PX, :SIZE_PX]
    return (field + rng.normal(0.0, 1.0, (SIZE_PX, SIZE_PX))).astype(np.float32)


def run_case(diam_m: float, amplitude: float, sigma_px: float, epochs: int, rng: np.random.Generator):
    """One scene: (recovered, false-positive blob count)."""
    margin = int(math.ceil(diam_m / SCAN_PX_M)) + 10
    cy, cx = rng.integers(margin, SIZE_PX - margin, size=2)
    yy, xx = np.mgrid[0:SIZE_PX, 0:SIZE_PX]
    disc = np.hypot(xx - cx, yy - cy) * SCAN_PX_M <= diam_m / 2.0
    zs = []
    for _ in range(epochs):
        f = _background(rng)
        f[disc] += amplitude
        zs.append(robust_local_z(f, sigma_px))
    net, mean_abs, sign = unsigned_sign_pure_persistence(zs)
    blobs = extract_compact_blobs(net, mean_abs, sign, px_m=SCAN_PX_M, min_dates=2)
    tol_px = max(diam_m / 2.0, 20.0) / SCAN_PX_M
    hits = [math.hypot(b["cx"] - cx, b["cy"] - cy) <= tol_px for b in blobs]
    return any(hits), len(hits) - sum(hits)


def run_benchmark(
    diameters: Sequence[float] = DIAMETERS_M,
    amplitude: float = 3.0,
    sigma_px: float = 30.0,
    epochs: int = 3,
    n_per_diam: int = 10,
    seed: int = 2863,
) -> Dict[float, Dict[str, float]]:
    """{diameter_m: {'recovery': fraction, 'fp_per_km2': false-positive blobs per km2}}."""
    rng = np.random.default_rng(seed)
    km2 = (SIZE_PX * SCAN_PX_M / 1000.0) ** 2
    out = {}
    for d in diameters:
        rec, fp = 0, 0
        for _ in range(n_per_diam):
            hit, n_fp = run_case(d, amplitude, sigma_px, epochs, rng)
            rec += hit
            fp += n_fp
        out[d] = {"recovery": rec / n_per_diam, "fp_per_km2": round(fp / (n_per_diam * km2), 2)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--amplitude", type=float, nargs="+", default=[2.0, 3.0])
    ap.add_argument("--sigma-px", type=float, nargs="+", default=[30.0, 60.0])
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--n", type=int, default=20)
    args = ap.parse_args()
    for amp in args.amplitude:
        for sig in args.sigma_px:
            res = run_benchmark(amplitude=amp, sigma_px=sig, epochs=args.epochs, n_per_diam=args.n)
            cells = "  ".join(f"{d:.0f}m={r['recovery']:.2f}" for d, r in res.items())
            fp = np.mean([r["fp_per_km2"] for r in res.values()])
            print(f"amp={amp:.1f}sd sigma={sig * SCAN_PX_M:.0f}m epochs={args.epochs}: {cells}  FP/km2={fp:.2f}")


if __name__ == "__main__":
    main()
