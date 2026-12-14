"""
Private data-repo state & candidate store for Subsurface Ghost Hunter.

Stores lightweight JSON state, candidate metadata (with coordinates kept strictly inside the
private data repository), and compact multi-panel PNG cutouts. Never logs coordinates.
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import cv2
import numpy as np

FIELD_PACK_TARGET = 10
MAX_RECENT_RUNS = 90


def utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_state() -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "updated_at": utc_now_iso(),
        "cursors": {},
        "processed_scenes": {},
        "recent_runs": [],
    }


def default_candidates_payload() -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "updated_at": utc_now_iso(),
        "candidates": [],
    }


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


class PrivateDataStore:
    """
    Manages the lightweight JSON state and candidate archive inside the private data repo
    (e.g. `data_repo/` checked out from `CemreMetin/subsurface-ghost-hunter-data`).
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.state_path = self.root / "state.json"
        self.candidates_path = self.root / "candidates.json"
        self.download_queue_path = self.root / "download_queue.json"
        self.png_dir = self.root / "candidates" / "png"
        self.pending_dir = self.root / "pending_candidates"

    def load_state(self) -> Dict[str, Any]:
        if not self.state_path.exists():
            return default_state()
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default_state()
        base = default_state()
        base.update(data)
        base.setdefault("cursors", {})
        base.setdefault("processed_scenes", {})
        base.setdefault("recent_runs", [])
        return base

    def save_state(self, state: Dict[str, Any]) -> None:
        state["updated_at"] = utc_now_iso()
        if len(state.get("recent_runs", [])) > MAX_RECENT_RUNS:
            state["recent_runs"] = state["recent_runs"][-MAX_RECENT_RUNS:]
        _atomic_write_json(self.state_path, state)

    def load_candidates(self) -> List[Dict[str, Any]]:
        if not self.candidates_path.exists():
            return []
        try:
            data = json.loads(self.candidates_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return list(data.get("candidates", []))

    def save_candidates(self, candidates: Sequence[Dict[str, Any]]) -> None:
        payload = default_candidates_payload()
        payload["candidates"] = list(candidates)
        _atomic_write_json(self.candidates_path, payload)

    def get_cursor(self, key: str, fingerprint: str = "") -> int:
        state = self.load_state()
        entry = state.get("cursors", {}).get(key)
        if not isinstance(entry, dict):
            return 0
        if fingerprint and entry.get("fingerprint") != fingerprint:
            return 0
        return int(entry.get("index", 0))

    def set_cursor(self, state: Dict[str, Any], key: str, index: int, fingerprint: str = "") -> None:
        state.setdefault("cursors", {})[key] = {
            "index": int(index),
            "fingerprint": fingerprint,
            "updated_at": utc_now_iso(),
        }

    def is_scene_processed(self, state: Dict[str, Any], scene_key: str) -> bool:
        entry = state.get("processed_scenes", {}).get(scene_key)
        return isinstance(entry, dict) and entry.get("status") == "ok"

    def mark_scene_processed(
        self,
        state: Dict[str, Any],
        scene_key: str,
        *,
        sensing_date: str = "",
        tile_index: Optional[int] = None,
        candidates_found: int = 0,
        cloud_cover: Optional[float] = None,
    ) -> None:
        """
        Mark a scene/pass key as successfully processed.
        NEVER call this for tiles or scenes that failed due to API/network errors so they
        are automatically retried on the next scheduled run.
        """
        entry: Dict[str, Any] = {
            "status": "ok",
            "processed_at": utc_now_iso(),
            "candidates_found": int(candidates_found),
        }
        if sensing_date:
            entry["sensing_date"] = sensing_date
        if tile_index is not None:
            entry["tile_index"] = int(tile_index)
        if cloud_cover is not None:
            entry["cloud_cover"] = round(float(cloud_cover), 2)
        state.setdefault("processed_scenes", {})[scene_key] = entry

    def record_run(
        self,
        state: Dict[str, Any],
        *,
        clear_passes: int,
        tiles_scanned: int,
        candidates_found: int,
        status: str = "ok",
    ) -> None:
        state.setdefault("recent_runs", []).append(
            {
                "run_at": utc_now_iso(),
                "clear_passes": int(clear_passes),
                "tiles_scanned": int(tiles_scanned),
                "candidates_found": int(candidates_found),
                "status": status,
            }
        )

    def append_candidates(self, new_records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Append unseen candidates (deduplicated by `id`) and return the newly added records."""
        existing = self.load_candidates()
        seen_ids = {str(item.get("id", "")) for item in existing}
        added: List[Dict[str, Any]] = []
        for rec in new_records:
            cid = str(rec.get("id", ""))
            if cid and cid not in seen_ids:
                existing.append(dict(rec))
                seen_ids.add(cid)
                added.append(dict(rec))
        if added:
            self.save_candidates(existing)
        return added

    def pending_count(self) -> int:
        return sum(1 for item in self.load_candidates() if item.get("status", "pending") == "pending")

    def append_download_queue(self, entries: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Append unseen GÖKTÜRK-2 / CORONA download requests to `download_queue.json`."""
        existing: List[Dict[str, Any]] = []
        if self.download_queue_path.exists():
            try:
                existing = list(json.loads(self.download_queue_path.read_text(encoding="utf-8")).get("items", []))
            except (OSError, json.JSONDecodeError):
                existing = []
        seen = {str(item.get("id", "")) for item in existing}
        added: List[Dict[str, Any]] = []
        for entry in entries:
            eid = str(entry.get("id", ""))
            if eid and eid not in seen:
                existing.append(dict(entry))
                seen.add(eid)
                added.append(dict(entry))
        if added:
            _atomic_write_json(
                self.download_queue_path,
                {"schema_version": 1, "updated_at": utc_now_iso(), "items": existing},
            )
        return added


def _normalize_to_colormap(arr: np.ndarray, vmin: float, vmax: float, colormap: int) -> np.ndarray:
    clipped = np.clip((np.nan_to_num(arr, nan=0.0) - vmin) / max(vmax - vmin, 1e-6), 0.0, 1.0)
    u8 = (clipped * 255.0).astype(np.uint8)
    return cv2.applyColorMap(u8, colormap)


def render_candidate_png(
    crop_rgb: np.ndarray,
    crop_cropmark: np.ndarray,
    crop_ndmi: np.ndarray,
    crop_persistence: np.ndarray,
    crop_edges: Optional[np.ndarray] = None,
    *,
    out_path: Optional[str | Path] = None,
    panel_size: int = 192,
) -> bytes:
    """
    Render a compact 2x2 diagnostic PNG cutout (RGB, Crop-mark Z, SWIR NDMI Z, Persistence+Edges)
    using OpenCV only. Contains zero coordinates or identifying text.
    """
    rgb = np.asarray(crop_rgb, dtype=np.uint8)
    if rgb.ndim == 2:
        rgb = cv2.cvtColor(rgb, cv2.COLOR_GRAY2BGR)
    else:
        rgb = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    p_rgb = cv2.resize(rgb, (panel_size, panel_size), interpolation=cv2.INTER_NEAREST)
    p_crop = cv2.resize(
        _normalize_to_colormap(np.asarray(crop_cropmark, dtype=np.float32), -3.0, 3.0, cv2.COLORMAP_TURBO),
        (panel_size, panel_size),
        interpolation=cv2.INTER_NEAREST,
    )
    p_ndmi = cv2.resize(
        _normalize_to_colormap(np.asarray(crop_ndmi, dtype=np.float32), -3.0, 3.0, cv2.COLORMAP_VIRIDIS),
        (panel_size, panel_size),
        interpolation=cv2.INTER_NEAREST,
    )
    p_pers = cv2.resize(
        _normalize_to_colormap(np.asarray(crop_persistence, dtype=np.float32), 0.0, 1.0, cv2.COLORMAP_INFERNO),
        (panel_size, panel_size),
        interpolation=cv2.INTER_NEAREST,
    )
    if crop_edges is not None:
        edges_resized = cv2.resize(
            np.asarray(crop_edges, dtype=np.uint8),
            (panel_size, panel_size),
            interpolation=cv2.INTER_NEAREST,
        )
        p_pers[edges_resized > 0] = (255, 255, 255)

    labels = [
        (p_rgb, "RGB"),
        (p_crop, "EKIN IZI (NDVI/NDRE)"),
        (p_ndmi, "NEM (SWIR NDMI)"),
        (p_pers, "COKLU GECIS"),
    ]
    for panel, label in labels:
        cv2.rectangle(panel, (0, 0), (panel_size, 22), (16, 18, 22), -1)
        cv2.putText(
            panel,
            label,
            (6, 15),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.40,
            (235, 238, 242),
            1,
            cv2.LINE_AA,
        )

    gap = 4
    bg = np.full((panel_size * 2 + gap * 3, panel_size * 2 + gap * 3, 3), (18, 20, 24), dtype=np.uint8)
    bg[gap : gap + panel_size, gap : gap + panel_size] = p_rgb
    bg[gap : gap + panel_size, gap * 2 + panel_size : gap * 2 + panel_size * 2] = p_crop
    bg[gap * 2 + panel_size : gap * 2 + panel_size * 2, gap : gap + panel_size] = p_ndmi
    bg[gap * 2 + panel_size : gap * 2 + panel_size * 2, gap * 2 + panel_size : gap * 2 + panel_size * 2] = p_pers

    ok, buf = cv2.imencode(".png", bg, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    if not ok:
        raise RuntimeError("Failed to encode candidate PNG cutout.")
    png_bytes = buf.tobytes()

    if out_path is not None:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(png_bytes)

    return png_bytes


def render_mound_png(
    rgb_u8: np.ndarray,
    bsi_map: np.ndarray,
    ndmi_map: np.ndarray,
    dem_map: np.ndarray,
    *,
    out_path: Optional[str | Path] = None,
    panel_size: int = 192,
) -> bytes:
    """
    Render a compact 2x2 diagnostic PNG cutout for a 0-PU V8.1 mound candidate
    (5-yr RGB, BSI bare-soil, NDMI moisture, GLO-30 DEM relief) with center crosshair.
    Contains zero coordinates or identifying text.
    """
    rgb = np.asarray(rgb_u8, dtype=np.uint8)
    if rgb.ndim == 2:
        rgb = cv2.cvtColor(rgb, cv2.COLOR_GRAY2BGR)
    else:
        rgb = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    dem_arr = np.asarray(dem_map, dtype=np.float32)
    finite_dem = dem_arr[np.isfinite(dem_arr)]
    dem_lo = float(np.percentile(finite_dem, 5)) if finite_dem.size else 0.0
    dem_hi = float(np.percentile(finite_dem, 95)) if finite_dem.size else 1.0
    if dem_hi <= dem_lo:
        dem_hi = dem_lo + 1.0

    p_rgb = cv2.resize(rgb, (panel_size, panel_size), interpolation=cv2.INTER_LINEAR)
    p_bsi = cv2.resize(
        _normalize_to_colormap(np.asarray(bsi_map, dtype=np.float32), -0.35, 0.35, cv2.COLORMAP_TURBO),
        (panel_size, panel_size),
        interpolation=cv2.INTER_NEAREST,
    )
    p_ndmi = cv2.resize(
        _normalize_to_colormap(np.asarray(ndmi_map, dtype=np.float32), -0.35, 0.35, cv2.COLORMAP_VIRIDIS),
        (panel_size, panel_size),
        interpolation=cv2.INTER_NEAREST,
    )
    p_dem = cv2.resize(
        _normalize_to_colormap(dem_arr, dem_lo, dem_hi, cv2.COLORMAP_INFERNO),
        (panel_size, panel_size),
        interpolation=cv2.INTER_LINEAR,
    )

    center = (panel_size // 2, panel_size // 2)
    core_r = max(10, int(round(panel_size * (100.0 / 1200.0))))
    labels = [
        (p_rgb, "SENTINEL-2 RGB (5 YIL)"),
        (p_bsi, "KURU TOPRAK (BSI)"),
        (p_ndmi, "NEM (SWIR NDMI)"),
        (p_dem, "GLO-30 DEM KABARTMA"),
    ]
    for panel, label in labels:
        cv2.circle(panel, center, core_r, (255, 255, 255), 1, cv2.LINE_AA)
        cv2.rectangle(panel, (0, 0), (panel_size, 22), (16, 18, 22), -1)
        cv2.putText(
            panel,
            label,
            (6, 15),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.38,
            (235, 238, 242),
            1,
            cv2.LINE_AA,
        )

    gap = 4
    bg = np.full((panel_size * 2 + gap * 3, panel_size * 2 + gap * 3, 3), (18, 20, 24), dtype=np.uint8)
    bg[gap : gap + panel_size, gap : gap + panel_size] = p_rgb
    bg[gap : gap + panel_size, gap * 2 + panel_size : gap * 2 + panel_size * 2] = p_bsi
    bg[gap * 2 + panel_size : gap * 2 + panel_size * 2, gap : gap + panel_size] = p_ndmi
    bg[gap * 2 + panel_size : gap * 2 + panel_size * 2, gap * 2 + panel_size : gap * 2 + panel_size * 2] = p_dem

    ok, buf = cv2.imencode(".png", bg, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    if not ok:
        raise RuntimeError("Failed to encode mound PNG cutout.")
    png_bytes = buf.tobytes()

    if out_path is not None:
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(png_bytes)

    return png_bytes


def render_change_png(
    prev_rgb: np.ndarray,
    cur_rgb: np.ndarray,
    delta_bsi: np.ndarray,
    delta_ndvi: np.ndarray,
    *,
    out_path: str | Path,
    panel_size: int = 192,
) -> None:
    """2x2 change cutout (prior-years RGB, current RGB, dBSI, dNDVI). No coordinates or names."""
    size = (panel_size, panel_size)
    panels = [
        (cv2.resize(cv2.cvtColor(np.asarray(prev_rgb, np.uint8), cv2.COLOR_RGB2BGR), size), "ONCEKI YILLAR RGB"),
        (cv2.resize(cv2.cvtColor(np.asarray(cur_rgb, np.uint8), cv2.COLOR_RGB2BGR), size), "GUNCEL YIL RGB"),
    ]
    for delta, label in ((delta_bsi, "DELTA BSI"), (delta_ndvi, "DELTA NDVI")):
        colored = _normalize_to_colormap(np.asarray(delta, np.float32), -0.3, 0.3, cv2.COLORMAP_TURBO)
        colored[~np.isfinite(delta)] = (64, 64, 64)
        panels.append((cv2.resize(colored, size, interpolation=cv2.INTER_NEAREST), label))
    for panel, label in panels:
        cv2.rectangle(panel, (0, 0), (panel_size, 22), (16, 18, 22), -1)
        cv2.putText(panel, label, (6, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (235, 238, 242), 1, cv2.LINE_AA)
    grid = np.vstack([np.hstack([panels[0][0], panels[1][0]]), np.hstack([panels[2][0], panels[3][0]])])
    ok, buf = cv2.imencode(".png", grid)
    if not ok:
        raise RuntimeError("Failed to encode change PNG cutout.")
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(buf.tobytes())
