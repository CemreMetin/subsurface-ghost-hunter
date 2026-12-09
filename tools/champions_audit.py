"""
5-year (2021-2025) 0-PU Sentinel-2 audit of chosen finalists: yearly NDMI/BSI core-vs-ring z, 5-year
TCB/TCW (Shi & Xu 2019), VIS and NDBI, a dry-persistence count and a volcanic/dark-rock flag, plus a
4-panel figure (GK2 RGB, GK2 NIR, 5-year dry z map, GLO-30 relief).

  pers_dry       years with NDMI z < -0.3 and BSI z > +0.3 (dry, bare core in that year)
  volcanic flag  (TCB z < -1.5 and TCW z > +0.5) or VIS z < -1.5: a core darker than its ring, which on the
                 Cappadocian plateau is more often basalt, ignimbrite or a burnt field than a mound

Reads data/v8_hunt/aksaray_finalists_shortlist.json; writes the gitignored aksaray_champions_audit.json and
journal/personal/aksaray_champions_audit.png. Coordinates are decrypted in memory only and never printed
or sent anywhere except the Sentinel-2 STAC search and COG reads.
Usage: python -m tools.champions_audit HASH_PREFIX[=LABEL] ... [--gk2-dir DIR]
"""
import argparse
import json
import math
import os
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import numpy as np

from benchmarks.a3_real_sites import ring_z
from benchmarks.injection_recovery import _load_dotenv
from benchmarks.s1_bare_soil import HALF_M, N, _ratio, masks, search
from core.crypto import decrypt_coords, require_secret
from pipeline.dem import load_dem
from pipeline.gokturk import ensure_extracted, index_bundle, read_gokturk_chip, scenes_covering

SHORTLIST = Path("data/v8_hunt/aksaray_finalists_shortlist.json")
OUT_JSON = Path("data/v8_hunt/aksaray_champions_audit.json")
OUT_PNG = Path("journal/personal/aksaray_champions_audit.png")
AUDIT_YEARS = (2021, 2022, 2023, 2024, 2025)
BANDS = ("blue", "green", "red", "nir", "swir16", "swir22", "scl")


def pers_dry(yr_ndmi: Sequence[Optional[float]], yr_bsi: Sequence[Optional[float]]) -> int:
    return sum(1 for n, b in zip(yr_ndmi, yr_bsi) if n is not None and b is not None and n < -0.3 and b > 0.3)


def volcanic_flag(tcb_z: float, tcw_z: float, vis_z: float) -> bool:
    return bool((tcb_z < -1.5 and tcw_z > 0.5) or vis_z < -1.5)


def read_6band(item: Dict, lat: float, lon: float) -> Optional[Dict[str, np.ndarray]]:
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.warp import transform
    from rasterio.windows import from_bounds

    out = {}
    with rasterio.Env(AWS_NO_SIGN_REQUEST="YES", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY="3"):
        for key in BANDS:
            asset = item["assets"].get(key)
            if asset is None:
                return None
            with rasterio.open(asset["href"]) as ds:
                xs, ys = transform("EPSG:4326", ds.crs, [lon], [lat])
                win = from_bounds(xs[0] - HALF_M, ys[0] - HALF_M, xs[0] + HALF_M, ys[0] + HALF_M, ds.transform)
                arr = ds.read(1, window=win, out_shape=(N, N), boundless=True, fill_value=0,
                              resampling=Resampling.nearest).astype(np.float32)
            if key == "scl":
                out[key] = arr
            else:
                rb = (asset.get("raster:bands") or [{}])[0]
                out[key] = np.where(arr > 0, arr * float(rb.get("scale", 1.0)) + float(rb.get("offset", 0.0)), np.nan)
    return out


def indices(scenes: List[Dict[str, np.ndarray]]) -> Dict[str, np.ndarray]:
    st = {k: np.stack([s[k] for s in scenes]) for k in BANDS}
    b2, b3, b4, b8, b11, b12 = (st[k] for k in ("blue", "green", "red", "nir", "swir16", "swir22"))
    valid = np.isin(st["scl"], (4, 5))
    layers = dict(
        NDMI=_ratio(b8, b11), BSI=_ratio(b11 + b4, b8 + b2), NDBI=_ratio(b11, b8), VIS=(b2 + b3 + b4) / 3.0,
        TCB=0.3510 * b2 + 0.3813 * b3 + 0.3437 * b4 + 0.7196 * b8 + 0.2396 * b11 + 0.1949 * b12,
        TCW=0.2578 * b2 + 0.2305 * b3 + 0.0883 * b4 + 0.1071 * b8 - 0.7611 * b11 - 0.5308 * b12,
    )
    return {k: np.nanmedian(np.where(valid, v, np.nan), axis=0) for k, v in layers.items()}


def audit_one(c: Dict, label: str, lat: float, lon: float) -> Dict:
    core, ring = masks(N)
    yr_ndmi, yr_bsi, every = [], [], []
    for y in AUDIT_YEARS:
        scenes = [sc for it in search(lat, lon, f"{y}-08-01", f"{y}-09-30") if (sc := read_6band(it, lat, lon))]
        every += scenes
        idx = indices(scenes) if scenes else None
        for store, key in ((yr_ndmi, "NDMI"), (yr_bsi, "BSI")):
            z = float(ring_z(idx[key][core], idx[key][ring])) if idx else float("nan")
            store.append(round(z, 2) if math.isfinite(z) else None)
    if not every:
        raise RuntimeError(f"{label}: no Sentinel-2 scenes in {AUDIT_YEARS}")
    idx5 = indices(every)
    z5 = {k: float(ring_z(idx5[k][core], idx5[k][ring])) for k in ("NDMI", "BSI", "TCB", "TCW", "VIS")}
    n_dry = pers_dry(yr_ndmi, yr_bsi)
    return dict(
        label=label, hash_id=c["coord_hash"][:16], cell=c["cell"], height_m=c["height_m"], plain_sd_m=c["plain_sd_m"],
        iso_frac=c["dem_iso_frac"], max_slope_deg=c["max_slope_deg"], road_dist_km=c["road_dist_km"],
        years=list(AUDIT_YEARS), yr_ndmi_z=yr_ndmi, yr_bsi_z=yr_bsi, pers_dry=f"{n_dry}/{len(AUDIT_YEARS)}",
        **{f"{k.lower()}_z_5yr": round(v, 2) for k, v in z5.items()},
        bright_core=round(float(np.nanmedian(idx5["VIS"][core])), 3),
        ndbi_core=round(float(np.nanmedian(idx5["NDBI"][core])), 3),
        volcanic_tcb_tcw_flag=volcanic_flag(z5["TCB"], z5["TCW"], z5["VIS"]),
        _idx5=idx5,
    )


def plot(rows: List[Dict], chips: List[Optional[np.ndarray]], dems: List[np.ndarray], out_png: Path = OUT_PNG) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle

    core, ring = masks(N)
    fig, axes = plt.subplots(len(rows), 4, figsize=(16.5, 4.2 * len(rows)), facecolor="#0d1117", squeeze=False)
    for ax_row, r, chip, dem in zip(axes, rows, chips, dems):
        for ax in ax_row:
            ax.set_facecolor("#0d1117")
            ax.axis("off")
        title = dict(color="#e6edf3", fontsize=9)
        if chip is not None:
            rgb = np.transpose(chip[:3], (1, 2, 0))
            ok = np.all(rgb > 0, axis=-1)
            lo, hi = np.percentile(rgb[ok], [2, 98], axis=0)
            ax_row[0].imshow(np.clip((rgb - lo) / np.maximum(hi - lo, 1.0), 0, 1))
            nir = chip[3]
            lo, hi = np.percentile(nir[nir > 0], [2, 98])
            ax_row[1].imshow(np.clip((nir - lo) / max(hi - lo, 1.0), 0, 1), cmap="inferno")
            r_px = 120.0 / 2.5  # chips are on a square 2.5 m grid
            for ax, col in ((ax_row[0], "#ff6b6b"), (ax_row[1], "#58a6ff")):
                ax.add_patch(Circle((chip.shape[2] / 2, chip.shape[1] / 2), r_px, fill=False, ec=col, ls="--"))
        ax_row[0].set_title(f"{r['label']}\nGK2 2.5 m RGB | h={r['height_m']} m road={r['road_dist_km']} km", **title)
        ax_row[1].set_title("GK2 2.5 m NIR", **title)
        dry = (r["_idx5"]["BSI"] - r["_idx5"]["NDMI"]) / 2.0
        med = float(np.nanmedian(dry[ring]))
        mad = float(np.nanmedian(np.abs(dry[ring] - med))) * 1.4826 + 1e-6
        ax_row[2].imshow((dry - med) / mad, cmap="RdYlBu_r", vmin=-3, vmax=3)
        ax_row[2].add_patch(Circle((N / 2, N / 2), 10.0, fill=False, ec="#ffffff", ls="--"))
        ax_row[2].set_title(f"5-yr S2 dry ({r['pers_dry']}) | BSI {r['bsi_z_5yr']:+.2f} NDMI {r['ndmi_z_5yr']:+.2f}\n"
                            f"TCB {r['tcb_z_5yr']:+.2f} TCW {r['tcw_z_5yr']:+.2f} VIS {r['vis_z_5yr']:+.2f} "
                            f"| volc={r['volcanic_tcb_tcw_flag']}",
                            color="#ff6b6b" if r["volcanic_tcb_tcw_flag"] else "#ffd166", fontsize=8.8)
        ax_row[3].imshow(dem - np.nanmedian(dem), cmap="terrain", vmin=-4, vmax=max(8, r["height_m"] + 1))
        ax_row[3].plot(dem.shape[1] / 2, dem.shape[0] / 2, "r+", ms=10, mew=1.5)
        ax_row[3].set_title(f"GLO-30 | h={r['height_m']} m iso={r['iso_frac']:.2f} slope={r['max_slope_deg']}°", **title)
    fig.suptitle("5-year (2021-2025) 0-PU Sentinel-2 + 2.5 m GK2 + GLO-30 audit", color="#58a6ff", fontsize=13)
    plt.tight_layout(rect=[0, 0, 1, 0.955])
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=150, facecolor="#0d1117")
    plt.close(fig)


def main(argv: Optional[List[str]] = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("targets", nargs="+", help="coord_hash prefix, optionally =LABEL")
    ap.add_argument("--gk2-dir", type=Path, default=None, help="GÖKTÜRK-2 bundle (default: $GK2_BUNDLE_DIR)")
    ap.add_argument("--shortlist", type=Path, default=SHORTLIST)
    ap.add_argument("--out", type=Path, default=OUT_JSON, help="audit JSON; the figure goes to journal/personal/<stem>.png")
    args = ap.parse_args(argv)
    _load_dotenv()
    secret = require_secret(os.environ.get("COORD_SECRET", "").strip(), "COORD_SECRET")
    gk2_dir = args.gk2_dir or (Path(os.environ["GK2_BUNDLE_DIR"]) if os.environ.get("GK2_BUNDLE_DIR") else None)
    gk2 = index_bundle(gk2_dir) if gk2_dir and gk2_dir.exists() else []
    finalists = json.loads(args.shortlist.read_text(encoding="utf-8"))
    rows, chips, dems = [], [], []
    for t in args.targets:
        prefix, _, label = t.partition("=")
        c = next(f for f in finalists if f["coord_hash"].startswith(prefix))
        lat, lon = decrypt_coords(c["enc_coords"], secret)
        r = audit_one(c, label or prefix, lat, lon)
        print(f"{r['label']} ({r['cell']}): pers_dry={r['pers_dry']} NDMI={r['ndmi_z_5yr']:+.2f} BSI={r['bsi_z_5yr']:+.2f} "
              f"TCB={r['tcb_z_5yr']:+.2f} TCW={r['tcw_z_5yr']:+.2f} VIS={r['vis_z_5yr']:+.2f} "
              f"volc={r['volcanic_tcb_tcw_flag']}", flush=True)
        chip = next((ch for sc in scenes_covering(lon, lat, gk2)
                     for ch, frac in [read_gokturk_chip(ensure_extracted(sc), lon, lat, half_m=400.0)] if frac > 0.5), None)
        dlat, dlon = 600.0 / 111320.0, 600.0 / (111320.0 * math.cos(math.radians(lat)))
        rows.append(r)
        chips.append(chip)
        dems.append(load_dem((lon - dlon, lat - dlat, lon + dlon, lat + dlat))[0])
    out_png = OUT_PNG.with_name(args.out.stem + ".png")
    plot(rows, chips, dems, out_png)
    args.out.write_text(json.dumps([{k: v for k, v in r.items() if not k.startswith("_")} for r in rows],
                                   indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved {args.out} and {out_png}", flush=True)


if __name__ == "__main__":
    main()
