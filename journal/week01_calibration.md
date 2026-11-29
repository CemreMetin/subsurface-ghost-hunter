# Week 1 Field Log — The "125m Stadium Trap" (Nov 26–29, 2026)

> **TL;DR:** My bot scanned **24 tiles (~96 km²)** of the Kemerhisar–Bor plain in Niğde across 5 years of Sentinel-2 imagery for \$0. Result: **0 buried Roman villas**, **47 persistent paleochannels**, and **276 persistent subsurface moisture spots**. Here is what broke, what actually worked, and how I calibrated V2.

---

## 1. The Raw Numbers (First 3 Nights)

| Metric | Value | Notes |
| :--- | :---: | :--- |
| Area swept | **24 tiles (~96 km²)** | `data/cursor.txt` moved `0 -> 24` |
| Ghost Candidates (`.npz`) | **0** | Over-strict V1 geometry detector |
| Paleochannels (`data/paleochannels.csv`) | **47** | Up to **93% 5-year persistence**, `NDMI Z = 2.99` |
| Subsurface Springs (`data/subsurface_springs.csv`) | **276** | Dozens at **100% 5-year persistence** |
| Cloud cost | **\$0.00** | GitHub Actions free tier + CDSE free tier |

![Week 1 Real Niğde Byproducts Overview](figures/week01_byproducts_overview.png)

---

## 2. Two Real Bugs & One Naive Mistake

### Bug #1 (Night 1): `units: "REFLECTANCE"` on `SCL` and `dataMask`
On the very first GitHub Actions run, every single tile returned `too few clear seasons (0)` after 5 minutes of silent retries.
* **Root cause:** In Sentinel Hub's Evalscript v3, setting `units: "REFLECTANCE"` for an input list that includes `SCL` (Scene Classification Layer) and `dataMask` triggers an `HTTP 400 Bad Request` because those two bands only exist as integer `DN` values.
* **Fix:** Removing `units` lets Sentinel-2 L2A return reflectance automatically for optical/SWIR bands and `DN` for `SCL`/`dataMask`. Also added explicit 4xx error logging so the pipeline never fails silently again.

### Naive Mistake #2 (Sunday #1): "The 125m Stadium Trap"
After fixing CDSE, 3 full nights ran green and swept 96 km² of Niğde — yet `pending_candidates/` came back completely empty (**0 candidates**).

Why? **Synthetic-test blindness.**
1. In my synthetic unit test, I drew razor-sharp 1-pixel walls with zero jitter across all 5 years. Because they looked so crisp, I set `HoughLinesP(minLineLength=16, threshold=22)` and hard-zeroed every pixel with `temporal_persistence < 0.55`.
2. **Reality check on 10m Sentinel-2 pixels:** On a `256×256` tile covering `2.0 × 2.0 km` (~7.8 m/pixel), `minLineLength=16` requires **125 meters of completely unbroken straight line**! A typical Anatolian Roman *villa rustica* is **30–80 meters** (4–10 pixels), not a football stadium.
3. Worse, real Sentinel-2 images have **0.5–1.0 pixel registration jitter** between 2022 and 2026. Hard-thresholding `persistence >= 0.55` shattered real fuzzy crop marks into short broken fragments that `HoughLinesP` threw away.
4. **Blind observability:** `worker.py` only printed `veto_stats` in `DRY_RUN` mode, so I couldn't even see which veto killed how many windows.

![Week 1 V1 vs V2 Stadium Trap Explainer](figures/week01_stadium_trap_explainer.png)

---

## 3. Calibration V2 (Deployed Sunday #1)

Instead of blindly lowering standards and drowning in modern fields, I kept the **anti-Google-Earth (`SURFACE_VISIBLE`)** and **modern concrete (`BUILT_UP`)** vetos strict, and fixed the actual physical mismatch:

1. **Soft Persistence Weighting + Sub-Pixel Tolerance:** Replaced the hard binary cutoff with `|stacked_signal| * persistence^1.5` plus a light `sigma=0.8` Gaussian blur so 0.5–1.0 px inter-year jitter reinforces rather than shatters buried walls.
2. **Realistic Roman Scale:** Lowered `minLineLength` from `16 px` (~125 m) to **`8 px` (~62 m)** and `threshold` from `22` to **`8`** (so an 8–12 px wall can actually gather enough Hough votes!), with `line_count >= 3` and `ghost_index >= 0.90`.
3. **Permanent Veto Telemetry (`data/run_log.csv`):** Every nightly run now logs exact veto counts (`BUILT_UP`, `SURFACE_VISIBLE`, `EPHEMERAL`, `NO_GEOMETRY`, `LOW_GHOST`) so next Sunday we can plot the full V1 → V2 funnel.

---

## 4. V2 Live Run Telemetry & The V3 → V4 Deep Audit

Right after deploying V2, a live 8-tile run (`tiles 24..31`) wrote our very first telemetry row to `data/run_log.csv`:

```csv
run_date,tile_start,tile_end,candidates,paleochannels,springs,veto_built_up,veto_surface_visible,veto_ephemeral,veto_no_geometry,veto_low_ghost
2026-11-29,24,31,0,14,31,3,67,0,0,0
```

That single line was worth its weight in gold:
* **`veto_no_geometry = 0`** — V2 completely cured the 125m Stadium Trap!
* **`veto_surface_visible = 67` out of 70 windows** — Our `9×9` RGB edge dilation (70 meters wide!) was blanketing the entire Niğde plain whenever fine soil texture triggered Canny edges.

Before running V3, I ran an independent read-only technical audit across the entire codebase, which uncovered **four deeper traps** that went straight into **Calibration V4**:

1. **20m NEAREST Resampling Artifacts:** `B05`, `B8A`, and `B11` are natively 20m bands. CDSE Process API defaults to `NEAREST` upsampling, creating blocky 20m UTM-aligned staircases that faked `90°` right angles! **Fix:** Switched Process API to `BICUBIC` upsampling and restricted Canny/Hough line detection strictly to native 10m `NDVI` (`B08/B04`), using 20m `NDRE`/`NDMI` only as a `0.8×–1.2×` supporting score multiplier.
2. **Collinear "Fake Parallel" Lines:** Measuring Euclidean distance between segment midpoints counted broken pieces of the *same* straight line as a parallel pair. **Fix:** Required a true perpendicular offset `>= 3 px` along the line normal.
3. **Modern Cadastral Grid Suppression (`CADASTRE_ALIGNED`):** Modern land-consolidation (*toplulaştırma*) parcels align along 1–2 dominant axes per tile. **Fix:** Estimated the tile's dominant cadastral axis + its perpendicular axis, suppressed lines aligned within adaptive tolerance `max(5°, atan(2/L))` plus a `±4 px` (~31 m) corner corridor, and vetoed windows where `>70%` of line length hugs the modern cadastre.
4. **Hardening & Security:** Fixed an empty-string `IGNORE_SALT` fallback trap (enforcing `>= 16` char secrets before calling CDSE), added `401` token auto-refresh and `403` fail-fast cursor protection, closed a 32 px unscanned strip on tile edges, and added GitHub Actions `concurrency` locking.

V4 is verified on **11 synthetic unit tests** (including a 30°-rotated buried villa inside a dense invisible parcel grid) and is now ready for its first live Niğde sweep.

---

## 5. After V4 — First Live Sweep (`tiles 32..39` → 4 Real Candidates!)

Running V4 live on the next 8 Niğde tiles (`tiles 32..39`) immediately produced our **first 4 real subsurface ghost candidates** (`pending_candidates/ghost_batch_20261129_0849.npz`, 346 KB) alongside 14 paleochannels and 11 subsurface springs:

| Run | Version | Tiles | Candidates | Surface Visible | Built-Up | Ephemeral | No Geometry |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Run #1 | V2 | `24–31` | **0** | 67 | 3 | 0 | 0 |
| Run #2 | **V4** | `32–39` | **4** | 98 | 9 | 8 | 1 |

![Live Niğde Telemetry V2 vs V4](figures/week01_v2_vs_v4_telemetry.png)

![First 4 Real Niğde Ghost Candidates (V4, Coordinates Redacted)](figures/week01_v4_candidates_grid.png)

### First Live Sunday Triage Outcome (`0/4` Ruins, `4/4` Fast Rejects)
All 4 candidates were triaged side-by-side with `triage.py` + Google Maps Satellite in under 3 minutes:
* **#1 (`87b0fb89`):** Modern highway/canal corridor (low-contrast shoulder slipped under `32%` RGB) → **Rejected**
* **#2 (`7fbae51d`):** Hillside dirt farm track + modern parcel boundary → **Rejected**
* **#3 (`22e891e4`):** Narrow (~2m) vegetated drainage/irrigation ditches + dirt track (too thin for 10m Sentinel-2 RGB, clearly visible in high-res Google Maps) → **Rejected**
* **#4 (`acb54540`):** Farm access driveway + gravel road / embankment → **Rejected**

**Key takeaway:** Every single V4 false positive was modern linear infrastructure (roads, dirt tracks, irrigation ditches). Adding an **OpenStreetMap (`highway` + `waterway`) buffer mask** in Week 2 will eliminate this entire class automatically.

---

## 6. V5 Deployed & Next Up (Week 2)
Right after Sunday #1 triage, **V5** was implemented and verified (**17/17 offline tests passing**):
* **Ancient Corridor Mode (`TARGET_CORRIDORS`):** Supports multi-point polylines connecting historic hubs, excludes already-excavated anchor centers (`3 km` radius), deduplicates tiles on a shared grid, interleaves corridors round-robin, and tracks progress separately in an HMAC-fingerprinted `data/cursor_corridors.txt`.
* **OSM Road & Canal Masking (`pipeline/osm.py` + `OSM_INFRA` veto):** Rasterizes Overpass `highway`/`waterway` vectors (±2 px normal, ±4 px major highways/canals) with zero-crash fallback so mapped modern roads don't eat candidate slots.

Next up for Week 2:
* Let V5 sweep the remaining Kemerhisar–Bor tiles (with live `OSM_INFRA` masking) while preparing a prioritized Tier 1 / Tier 2 corridor list across Niğde's outer plains (Konya Plain approach, Aladağlar plain, Cilician Gates, caravanserai routes).
* Evaluate whether unmapped rural dirt tracks/ditches need a dedicated single-axis linear veto in V6, and explore adding **Copernicus GLO-30 DEM Hillshade** (30m open elevation relief).
