import argparse
import glob
import json
import math
import os
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import matplotlib.pyplot as plt
from matplotlib.widgets import Button
import numpy as np
import pandas as pd

from core.crypto import decrypt_coords

plt.rcParams["toolbar"] = "None"
# Prevent Matplotlib built-in shortcuts from stealing 'g' (grid), 'q' (quit), 'h' (home), 'k', 'c'
plt.rcParams["keymap.grid"] = []
plt.rcParams["keymap.grid_minor"] = []
plt.rcParams["keymap.quit"] = []
plt.rcParams["keymap.xscale"] = []  # 'k'
plt.rcParams["keymap.back"] = []  # 'c' (and 'left', which is Undo here)
plt.rcParams["keymap.home"] = []  # 'h' (HD 2.5m + CORONA toggle)

KULTURENVANTERI_URL = "https://kulturenvanteri.com/harita/#15/{lat:.5f}/{lon:.5f}"
CORONA_URL = "https://corona.cast.uark.edu/atlas"


def corona_url(lat: float, lon: float, zoom: int = 15) -> str:
    """The atlas map reads #center=x,y&zoom=z in Web Mercator metres (EPSG:900913)."""
    r = 6378137.0
    x = r * math.radians(lon)
    y = r * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    return f"{CORONA_URL}#center={round(x)},{round(y)}&zoom={zoom}"


def _load_local_env(env_path: str = ".env") -> None:
    """Tiny zero-dependency .env loader for local COORD_SECRET / LOCAL_25M_BUNDLE."""
    p = Path(env_path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def stretch_rgb(chip: np.ndarray) -> np.ndarray:
    """Per-channel 2-98% contrast stretch for a (4, H, W) GÖKTÜRK-2 R/G/B/NIR chip."""
    valid = (chip[0] > 0) & (chip[3] > 0)
    out = np.zeros((chip.shape[1], chip.shape[2], 3), dtype=np.float32)
    for ch in range(3):
        vals = chip[ch][valid]
        if vals.size:
            lo, hi = np.percentile(vals, [2, 98])
            out[..., ch] = np.clip((chip[ch] - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
    return out


def stretch_gray(arr: np.ndarray) -> np.ndarray:
    """2-98% contrast stretch for a single-band 1968 CORONA chip."""
    valid = arr > 0
    if not np.any(valid):
        return np.zeros_like(arr, dtype=np.float32)
    lo, hi = np.percentile(arr[valid], [2, 98])
    return np.clip((arr - lo) / max(hi - lo, 1e-6), 0.0, 1.0).astype(np.float32)


def load_local25_json(json_path: str | Path) -> Dict:
    """Load an encrypted tools/local_25m_hunt.py JSON summary into triage batch arrays."""
    records = json.loads(Path(json_path).read_text(encoding="utf-8"))
    n = len(records)
    hash_ids = np.array([str(r.get("coord_hash", f"L25-{i:03d}")) for i, r in enumerate(records)], dtype=object)
    enc_coords = np.array([str(r.get("enc_coords", "")) for r in records], dtype=object)
    scalars = np.zeros((n, 8), dtype=np.float32)
    for i, r in enumerate(records):
        scalars[i, 0] = float(r.get("priority_score", 0.0))
        scalars[i, 1] = float(r.get("persist_dates", 0)) / max(float(r.get("n_epochs", 2)), 1.0)
        scalars[i, 2] = float(r.get("med_abs_z", 0.0))
        scalars[i, 3] = float(r.get("diam_m", 0.0))
        scalars[i, 4] = float(r.get("circularity", 0.0))
    return {
        "hash_ids": hash_ids,
        "enc_coords": enc_coords,
        "scalars": scalars,
        "local25_records": records,
    }


class GhostTriageUI:
    def __init__(
        self,
        batch_path: str,
        log_dir: str = "triage_logs",
        bundle_dir: Optional[str | Path] = None,
        corona_dir: Optional[str | Path] = None,
        hd_half_m: float = 400.0,
    ):
        _load_local_env()
        self.npz_path = str(batch_path)
        self.log_dir = log_dir
        os.makedirs(self.log_dir, exist_ok=True)
        self.coord_secret = os.environ.get("COORD_SECRET", "").strip()
        self.hd_half_m = float(hd_half_m)

        # Optional local 2.5 m GÖKTÜRK-2 + 1968 CORONA bundle
        env_bundle = os.environ.get("LOCAL_25M_BUNDLE", "").strip()
        self.bundle_dir = Path(bundle_dir) if bundle_dir else (Path(env_bundle) if env_bundle else None)
        self.corona_dir = Path(corona_dir) if corona_dir else self.bundle_dir
        self._gk2_scenes = None
        self._corona_paths: Optional[List[Path]] = None
        self._hd_cache: Dict[Tuple[float, float], Dict] = {}

        # Optional Itiner-e 2025 Roman road cache (0-network, non-vetoing HUD info)
        self._road_segs = None
        self._load_roads_optional()

        if self.npz_path.lower().endswith(".json"):
            jdata = load_local25_json(self.npz_path)
            self.hash_ids = jdata["hash_ids"]
            self.enc_coords = jdata["enc_coords"]
            self.scalars = jdata["scalars"]
            self.local25_records = jdata["local25_records"]
            self.rgb_patches = None
            self.cropmark_patches = None
            self.ndmi_patches = None
            self.persistence_patches = None
            self.edge_overlays = None
            self.yearly_profiles = None
            self.years = None
            self.dem_patches = None
            self.mound_scalars = None
            self.mode = "local25"
            self.hd_mode = True
        else:
            data = np.load(self.npz_path, allow_pickle=True)
            self.hash_ids = data["hash_ids"]
            self.enc_coords = data["encrypted_coords"]
            self.rgb_patches = data["rgb_patches"]
            self.cropmark_patches = data["cropmark_patches"]
            self.ndmi_patches = data["ndmi_patches"]
            self.persistence_patches = data["persistence_patches"]
            self.edge_overlays = data["edge_overlays"]
            self.yearly_profiles = data["yearly_profiles"]
            self.years = data["years"]
            self.scalars = data["scalars"]
            self.local25_records = None
            # Optional V8 mound fields; V6 ghost batches have none of them.
            self.dem_patches = data["dem_patches"] if "dem_patches" in data.files else None
            self.mound_scalars = data["mound_scalars"] if "mound_scalars" in data.files else None
            self.mode = str(data["candidate_mode"]) if "candidate_mode" in data.files else "ghost"
            self.hd_mode = self.bundle_dir is not None and self.bundle_dir.exists()

        # Review highest priority / Ghost Index first, skipping already-reviewed IDs for this batch
        full_order = np.argsort(-self.scalars[:, 0]) if len(self.scalars) else np.array([], dtype=int)
        reviewed = self._load_reviewed_ids()
        if reviewed:
            keep_order = [int(i) for i in full_order if str(self.hash_ids[int(i)]) not in reviewed]
            if keep_order:
                print(f"Resuming: skipped {len(full_order) - len(keep_order)} already-triaged candidates.")
                full_order = np.array(keep_order, dtype=int)
        self.order = full_order
        self.total = len(self.order)
        self.idx = 0
        self.decisions = {}

        self.setup_ui()
        self.update_plot()

    def _load_reviewed_ids(self) -> set:
        batch_name = os.path.basename(self.npz_path)
        suffix = {"mound": "mounds", "local25": "local25"}.get(self.mode, "ghosts")
        seen = set()
        for label in ("verified", "rejected", "flagged", "known_positive_control"):
            csv_path = os.path.join(self.log_dir, f"{label}_{suffix}.csv")
            if os.path.exists(csv_path) and os.path.getsize(csv_path) > 0:
                try:
                    df = pd.read_csv(csv_path, dtype={"hash_id": str})
                    if "source_batch" in df.columns:
                        df = df[df["source_batch"] == batch_name]
                    seen.update(df["hash_id"].astype(str).tolist())
                except Exception:
                    pass
        return seen

    def _load_roads_optional(self) -> None:
        try:
            from pipeline.roads import DEFAULT_CACHE as ROADS_CACHE, load_roads

            if Path(ROADS_CACHE).exists():
                self._road_segs = load_roads(ROADS_CACHE)
        except Exception:
            self._road_segs = None

    def _ensure_hd_index(self) -> None:
        if self._gk2_scenes is not None:
            return
        self._gk2_scenes = []
        self._corona_paths = []
        try:
            from pipeline.gokturk import index_bundle

            if self.bundle_dir and self.bundle_dir.exists():
                self._gk2_scenes = index_bundle(self.bundle_dir)
            if self.corona_dir and self.corona_dir.exists():
                self._corona_paths = [
                    p for p in sorted(self.corona_dir.glob("*.tif")) if "(1)" not in p.name
                ]
        except Exception:
            self._gk2_scenes = []
            self._corona_paths = []

    def _get_hd_chips(self, lat: Optional[float], lon: Optional[float]) -> Dict:
        if lat is None or lon is None:
            return {"rgb": None, "ndvi": None, "bright": None, "corona": None, "dem": None, "gk2_date": None}
        key = (round(lat, 5), round(lon, 5))
        if key in self._hd_cache:
            return self._hd_cache[key]

        self._ensure_hd_index()
        res: Dict = {"rgb": None, "ndvi": None, "bright": None, "corona": None, "dem": None, "gk2_date": None}
        try:
            from pipeline.gokturk import (
                compute_gokturk_indices,
                ensure_extracted,
                read_corona_chip,
                read_gokturk_chip,
                scenes_covering,
            )

            if self._gk2_scenes:
                from pipeline.gokturk import DEFAULT_CACHE_DIR

                for sc in scenes_covering(lon, lat, self._gk2_scenes, max_cloud_pct=10.0):
                    tif = Path(DEFAULT_CACHE_DIR) / f"{sc.stem}.tif"
                    if not tif.exists():
                        continue  # Never freeze the GUI thread unpacking an 800 MB LZMA zip
                    arr, vf = read_gokturk_chip(tif, lon, lat, half_m=self.hd_half_m)
                    if arr is not None and vf >= 0.4:
                        ix = compute_gokturk_indices(arr)
                        res["rgb"] = stretch_rgb(arr)
                        res["ndvi"] = ix["NDVI"]
                        res["bright"] = ix["BRIGHT"]
                        res["gk2_date"] = sc.date
                        break
            if self._corona_paths:
                cor, cf = read_corona_chip(self._corona_paths, lon, lat, half_m=self.hd_half_m)
                if cor is not None and cf >= 0.05:
                    res["corona"] = stretch_gray(cor)
        except Exception:
            pass

        # Instant local-only 30 m GLO-30 DEM relief chip (zero network; reads data/dem_cache/)
        try:
            from pipeline.dem import DEM_CACHE, pad_bbox, tile_name
            import rasterio
            from rasterio.windows import from_bounds

            tif_dem = Path(DEM_CACHE) / f"{tile_name(math.floor(lat), math.floor(lon))}.tif"
            if tif_dem.exists():
                bb = pad_bbox((lon, lat, lon, lat), 600.0)
                with rasterio.open(tif_dem) as ds:
                    win = from_bounds(*bb, ds.transform)
                    arr = ds.read(1, window=win, boundless=True, fill_value=np.nan).astype(np.float32)
                if np.any(np.isfinite(arr)):
                    res["dem"] = arr - float(np.nanmedian(arr))
        except Exception:
            pass

        self._hd_cache[key] = res
        return res

    def _road_hud_suffix(self, lat: Optional[float], lon: Optional[float]) -> str:
        if lat is None or lon is None or not self._road_segs:
            return ""
        try:
            from pipeline.roads import annotate_point

            ann = annotate_point(lon, lat, self._road_segs)
            d = ann.get("road_dist_km")
            wins = ann.get("station_windows") or []
            parts = []
            if d is not None:
                parts.append(f"Road: {d:.2f} km")
            if wins:
                parts.append(f"Win: {','.join(wins)}")
            return (" | " + " ".join(parts)) if parts else ""
        except Exception:
            return ""

    def toggle_hd(self) -> None:
        if self.mode == "local25":
            return
        self.hd_mode = not self.hd_mode
        self.update_plot()

    def _decrypt_current(self, row_idx: int):
        if not self.coord_secret:
            return None, None
        try:
            return decrypt_coords(str(self.enc_coords[row_idx]), self.coord_secret)
        except Exception:
            return None, None

    def setup_ui(self):
        self.fig = plt.figure(figsize=(15, 7.6), facecolor="#111318")
        self.fig.canvas.manager.set_window_title(
            f"Subsurface Ghost Triage - {os.path.basename(self.npz_path)}"
        )

        self.ax_rgb = self.fig.add_axes([0.03, 0.30, 0.22, 0.54], facecolor="#1a1d24")
        self.ax_crop = self.fig.add_axes([0.27, 0.30, 0.22, 0.54], facecolor="#1a1d24")
        self.ax_ndmi = self.fig.add_axes([0.51, 0.30, 0.22, 0.54], facecolor="#1a1d24")
        self.ax_ghost = self.fig.add_axes([0.75, 0.30, 0.22, 0.54], facecolor="#1a1d24")
        # Bottom strip, top to bottom: year bars, shortcut line, buttons; none of them overlap.
        self.ax_years = self.fig.add_axes([0.08, 0.135, 0.84, 0.12], facecolor="#171a21")

        self.hud = self.fig.text(
            0.03, 0.90, "", color="#00F0FF", fontsize=9.5, family="monospace"
        )
        self.fig.text(
            0.03,
            0.065,
            "[Right] Verify | [Down] Reject | [Up] Flag | [h] HD 2.5m | [g/m] Maps | [k] Kultur Env. | [c] CORONA | [Left] Undo | [q] Quit",
            color="#9aa4b2",
            fontsize=8.8,
            family="monospace",
        )

        self.buttons = []
        for x, label, action in (
            (0.525, "HD 2.5m", self.toggle_hd),
            (0.64, "Google Maps", self.open_google_maps),
            (0.755, "Kultur Envanteri", self.open_kulturenvanteri),
            (0.87, "CORONA 1968", self.open_corona),
        ):
            btn = Button(self.fig.add_axes([x, 0.012, 0.105, 0.042]), label, color="#1e293b", hovercolor="#0ea5e9")
            btn.label.set_color("#e6edf5")
            btn.label.set_fontsize(9)
            btn.on_clicked(lambda _ev, act=action: act())
            self.buttons.append(btn)

        self.fig.canvas.mpl_connect("key_press_event", self.on_key)
        self.fig.canvas.mpl_connect("close_event", self.on_close)

    def _draw_crosshair(self, ax, shape, color="#ff7b72"):
        h, w = shape[:2]
        ax.plot(w / 2.0, h / 2.0, "+", color=color, ms=10, mew=1.4)

    def _draw_empty(self, ax, title: str, msg: str):
        ax.clear()
        ax.set_facecolor("#161b22")
        ax.text(0.5, 0.5, msg, color="#8b949e", ha="center", va="center", fontsize=9, transform=ax.transAxes)
        ax.set_title(title, color="#d6dde8", fontsize=9.5)
        ax.set_xticks([])
        ax.set_yticks([])

    def update_plot(self):
        if self.idx >= self.total:
            self.hud.set_text(
                "ALL CANDIDATES REVIEWED. Decisions saved — press [q] to close."
            )
            self.fig.canvas.draw_idle()
            return

        r = int(self.order[self.idx])
        hid = str(self.hash_ids[r])
        lat, lon = self._decrypt_current(r)
        coord_str = (
            f"{lat:.5f}, {lon:.5f}"
            if lat is not None
            else "ENCRYPTED (add COORD_SECRET to .env)"
        )
        road_sfx = self._road_hud_suffix(lat, lon)
        hd_tag = " [HD 2.5m]" if self.hd_mode else ""

        if self.mode == "local25":
            rec = self.local25_records[r]
            self.hud.set_text(
                f"LOCAL 2.5m {self.idx + 1}/{self.total} | ID: {hid} | {rec.get('status', 'UNLISTED')} | "
                f"Score: {rec.get('priority_score', 0):.2f} | Diam: {rec.get('diam_m', 0):.0f} m | "
                f"Circ: {rec.get('circularity', 0):.2f} | Ep: {rec.get('persist_dates', 0)}\n"
                f"Chan: {rec.get('channel', '')} ({rec.get('sign', 0):+d}) | CORONA z: {rec.get('corona_abs_z')} | "
                f"{coord_str}{road_sfx}"
            )
        elif self.mound_scalars is not None:
            ghost_idx, pers, rgb_vis, ndbi, n_lines, n_ortho, n_par, tile_i = self.scalars[r]
            h_m, sd_m, prom, slope, ndmi_z, bsi_z, m_pers, vis_z = self.mound_scalars[r]
            self.hud.set_text(
                f"MOUND{hd_tag} {self.idx + 1}/{self.total} | ID: {hid} | DEM height: {h_m:.1f} m | Plain SD: {sd_m:.2f} m | "
                f"Prom z: {prom:.1f} | Slope: {slope:.1f} deg{road_sfx}\n"
                f"NDMI z: {ndmi_z:+.2f} | BSI z: {bsi_z:+.2f} | Persist: {m_pers * 100:.0f}% | RGB z: {vis_z:+.2f} | "
                f"NDBI: {ndbi:.2f} | {coord_str}"
            )
        else:
            ghost_idx, pers, rgb_vis, ndbi, n_lines, n_ortho, n_par, tile_i = self.scalars[r]
            self.hud.set_text(
                f"CANDIDATE{hd_tag} {self.idx + 1}/{self.total} | ID: {hid} | Tile #{int(tile_i)} | "
                f"GHOST INDEX: {ghost_idx:.2f} | Persistence: {pers * 100:.0f}% | RGB Vis: {rgb_vis * 100:.0f}%{road_sfx}\n"
                f"Geometry: {int(n_lines)} lines ({int(n_ortho)} right-angles, {int(n_par)} parallel) | "
                f"NDBI: {ndbi:.2f} | Coords: {coord_str}"
            )

        if self.hd_mode:
            hd = self._get_hd_chips(lat, lon)
            # Panel 1: GÖKTÜRK-2 2.5 m True RGB
            if hd["rgb"] is not None:
                self.ax_rgb.clear()
                self.ax_rgb.imshow(hd["rgb"])
                self._draw_crosshair(self.ax_rgb, hd["rgb"].shape)
                self.ax_rgb.set_title(f"1. GÖKTÜRK-2 2.5m RGB ({hd['gk2_date']})", color="#d6dde8", fontsize=9.5)
                self.ax_rgb.set_xticks([])
                self.ax_rgb.set_yticks([])
            elif self.rgb_patches is not None:
                self.ax_rgb.clear()
                self.ax_rgb.imshow(self.rgb_patches[r])
                self.ax_rgb.set_title("1. Sentinel-2 RGB (No GK2)", color="#d6dde8", fontsize=9.5)
                self.ax_rgb.set_xticks([])
                self.ax_rgb.set_yticks([])
            else:
                msg = "Outside GK2 swath\n(press [g] Maps)" if self.bundle_dir else "No local GK2 scene\n(pass --bundle)"
                self._draw_empty(self.ax_rgb, "1. GÖKTÜRK-2 2.5m RGB", msg)

            # Panel 2: 1968 CORONA (~2.2 m)
            if hd["corona"] is not None:
                self.ax_crop.clear()
                self.ax_crop.imshow(hd["corona"], cmap="gray", vmin=0.0, vmax=1.0)
                self._draw_crosshair(self.ax_crop, hd["corona"].shape)
                self.ax_crop.set_title("2. 1968 CORONA (~2.2m)", color="#d6dde8", fontsize=9.5)
                self.ax_crop.set_xticks([])
                self.ax_crop.set_yticks([])
            else:
                self._draw_empty(self.ax_crop, "2. 1968 CORONA (~2.2m)", "Outside local CORONA\n(press [c] for Atlas)")

            # Panel 3: NDMI (V6/V8) or GÖKTÜRK-2 NDVI (local25)
            if self.mode == "local25":
                if hd["ndvi"] is not None:
                    nv = hd["ndvi"][np.isfinite(hd["ndvi"])]
                    nlo, nhi = np.percentile(nv, [2, 98]) if nv.size else (-0.2, 0.5)
                    self.ax_ndmi.clear()
                    self.ax_ndmi.imshow(hd["ndvi"], cmap="RdYlGn", vmin=nlo, vmax=nhi)
                    self._draw_crosshair(self.ax_ndmi, hd["ndvi"].shape, color="#0d1117")
                    self.ax_ndmi.set_title("3. GÖKTÜRK-2 2.5m NDVI", color="#d6dde8", fontsize=9.5)
                    self.ax_ndmi.set_xticks([])
                    self.ax_ndmi.set_yticks([])
                else:
                    self._draw_empty(self.ax_ndmi, "3. GÖKTÜRK-2 2.5m NDVI", "No GK2 NDVI")
            else:
                self.ax_ndmi.clear()
                self.ax_ndmi.imshow(self.ndmi_patches[r], cmap="BrBG", vmin=-2.5, vmax=2.5)
                self.ax_ndmi.set_title("3. 5-Year NDMI Ring-z" if self.mode == "mound" else "3. 5-Year SWIR Moisture (NDMI)",
                                       color="#d6dde8", fontsize=9.5)
                self.ax_ndmi.set_xticks([])
                self.ax_ndmi.set_yticks([])

            # Panel 4: DEM Local Relief (V8 or local DEM cache) or GÖKTÜRK-2 BRIGHT
            if self.dem_patches is not None:
                relief = self.dem_patches[r]
                top = float(np.nanmax(relief)) if np.any(np.isfinite(relief)) else 6.0
                self.ax_ghost.clear()
                self.ax_ghost.imshow(relief, cmap="terrain", vmin=-3.0, vmax=max(6.0, top))
                self.ax_ghost.set_title("4. 30m DEM Local Relief", color="#d6dde8", fontsize=9.5)
                self.ax_ghost.set_xticks([])
                self.ax_ghost.set_yticks([])
            elif hd["bright"] is not None:
                bv = hd["bright"][np.isfinite(hd["bright"])]
                blo, bhi = np.percentile(bv, [2, 98]) if bv.size else (0.0, 1.0)
                self.ax_ghost.clear()
                self.ax_ghost.imshow(hd["bright"], cmap="cividis", vmin=blo, vmax=bhi)
                self._draw_crosshair(self.ax_ghost, hd["bright"].shape)
                self.ax_ghost.set_title("4. GÖKTÜRK-2 2.5m BRIGHT", color="#d6dde8", fontsize=9.5)
                self.ax_ghost.set_xticks([])
                self.ax_ghost.set_yticks([])
            elif hd.get("dem") is not None:
                relief = hd["dem"]
                top = float(np.nanmax(relief)) if np.any(np.isfinite(relief)) else 6.0
                self.ax_ghost.clear()
                self.ax_ghost.imshow(relief, cmap="terrain", vmin=-3.0, vmax=max(6.0, top))
                self._draw_crosshair(self.ax_ghost, relief.shape)
                self.ax_ghost.set_title("4. 30m DEM Local Relief", color="#d6dde8", fontsize=9.5)
                self.ax_ghost.set_xticks([])
                self.ax_ghost.set_yticks([])
            else:
                self._draw_empty(self.ax_ghost, "4. GÖKTÜRK-2 2.5m BRIGHT", "No GK2 / DEM")
        else:
            mound = self.mode == "mound"
            self.ax_rgb.clear()
            self.ax_rgb.imshow(self.rgb_patches[r])
            self.ax_rgb.set_title("1. True Color RGB (Sentinel-2)", color="#d6dde8", fontsize=9.5)
            self.ax_rgb.set_xticks([])
            self.ax_rgb.set_yticks([])

            self.ax_crop.clear()
            self.ax_crop.imshow(self.cropmark_patches[r], cmap="RdYlGn", vmin=-2.5, vmax=2.5)
            self.ax_crop.set_title("2. 5-Year BSI Ring-z" if mound else "2. 5-Year Crop-Mark (NDVI+RedEdge)",
                                   color="#d6dde8", fontsize=9.5)
            self.ax_crop.set_xticks([])
            self.ax_crop.set_yticks([])

            self.ax_ndmi.clear()
            self.ax_ndmi.imshow(self.ndmi_patches[r], cmap="BrBG", vmin=-2.5, vmax=2.5)
            self.ax_ndmi.set_title("3. 5-Year NDMI Ring-z" if mound else "3. 5-Year SWIR Moisture (NDMI)",
                                   color="#d6dde8", fontsize=9.5)
            self.ax_ndmi.set_xticks([])
            self.ax_ndmi.set_yticks([])

            self.ax_ghost.clear()
            if self.dem_patches is not None:
                relief = self.dem_patches[r]
                top = float(np.nanmax(relief)) if np.any(np.isfinite(relief)) else 6.0
                self.ax_ghost.imshow(relief, cmap="terrain", vmin=-3.0, vmax=max(6.0, top))
                self.ax_ghost.set_title("4. 30m DEM Local Relief", color="#d6dde8", fontsize=9.5)
            else:
                self.ax_ghost.imshow(self.persistence_patches[r], cmap="inferno", vmin=0.0, vmax=1.0)
                overlay = self.edge_overlays[r]
                ys, xs = np.where(overlay > 0)
                if len(xs) > 0:
                    self.ax_ghost.scatter(xs, ys, s=2.2, c="#00F0FF", alpha=0.85, linewidths=0)
                self.ax_ghost.set_title("4. Persistence + Detected Geometry", color="#d6dde8", fontsize=9.5)
            self.ax_ghost.set_xticks([])
            self.ax_ghost.set_yticks([])

        self.ax_years.clear()
        if self.years is not None and self.yearly_profiles is not None:
            yr_vals = self.years[r]
            prof = self.yearly_profiles[r]
            valid_yr = (yr_vals > 0) & np.isfinite(prof)
            if np.any(valid_yr):
                xs_y = [str(int(y)) for y in yr_vals[valid_yr]]
                ys_y = prof[valid_yr]
                colors = ["#39FF14" if v >= 1.05 else "#556070" for v in ys_y]
                self.ax_years.bar(xs_y, ys_y, color=colors, width=0.45)
                self.ax_years.axhline(1.05, color="#FF9F1C", linestyle="--", lw=1.0)
                self.ax_years.set_ylim(0, max(2.5, float(np.max(ys_y)) * 1.25))
            self.ax_years.set_ylabel("|Z| Strength", color="#9aa4b2", fontsize=8.5)
            self.ax_years.set_title(
                "Year-by-Year Subsurface Anomaly Persistence (Above orange line = persistent signal)",
                color="#b8c2d1",
                fontsize=9,
                pad=4,
            )
        elif self.mode == "local25":
            rec = self.local25_records[r]
            bars = ["Med |Z|", "Peak |Z|", "CORONA |Z|", "Score / 2"]
            vals = [
                float(rec.get("med_abs_z") or 0.0),
                float(rec.get("peak_abs_z") or 0.0),
                float(rec.get("corona_abs_z") or 0.0),
                float(rec.get("priority_score") or 0.0) / 2.0,
            ]
            self.ax_years.bar(bars, vals, color=["#39FF14", "#00F0FF", "#FF9F1C", "#A78BFA"], width=0.45)
            self.ax_years.set_ylim(0, max(4.0, max(vals) * 1.25))
            self.ax_years.set_ylabel("Metric", color="#9aa4b2", fontsize=8.5)
            self.ax_years.set_title(
                "Local 2.5 m Multi-Epoch Metrics (GÖKTÜRK-2 + 1968 CORONA + Itiner-e 2025)",
                color="#b8c2d1",
                fontsize=9,
                pad=4,
            )
        self.ax_years.tick_params(colors="#9aa4b2", labelsize=8.5)
        self.ax_years.grid(True, axis="y", color="#2a2f3a", linestyle="--", alpha=0.6)

        self.fig.canvas.draw_idle()

    def _current_coords(self):
        if self.idx >= self.total:
            return None, None
        lat, lon = self._decrypt_current(int(self.order[self.idx]))
        if lat is None:
            print("Could not decrypt coordinates: add COORD_SECRET to your local .env file.")
        return lat, lon

    def _open_url_async(self, url: str) -> None:
        # Never block TkAgg's GUI thread on Windows ShellExecute / browser IPC.
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()

    def open_kulturenvanteri(self):
        lat, lon = self._current_coords()
        if lat is None:
            return
        self._open_url_async(KULTURENVANTERI_URL.format(lat=lat, lon=lon))
        print(f"Opened Kultur Envanteri -> {lat:.5f}, {lon:.5f}")

    def open_corona(self):
        lat, lon = self._current_coords()
        if lat is None:
            return
        self._open_url_async(corona_url(lat, lon))
        print(f"Opened CORONA Atlas at {lat:.5f}, {lon:.5f}")

    def open_google_maps(self):
        lat, lon = self._current_coords()
        if lat is None:
            return
        url = f"https://www.google.com/maps?q={lat:.5f},{lon:.5f}&t=k"
        self._open_url_async(url)
        print(f"Opened Google Maps -> {url}")

    def record_decision(self, label: str):
        if self.idx >= self.total:
            return
        r = int(self.order[self.idx])
        ghost_idx, pers, rgb_vis, ndbi, n_lines, n_ortho, n_par, tile_i = self.scalars[r]
        lat, lon = self._decrypt_current(r)
        maps_url = f"https://www.google.com/maps?q={lat:.5f},{lon:.5f}&t=k" if lat is not None else ""

        self.decisions[self.idx] = {
            "hash_id": str(self.hash_ids[r]),
            "decision": label,
            "ghost_index": round(float(ghost_idx), 3),
            "persistence": round(float(pers), 3),
            "rgb_visibility": round(float(rgb_vis), 3),
            "ortho_pairs": int(n_ortho),
            "parallel_pairs": int(n_par),
            "tile_index": int(tile_i),
            "lat": round(lat, 5) if lat is not None else "",
            "lon": round(lon, 5) if lon is not None else "",
            "google_maps": maps_url,
            "source_batch": os.path.basename(self.npz_path),
        }
        self.save_decisions()
        self.idx += 1
        self.update_plot()

    def undo(self):
        if self.idx <= 0:
            return
        self.idx -= 1
        self.decisions.pop(self.idx, None)
        self.update_plot()

    def save_decisions(self):
        if not self.decisions:
            return
        batch_name = os.path.basename(self.npz_path)
        suffix = {"mound": "mounds", "local25": "local25"}.get(self.mode, "ghosts")
        for label in ("verified", "rejected", "flagged", "known_positive_control"):
            rows = [rec for rec in self.decisions.values() if rec["decision"] == label]
            if not rows:
                continue
            csv_path = os.path.join(self.log_dir, f"{label}_{suffix}.csv")
            new_df = pd.DataFrame(rows)
            if os.path.exists(csv_path) and os.path.getsize(csv_path) > 0:
                old_df = pd.read_csv(csv_path, dtype={"hash_id": str})
                if "source_batch" in old_df.columns:
                    keep = ~(
                        (old_df["source_batch"] == batch_name)
                        & (old_df["hash_id"].isin(new_df["hash_id"]))
                    )
                    old_df = old_df[keep]
                out_df = pd.concat([old_df, new_df], ignore_index=True)
            else:
                out_df = new_df
            out_df.to_csv(csv_path, index=False)
        print(f"Saved {len(self.decisions)} triage decisions -> {self.log_dir}/")

    def on_close(self, _event):
        self.save_decisions()

    def on_key(self, event):
        key = (event.key or "").lower()
        if key == "right":
            self.record_decision("verified")
        elif key == "down":
            self.record_decision("rejected")
        elif key == "up":
            self.record_decision("flagged")
        elif key == "left":
            self.undo()
        elif key == "h":
            self.toggle_hd()
        elif key in ("g", "m"):
            self.open_google_maps()
        elif key == "k":
            self.open_kulturenvanteri()
        elif key == "c":
            self.open_corona()
        elif key in ("q", "escape"):
            self.save_decisions()
            plt.close(self.fig)
            sys.exit(0)


def find_latest_npz():
    files = sorted(glob.glob("pending_candidates/ghost_batch_*.npz"))
    return files[-1] if files else None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Subsurface Ghost Hunter — Sunday Keyboard Triage")
    ap.add_argument("batch", nargs="?", default=None, help="Path to .npz (V6/V8) or .json (local25) batch")
    ap.add_argument("--bundle", default=None, help="Directory of local 2.5 m GÖKTÜRK-2 + 1968 CORONA scenes")
    ap.add_argument("--corona-dir", default=None, help="Optional separate directory of 1968 CORONA GeoTIFFs")
    args = ap.parse_args(argv)

    target = args.batch or find_latest_npz()
    if not target or not os.path.exists(target):
        print("Usage: python triage.py <batch.npz|local25.json> [--bundle <dir>]")
        print("No batch files found in pending_candidates/ yet.")
        sys.exit(1)
    GhostTriageUI(target, bundle_dir=args.bundle, corona_dir=args.corona_dir)
    plt.show()


if __name__ == "__main__":
    main()
