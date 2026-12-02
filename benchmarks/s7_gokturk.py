"""
Experiment S7 (Pilot, pre-registered in journal/research/results_ledger.md):
Test 2.5 m GÖKTÜRK-2 L3B (R, G, B, NIR) NDVI & local high-pass texture separation on
known rural sites inside our Niğde bundle (n=8 total, n=4 unexcavated) vs matched
farmland background (3 per site, seed=2863), plus a dark-mode visual gallery.

Zero raw coordinates are printed or saved to public files.
"""
from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from benchmarks.a3_real_sites import ring_z
from benchmarks.s1_bare_soil import auc, dist_m, recall_at_fpr
from pipeline.gokturk import (
    BAND_B,
    BAND_G,
    BAND_R,
    GokturkScene,
    compute_gokturk_indices,
    ensure_extracted,
    index_bundle,
    read_corona_chip,
    read_gokturk_chip,
    scenes_covering,
)
from pipeline.worldcover import landcover_fractions

HALF_M = 600.0
PX_M = 2.5
CORE_M = 100.0
RING_M = (250.0, 600.0)
OUT_DIR = Path("data/benchmark_cache/s7_gokturk")
GALLERY_PATH = Path("journal/personal/s7_gokturk_pilot_gallery.png")

TARGET_UNEXCAVATED = ("Bekçitepe Höyük", "Kızıl Höyük", "Tepebağları Höyük", "Yazıhöyük")
TARGET_CONTROLS = ("Kınık Höyük", "Köşk Höyük", "Zeyve Höyük", "Faustinopolis")


def ring_masks(h: int, w: int, px_m: float = PX_M) -> Tuple[np.ndarray, np.ndarray]:
    yy, xx = np.mgrid[0:h, 0:w]
    r = np.hypot(xx - (w - 1) / 2.0, yy - (h - 1) / 2.0) * px_m
    return r <= CORE_M, (r >= RING_M[0]) & (r <= RING_M[1])


def score_chip(chip: np.ndarray) -> Dict[str, float]:
    idx = compute_gokturk_indices(chip)
    h, w = idx["NDVI"].shape
    core, ring = ring_masks(h, w)
    z_ndvi = ring_z(idx["NDVI"][core], idx["NDVI"][ring])
    z_tex = ring_z(idx["HP_TEX"][core], idx["HP_TEX"][ring])
    s7a = -z_ndvi if np.isfinite(z_ndvi) else float("nan")
    s7b = z_tex if np.isfinite(z_tex) else float("nan")
    s7c = 0.5 * (s7a + s7b) if (np.isfinite(s7a) and np.isfinite(s7b)) else float("nan")
    return {"s7a_ndvi": float(s7a), "s7b_tex": float(s7b), "s7c_comb": float(s7c)}


def load_known_sites() -> Tuple[List[Dict], List[Tuple[float, float]]]:
    inv = json.loads(Path("data/inventory_cache.json").read_text(encoding="utf-8"))
    all_inv: List[Dict] = []
    for v in inv.values():
        for lst in v.values():
            all_inv.extend(lst)
    all_coords = [(float(s["lat"]), float(s["lon"])) for s in all_inv]

    a3_path = Path("data/benchmark_cache/a3/sites.json")
    a3_list = json.loads(a3_path.read_text(encoding="utf-8")) if a3_path.exists() else []
    if isinstance(a3_list, dict):
        a3_list = a3_list.get("sites", [])
    a3_by_name = {s.get("id", s.get("name", "")).lower(): s for s in a3_list}

    selected: List[Dict] = []

    def find_site(name: str, unexcavated: bool) -> Optional[Dict]:
        low = name.lower()
        # Check A3 first for exact Faustinopolis / Zeyve / Kınık
        for k, s in a3_by_name.items():
            if low.split()[0] in k:
                return {"name": name, "lat": float(s["lat"]), "lon": float(s["lon"]), "unexcavated": unexcavated}
        for s in all_inv:
            if low in s["name"].strip().lower():
                return {"name": name, "lat": float(s["lat"]), "lon": float(s["lon"]), "unexcavated": unexcavated}
        return None

    for nm in TARGET_UNEXCAVATED:
        hit = find_site(nm, True)
        if hit:
            selected.append(hit)
    for nm in TARGET_CONTROLS:
        hit = find_site(nm, False)
        if hit:
            selected.append(hit)
    return selected, all_coords


def sample_backgrounds(
    positives: List[Dict],
    scenes: List[GokturkScene],
    all_inv_coords: List[Tuple[float, float]],
    per_pos: int = 3,
    seed: int = 2863,
) -> List[Dict]:
    rng = random.Random(seed)
    negs: List[Dict] = []
    for pos in positives:
        hits = scenes_covering(pos["lon"], pos["lat"], scenes)
        if not hits:
            continue
        target_scene = hits[0]
        found = 0
        for _ in range(300):
            if found >= per_pos:
                break
            r_km = rng.uniform(2.0, 5.0)
            ang = rng.uniform(0.0, 2.0 * math.pi)
            dlat = (r_km * 1000.0 * math.sin(ang)) / 111320.0
            dlon = (r_km * 1000.0 * math.cos(ang)) / (111320.0 * math.cos(math.radians(pos["lat"])))
            lat, lon = pos["lat"] + dlat, pos["lon"] + dlon
            # Must lie inside the same scene's true polygon
            if target_scene not in scenes_covering(lon, lat, [target_scene]):
                continue
            # >= 1.5 km from any inventory entry
            if any(dist_m((lat, lon), ic) < 1500.0 for ic in all_inv_coords):
                continue
            wc = landcover_fractions(lat, lon)
            if wc.get("built_frac", 1.0) >= 0.20:
                continue
            if wc.get("rural_frac", 0.0) < 0.60:
                continue
            negs.append({
                "name": f"bg_{pos['name']}_{found+1}",
                "lat": lat,
                "lon": lon,
                "unexcavated": False,
                "truth": False,
                "scene_stem": target_scene.stem,
            })
            found += 1
    return negs


def stretch_rgb(chip: np.ndarray) -> np.ndarray:
    rgb = np.stack([chip[BAND_R], chip[BAND_G], chip[BAND_B]], axis=-1)
    valid = (chip[BAND_R] > 0) & (chip[BAND_G] > 0) & (chip[BAND_B] > 0)
    out = np.zeros_like(rgb)
    if np.any(valid):
        for c in range(3):
            lo, hi = np.percentile(rgb[..., c][valid], [2, 98])
            out[..., c] = np.clip((rgb[..., c] - lo) / max(hi - lo, 1e-6), 0, 1)
    return out


def bootstrap_auc(pos: List[float], neg: List[float], n_boot: int = 1000, seed: int = 2863) -> Tuple[float, float, float]:
    rng = np.random.default_rng(seed)
    base = auc(pos, neg)
    if not np.isfinite(base):
        return base, float("nan"), float("nan")
    p_arr, n_arr = np.asarray(pos), np.asarray(neg)
    vals = []
    for _ in range(n_boot):
        pb = rng.choice(p_arr, size=len(p_arr), replace=True).tolist()
        nb = rng.choice(n_arr, size=len(n_arr), replace=True).tolist()
        vals.append(auc(pb, nb))
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return base, float(lo), float(hi)


def run_s7(bundle_dir: Path, corona_path: Optional[Path] = None) -> None:
    scenes = index_bundle(bundle_dir)
    print(f"Indexed {len(scenes)} GÖKTÜRK-2 scenes.")
    positives, all_inv_coords = load_known_sites()

    # Keep only positives covered by a non-winter polygon
    covered_pos = []
    for p in positives:
        hits = scenes_covering(p["lon"], p["lat"], scenes)
        if hits:
            p = dict(p, truth=True, scene_stem=hits[0].stem, scene_date=hits[0].date)
            covered_pos.append(p)
    print(f"Covered positives: {len(covered_pos)} ({sum(p['unexcavated'] for p in covered_pos)} unexcavated)")

    negatives = sample_backgrounds(covered_pos, scenes, all_inv_coords, per_pos=3, seed=2863)
    print(f"Sampled matched background points: {len(negatives)}")

    scene_map = {s.stem: s for s in scenes}
    results = []
    gallery_items = []

    for item in covered_pos + negatives:
        sc = scene_map[item["scene_stem"]]
        tif = ensure_extracted(sc)
        chip, frac = read_gokturk_chip(tif, item["lon"], item["lat"], half_m=HALF_M)
        if frac < 0.70:
            # Try next available scene if this one sits on a swath edge
            alt_hits = scenes_covering(item["lon"], item["lat"], scenes)
            for alt in alt_hits[1:]:
                tif2 = ensure_extracted(alt)
                c2, f2 = read_gokturk_chip(tif2, item["lon"], item["lat"], half_m=HALF_M)
                if f2 > frac:
                    chip, frac, sc = c2, f2, alt
                    if frac >= 0.70:
                        break
        scores = score_chip(chip)
        rec = {
            "name": item["name"],
            "truth": item["truth"],
            "unexcavated": item["unexcavated"],
            "scene_date": sc.date,
            "valid_frac": round(frac, 3),
            **{k: round(v, 3) if np.isfinite(v) else None for k, v in scores.items()},
        }
        results.append(rec)
        if item["truth"]:
            cor = None
            if corona_path and corona_path.exists():
                cor, _ = read_corona_chip([corona_path], item["lon"], item["lat"], half_m=400.0)
            # Crop central 800x800m for gallery
            c_idx = compute_gokturk_indices(chip)
            h, w = chip.shape[1], chip.shape[2]
            sl_y = slice(max(0, h // 2 - 160), min(h, h // 2 + 160))
            sl_x = slice(max(0, w // 2 - 160), min(w, w // 2 + 160))
            gallery_items.append((rec, stretch_rgb(chip[:, sl_y, sl_x]), c_idx["NDVI"][sl_y, sl_x], c_idx["HP_TEX"][sl_y, sl_x], cor))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # Save anonymized results (zero coordinates!)
    (OUT_DIR / "s7_results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n=== PER-SITE POSITIVE SCORES (GÖKTÜRK-2 2.5 m) ===")
    for r in results:
        if r["truth"]:
            tag = "UNEXC" if r["unexcavated"] else "CTRL "
            print(f"  [{tag}] {r['name']:22s} ({r['scene_date']}, valid={r['valid_frac']:.2f})  "
                  f"S7a(NDVI)={r['s7a_ndvi']:+.2f}  S7b(TEX)={r['s7b_tex']:+.2f}  S7c(COMB)={r['s7c_comb']:+.2f}")

    print("\n=== EXPERIMENT S7 METRICS ===")
    for metric in ("s7a_ndvi", "s7b_tex", "s7c_comb"):
        pos_all = [r[metric] for r in results if r["truth"] and r[metric] is not None]
        pos_un = [r[metric] for r in results if r["truth"] and r["unexcavated"] and r[metric] is not None]
        neg_all = [r[metric] for r in results if not r["truth"] and r[metric] is not None]
        a_all, lo_all, hi_all = bootstrap_auc(pos_all, neg_all)
        r5_all = recall_at_fpr(pos_all, neg_all, 0.05)
        a_un, lo_un, hi_un = bootstrap_auc(pos_un, neg_all)
        r5_un = recall_at_fpr(pos_un, neg_all, 0.05)
        print(f"  {metric:10s} | ALL (n={len(pos_all)} vs {len(neg_all)}): AUC={a_all:.3f} [{lo_all:.3f}, {hi_all:.3f}] R@FPR5={r5_all:.2f} "
              f"| UNEXC (n={len(pos_un)}): AUC={a_un:.3f} [{lo_un:.3f}, {hi_un:.3f}] R@FPR5={r5_un:.2f}")

    # Render gallery of all 8 covered sites
    if gallery_items:
        n_rows = len(gallery_items)
        fig, axes = plt.subplots(n_rows, 4, figsize=(15, 3.1 * n_rows), facecolor="#0d1117")
        if n_rows == 1:
            axes = np.expand_dims(axes, 0)
        fig.suptitle("Experiment S7 Pilot — GÖKTÜRK-2 (2.5 m) + 1968 CORONA on All 8 Covered Rural Sites",
                     color="#e6edf3", fontsize=13, fontweight="bold", y=0.992)
        titles = ["GÖKTÜRK-2 2.5 m RGB", "GÖKTÜRK-2 2.5 m NDVI", "GÖKTÜRK-2 2.5 m HP Texture", "1968 CORONA (~2.2 m)"]
        for r_i, (rec, rgb, ndvi, tex, cor) in enumerate(gallery_items):
            for c_i in range(4):
                ax = axes[r_i, c_i]
                ax.set_facecolor("#161b22")
                ax.set_xticks([])
                ax.set_yticks([])
                for sp in ax.spines.values():
                    sp.set_edgecolor("#30363d")
                if r_i == 0:
                    ax.set_title(titles[c_i], color="#e6edf3", fontsize=10.5)
            h, w = rgb.shape[:2]
            axes[r_i, 0].imshow(rgb)
            axes[r_i, 0].plot(w / 2, h / 2, "+", color="#ff7b72", ms=10, mew=1.4)
            tag = "UNEXC" if rec["unexcavated"] else "CTRL"
            axes[r_i, 0].set_ylabel(
                f"{rec['name']}\n[{tag}] {rec['scene_date']}\nNDVI={rec['s7a_ndvi']:+.2f} TEX={rec['s7b_tex']:+.2f}",
                color="#c9d1d9", fontsize=8.5, labelpad=6,
            )
            v = ndvi[np.isfinite(ndvi)]
            lo, hi = np.percentile(v, [2, 98]) if v.size else (-0.2, 0.5)
            axes[r_i, 1].imshow(ndvi, cmap="RdYlGn", vmin=lo, vmax=hi)
            axes[r_i, 1].plot(w / 2, h / 2, "+", color="#0d1117", ms=10, mew=1.4)

            tv = tex[np.isfinite(tex)]
            t98 = float(np.percentile(tv, 98)) if tv.size else 50.0
            axes[r_i, 2].imshow(tex, cmap="magma", vmin=0, vmax=max(t98, 1.0))
            axes[r_i, 2].plot(w / 2, h / 2, "+", color="#58a6ff", ms=10, mew=1.4)

            if cor is not None:
                valid_c = cor[cor > 0]
                clo, chi = np.percentile(valid_c, [2, 98]) if valid_c.size else (0, 255)
                axes[r_i, 3].imshow(np.clip((cor - clo) / max(chi - clo, 1e-6), 0, 1), cmap="gray")
                axes[r_i, 3].plot(cor.shape[1] / 2, cor.shape[0] / 2, "+", color="#ff7b72", ms=10, mew=1.4)
            else:
                axes[r_i, 3].text(0.5, 0.5, "Outside\n1105-2267da001", color="#8b949e",
                                  ha="center", va="center", fontsize=8.5, transform=axes[r_i, 3].transAxes)
        plt.tight_layout(rect=[0, 0, 1, 0.975])
        GALLERY_PATH.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(GALLERY_PATH, dpi=140, facecolor=fig.get_facecolor())
        plt.close(fig)
        print(f"Saved gallery to {GALLERY_PATH}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--corona", type=Path, default=None)
    args = ap.parse_args()
    run_s7(args.bundle, args.corona)


if __name__ == "__main__":
    main()
