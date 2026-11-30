import glob
import math
import os
import sys
import webbrowser
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.widgets import Button
import numpy as np
import pandas as pd

from core.crypto import decrypt_coords

plt.rcParams["toolbar"] = "None"
# Prevent Matplotlib built-in shortcuts from stealing 'g' (grid) or 'q' (quit)
plt.rcParams["keymap.grid"] = []
plt.rcParams["keymap.grid_minor"] = []
plt.rcParams["keymap.quit"] = []
plt.rcParams["keymap.xscale"] = []  # 'k'
plt.rcParams["keymap.back"] = []  # 'c' (and 'left', which is Undo here)

KULTURENVANTERI_URL = "https://kulturenvanteri.com/harita/#15/{lat:.5f}/{lon:.5f}"
CORONA_URL = "https://corona.cast.uark.edu/atlas"


def corona_url(lat: float, lon: float, zoom: int = 15) -> str:
    """The atlas map reads #center=x,y&zoom=z in Web Mercator metres (EPSG:900913)."""
    r = 6378137.0
    x = r * math.radians(lon)
    y = r * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    return f"{CORONA_URL}#center={round(x)},{round(y)}&zoom={zoom}"


def _load_local_env(env_path: str = ".env") -> None:
    """Tiny zero-dependency .env loader for local COORD_SECRET."""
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


class GhostTriageUI:
    def __init__(self, npz_path: str, log_dir: str = "triage_logs"):
        _load_local_env()
        self.npz_path = npz_path
        self.log_dir = log_dir
        os.makedirs(self.log_dir, exist_ok=True)
        self.coord_secret = os.environ.get("COORD_SECRET", "").strip()

        data = np.load(npz_path, allow_pickle=True)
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
        # Optional V8 mound fields; V6 ghost batches have none of them.
        self.dem_patches = data["dem_patches"] if "dem_patches" in data.files else None
        self.mound_scalars = data["mound_scalars"] if "mound_scalars" in data.files else None
        self.mode = str(data["candidate_mode"]) if "candidate_mode" in data.files else "ghost"

        # Review highest Ghost Index first
        self.order = np.argsort(-self.scalars[:, 0])
        self.total = len(self.order)
        self.idx = 0
        self.decisions = {}

        self.setup_ui()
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
            "[Right] Verify | [Down] Reject | [Up] Flag | [g/m] Maps | [k] Kultur Env. | [c] CORONA | [Left] Undo | [q] Quit",
            color="#9aa4b2",
            fontsize=9,
            family="monospace",
        )

        self.buttons = []
        for x, label, action in (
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

    def update_plot(self):
        if self.idx >= self.total:
            self.hud.set_text(
                "ALL CANDIDATES REVIEWED. Decisions saved — press [q] to close."
            )
            self.fig.canvas.draw_idle()
            return

        r = int(self.order[self.idx])
        hid = str(self.hash_ids[r])
        ghost_idx, pers, rgb_vis, ndbi, n_lines, n_ortho, n_par, tile_i = self.scalars[r]
        lat, lon = self._decrypt_current(r)
        coord_str = (
            f"{lat:.5f}, {lon:.5f}"
            if lat is not None
            else "ENCRYPTED (add COORD_SECRET to .env)"
        )

        if self.mound_scalars is not None:
            h_m, sd_m, prom, slope, ndmi_z, bsi_z, m_pers, vis_z = self.mound_scalars[r]
            self.hud.set_text(
                f"MOUND {self.idx + 1}/{self.total} | ID: {hid} | DEM height: {h_m:.1f} m | Plain SD: {sd_m:.2f} m | "
                f"Prom z: {prom:.1f} | Slope: {slope:.1f} deg\n"
                f"NDMI z: {ndmi_z:+.2f} | BSI z: {bsi_z:+.2f} | Persist: {m_pers * 100:.0f}% | RGB z: {vis_z:+.2f} | "
                f"NDBI: {ndbi:.2f} | {coord_str}"
            )
        else:
            self.hud.set_text(
                f"CANDIDATE {self.idx + 1}/{self.total} | ID: {hid} | Tile #{int(tile_i)} | "
                f"GHOST INDEX: {ghost_idx:.2f} | Persistence: {pers * 100:.0f}% | RGB Visibility: {rgb_vis * 100:.0f}%\n"
                f"Geometry: {int(n_lines)} lines ({int(n_ortho)} right-angles, {int(n_par)} parallel) | "
                f"NDBI: {ndbi:.2f} | Coords: {coord_str}"
            )
        mound = self.mode == "mound"

        self.ax_rgb.clear()
        self.ax_rgb.imshow(self.rgb_patches[r])
        self.ax_rgb.set_title("1. True Color RGB (Google Earth)", color="#d6dde8", fontsize=9.5)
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

    def open_kulturenvanteri(self):
        lat, lon = self._current_coords()
        if lat is None:
            return
        webbrowser.open(KULTURENVANTERI_URL.format(lat=lat, lon=lon))
        print(f"Opened Kultur Envanteri -> {lat:.5f}, {lon:.5f}")

    def open_corona(self):
        lat, lon = self._current_coords()
        if lat is None:
            return
        webbrowser.open(corona_url(lat, lon))
        print(f"Opened CORONA Atlas at {lat:.5f}, {lon:.5f}")

    def open_google_maps(self):
        lat, lon = self._current_coords()
        if lat is None:
            return
        url = f"https://www.google.com/maps?q={lat:.5f},{lon:.5f}&t=k"
        webbrowser.open(url)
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
        for label in ("verified", "rejected", "flagged"):
            rows = [rec for rec in self.decisions.values() if rec["decision"] == label]
            if not rows:
                continue
            csv_path = os.path.join(self.log_dir, f"{label}_{'mounds' if self.mode == 'mound' else 'ghosts'}.csv")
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


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) >= 2 else find_latest_npz()
    if not target or not os.path.exists(target):
        print("Usage: python triage.py [pending_candidates/ghost_batch_xxx.npz]")
        print("No batch files found in pending_candidates/ yet.")
        sys.exit(1)
    GhostTriageUI(target)
    plt.show()
