# Subsurface Ghost Hunter

![Python](https://img.shields.io/badge/Python-3.11-blue?logo=python&logoColor=white)
![Sentinel-2](https://img.shields.io/badge/Data-ESA%20Sentinel--2%20L2A-0B3D91)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-Nightly-2088FF?logo=githubactions&logoColor=white)
![Privacy](https://img.shields.io/badge/Coords-HMAC--SHA256%20Encrypted-2ea44f)

**Part II of the Sunday Hunter Trilogy** — after building [TESS Planet Hunter](https://github.com/CemreMetin/tess-planet-hunter) and learning the hard way that the IAU won't let me name an exoplanet after myself, I decided to aim my next satellite slightly closer to home: literally down at the wheat fields outside my window.

I've lived in **Niğde, Turkey** for years, surrounded by a 2nd-century Roman pool, rock-cut churches, volcanic mountains, and the ancient city of Tyana. There are two millennia of history sitting under this province, and yet somehow I've still never stumbled onto a single *"Marcus Aurelius slept here"* plaque that wasn't already on TripAdvisor. Obviously I'm not grabbing a shovel (both illegal and way too much cardio), so I built a nightly satellite pipeline instead.

I didn't want to waste my weekends squinting at Google Earth — everyone with Wi-Fi has already done that. So I borrowed a trick from astronomy: **long-exposure stacking**. Every night, a free GitHub Actions worker sweeps the next batch of 2×2 km tiles, stacks **5 years of European Space Agency Sentinel-2 imagery**, filters out anything already visible on the surface, and leaves me a tiny encrypted `.npz` pack to review in 15 minutes on Sunday morning with a dark-mode keyboard UI.

### The Sunday Hunter Trilogy

| Part | Project | What It Hunts | Open Data |
| :---: | :--- | :--- | :--- |
| **I** | [TESS Planet Hunter](https://github.com/CemreMetin/tess-planet-hunter) | Undiscovered exoplanets | NASA TESS |
| **II** | **Subsurface Ghost Hunter** *(this repo)* | Buried Roman foundations & ploughed mounds in Central Anatolia | ESA Sentinel-2 + GLO-30 DEM |
| **III** | [ZTF Shadow & Blindspot Hunter](https://github.com/CemreMetin/ztf-shadow-hunter) | Suddenly dimming stars & AI blind spots | ZTF / ALeRCE |

### My Twist on Satellite Archaeology
- **5-year "long exposure" of the ground:** Farmers rotate crops, plow differently, and leave tractor tracks that vanish the next season. A buried Roman stone wall hasn't moved in 2,000 years. Stacking the same early-summer dry-transition window (`June 8 – July 12`) across 5 years cancels out modern farming noise and leaves only stubborn subsurface scars.
- **The Ghost Index (anti-Google-Earth filter):** Instead of flagging every straight line in a field, I score **persistent subsurface spectral geometry (NDVI + Red-Edge + SWIR Moisture)** divided by **visible RGB edge energy**. If a road, fence, or canal is already obvious on Google Earth, it gets vetoed automatically.
- **Zero-cost cloud autopilot + encrypted public repo:** A nightly GitHub Actions job crawls through a deterministic 2×2 km grid using a single integer cursor (`data/cursor.txt`). Raw coordinates are never committed to Git — they're HMAC-SHA256 encrypted inside the `.npz` packs and only decrypted locally during Sunday triage so nothing leaks to looters.
- **Hydrological byproducts instead of trash:** While hunting buried foundations, the pipeline also logs persistent buried riverbeds (`data/paleochannels.csv`) and drought-resistant subsurface moisture spots (`data/subsurface_springs.csv`) — classic clues for where ancient settlements and cisterns actually sat.

---

## What It Looks For

1. **Subsurface Ghosts (Linear Foundations):** Buried stone walls, Roman *villa rustica* foundations, forts, or paved *Via Romana* road segments that starve crop roots of water in the exact same pixels across at least 3 of the last 5 years — while looking like flat, empty farmland in normal RGB.
2. **Ploughed-Down Mounds / Höyüks (V8.1 Elevation-First Funnel):** Subtle low-relief archaeological mounds sitting on flat Anatolian plains, filtered at zero Sentinel-2 cost via elevation, open archaeological inventories, and land-cover masks before spending a single Copernicus Processing Unit.
3. **Paleochannels & Subsurface Springs (Byproducts):** Sinuous multi-year high-moisture SWIR (`NDMI`) corridors marking dried-up ancient riverbeds (`data/paleochannels.csv`), plus compact wet spots that stay stubbornly moist during peak Anatolian summer drought (`data/subsurface_springs.csv`).

---

## How It Works

Downloading full 800 MB Sentinel-2 scenes in CI would blow up both disk space and runtime. Instead, the nightly pipeline uses Copernicus's **Compute-to-Data Process API** to pull only tiny `256×256` 7-band composites straight into RAM and splits the work into **three stages**:

```mermaid
flowchart TD
    A[Secret TARGET_BBOX / TARGET_CORRIDORS<br/>2x2 km Deterministic Grid] --> B[Nightly GitHub Actions<br/>cursor.txt -> Next 5 Tiles]
    B --> C[CDSE Compute-to-Data<br/>5 Years x 7 Bands Median Composite]
    C --> D[Spatial High-Pass + 5-Year Persistence<br/>NDVI + Red-Edge NDRE + SWIR NDMI]
    D -->|Sinuous Moisture Corridor| E[data/paleochannels.csv]
    D -->|Compact Drought-Resistant Spot| F[data/subsurface_springs.csv]
    D --> G[Ghost Index + Right-Angle / Parallel Geometry<br/>+ Analytical Vetos]
    G --> H[Encrypted Compact Packs<br/>pending_candidates/ghost_batch_*.npz]
    H --> I[Sunday Local Triage UI<br/>Verify · Reject · Flag · Maps · Envanter · CORONA]
```

- **Stage 1 — Nightly Cloud Sweep (`pipeline/worker.py`):** Every night GitHub Actions reads the cursor, pulls the next 5 tiles as one 5-year median image per tile, subtracts the whole-field crop pattern, and keeps only lines that show up in the same place year after year. Geometry is detected strictly on the sharpest band (10 m `NDVI`); the coarser 20 m moisture and red-edge bands only confirm. *Under the hood:* cron `03:30 UTC`; `data/cursor.txt` (box mode) or `data/cursor_corridors.txt` (corridor polyline mode); server-side `ORBIT` pixel-wise median over `June 8 – July 12` with `BICUBIC` upsampling (~44 PU/tile, staying under the 10,000 PU/month free tier); 7 bands (`R, G, B, NDVI, NDRE, NDMI, NDBI`); Gaussian high-pass detrending; sign-pure persistence `|pos - neg|`.
- **Stage 2 — Analytical Vetos (`pipeline/vetos.py` & `pipeline/osm.py`):** Anything with a boring modern explanation gets thrown out automatically: roads and canals already on OpenStreetMap, villages, lines you can already see in normal color, parcel boundaries, side-lobe echoes of a stronger line, and single-year tractor marks. *Veto codes:* `OSM_INFRA`, `BUILT_UP`, `SURFACE_VISIBLE`, `CADASTRE_ALIGNED`, `EPHEMERAL`, `NO_GEOMETRY` (powered by one batched Overpass query with 3-mirror fallback).
- **Stage 3 — Sunday Keyboard Review (`triage.py`):** A dark-mode 4-panel viewer (`True Color RGB | 5-Year Crop-Mark | 5-Year SWIR Moisture | Persistence + Detected Geometry` — plus a GLO-30 elevation panel and mound HUD for V8 batches) alongside a 5-year persistence bar chart (`2022–2026`). Hit `Right` to verify, `Down` to reject, `Up` to flag, `Left` to undo, `g` for Google Maps Satellite, `k` for Kültür Envanteri, and `c` for the 1968 CORONA Spy-Satellite Atlas.

---

## V8.1: Elevation First (DEM → 0-PU Prefilter → Sentinel-2)

My benchmarks showed that optical-only line detectors are good at buried walls but blind to ploughed-down settlement mounds (*höyük*). V8.1 flips the funnel order: Central Anatolian mounds are low hills sitting on otherwise dead-flat plains, so the cheapest first pass is a free elevation model, not Sentinel-2.

1. **0-PU Plain-Mound Finder (`pipeline/dem.py`):** Scans the free Copernicus GLO-30 30 m DEM for isolated dome-shaped rises on flat terrain, filtering out radar spikes and linear ridges via dome footprint, elongation, and fill-ratio checks.
2. **0-PU Inventory & Land-Cover Prefilter (`pipeline/inventory.py` & `pipeline/worldcover.py`):** Automatically removes sites already catalogued in **Wikidata / OSM / Vici**, plus modern roofs, tree canopies, water bodies, quarries, high-voltage power towers (`power=tower`), and volcanic rock outcrops using **ESA WorldCover 10 m** and OSM — all at **0 Copernicus Processing Units**.
3. **Targeted 5-Year Sentinel-2 Verification (`tools/v8_mound_hunt.py`):** Only the few unlisted, clean rural mounds left at the bottom of the funnel trigger 5-year `June 8 – July 12` Sentinel-2 stacks and spectral vetos (`TREE_CANOPY`, `NOT_DRY_CORE`, `BUILT_UP`), writing encrypted `.npz` batches straight for `triage.py`.

In live calibration, this 0-PU prefilter eliminated real-world false positives (unmapped industrial roofs, TanDEM-X radar spikes on power pylons, tree-lined irrigation canals, and volcanic basalt knolls) while **blindly rediscovering 6 published Central Anatolian mounds and monuments** (down to `4.8 m` relief) as positive controls before spending a single Sentinel-2 processing unit. Recent engineering changes are tracked in [AI_LOG.md](AI_LOG.md).

---

## The 10 m / 30 m Resolution Wall & Local 2.5 m Mode (`S1`–`S7`)

Before automating blindly, I pre-registered **7 offline & 0-PU experiments (`S1`–`S7`)** in [`journal/research/results_ledger.md`](journal/research/results_ledger.md) — measuring what global open satellites can *actually* do on real Anatolian farmland:

- **What works in the cloud (0-PU open data):** Copernicus GLO-30 DEM + ESA WorldCover + `August 1 – September 30` Sentinel-2 medians (AWS `sentinel-cogs`, `AUC 0.745` on matched mounds) + **Itiner-e 2025 Roman Roads** (`pipeline/roads.py`, non-vetoing priority & lost-station corridor windows).
- **Where global cloud data hits a physical ceiling:** 30 m DEM tops out at `~41–44%` known-mound recall (missing `<3.5 m` ploughed mounds and flat buried Roman sites); 10 m Sentinel-2 optical-only scanning fails base-rate area sweeps (`0/15` in `S2`); single-date 2.5 m automated scoring fails on single-season crop noise (`AUC 0.51` in `S7`).

**The takeaway — Two-Tier Architecture:**
1. **Cloud Baseline (this GitHub repo):** Runs automatically at zero cost on global open data as a reproducible reference pipeline and field guide.
2. **Local 2.5 m Discovery Mode (where the real Sunday hunt happens):** Global 10 m / 30 m satellites cannot resolve buried walls or faint ploughed mounds. To go deeper locally, pair this repo with **your country's open 2.5 m national satellite imagery** (e.g., **GÖKTÜRK-2 L3B 2.5 m R/G/B/NIR** in Türkiye via e-Devlet) + **1968 CORONA KH-4B (~2 m)** GeoTIFFs via `pipeline/gokturk.py` (exact rotated KML polygon matching) and **Itiner-e 2025** Roman road corridors (`pipeline/roads.py`). *(A dedicated Local 2.5 m Hunt Guide is coming next as the local scanner finishes calibration.)*

---

## Field Journal (Real Bugs & Calibration)

I document every Sunday's real results — including failures, naive assumptions, and calibration fixes — under [`journal/`](journal/week01_calibration.md):
- **[Week 1 — The "125m Stadium Trap" & V1 → V4 Calibration](journal/week01_calibration.md):** First 96 km² Niğde sweep, why V1 found 0 villas, how `run_log.csv` exposed a 70m RGB dilation blanket (`67/70` windows vetoed), and the V4 overhaul (10m-only NDVI geometry, `BICUBIC` upsampling, and cadastral grid suppression).
- **[Week 1 (Part II) — The Humbling Benchmark & Scientific Pivot](journal/week01_part2_scientific_pivot.md):** Why I killed the Landsat/CNN hype, how my NASA TESS-style Injection-Recovery benchmark (`benchmarks/injection_recovery.py`) caught V5 collapsing from `100%` to `0–12%` on realistic farmland, and the 148-reference Central Anatolian literature review shaping V6.
- **[Week 1 (Part IV) — Decision Log & Pre-Registered Experiments (`S1`–`S7`)](journal/week01_part4_decision_log.md):** 32 engineering & scientific decisions, the LLM blind test, the 30 m DEM ceiling, and the full append-only [Results Ledger](journal/research/results_ledger.md).

---

## Want to Run It Yourself?

### 1. Set up GitHub Secrets
In your repo under **Settings → Secrets and variables → Actions**, add:

| Secret | Required | Description |
| :--- | :---: | :--- |
| `CDSE_CLIENT_ID` | Yes | Free OAuth Client ID from [dataspace.copernicus.eu](https://dataspace.copernicus.eu) → User Settings → OAuth Clients |
| `CDSE_CLIENT_SECRET` | Yes | CDSE OAuth Client Secret |
| `TARGET_BBOX` | Yes* | Search area as `min_lon,min_lat,max_lon,max_lat` (used when `TARGET_CORRIDORS` is unset) |
| `TARGET_CORRIDORS` | Optional | Inter-node ancient corridors (`lon,lat:lon,lat;...`, supports polylines; skips excavated ends and interleaves tiles across corridors) |
| `COORD_SECRET` | Yes | Strong secret key (min. 16 characters) used to encrypt/decrypt coordinates in `.npz` and `.csv` files |
| `IGNORE_SALT` | Optional | Salt for anonymous hash IDs (min. 16 characters; defaults to `COORD_SECRET`) |
| `TELEGRAM_BOT_TOKEN` | Optional | Telegram bot token for nightly summaries (silently skipped if unset) |
| `TELEGRAM_CHAT_ID` | Optional | Telegram chat ID |

Enable **Read and write permissions** under **Settings → Actions → General → Workflow permissions**, then trigger **Actions → Nightly Subsurface Ghost Hunter → Run workflow** to test your first batch.

### 2. Set up your local Sunday environment
```bash
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# macOS / Linux:
# source venv/bin/activate

pip install -r requirements.txt
```

Create a local `.env` file (gitignored) with the same `COORD_SECRET` you added to GitHub Secrets:
```env
COORD_SECRET=your-secret-key-here
```

### 3. Your Sunday morning routine (~15 min)
```bash
git pull
python triage.py
```

### 4. Run the offline test suite & Injection-Recovery benchmark
```bash
PYTHONPATH=. python -m unittest discover -s tests -v
PYTHONPATH=. python -m benchmarks.injection_recovery --mode synthetic --save-fig
```
The offline suite (**81 tests, zero network calls** — any accidental network call fails the test) checks the pipeline against synthetic 5-year scenarios: a buried rectangular foundation (detected), a 30°-rotated villa inside an invisible modern parcel grid (detected), a pure modern parcel grid, mapped highways, settlements, and a road visible in RGB (all vetoed), and a single-year tractor track (erased). It also covers corridor polyline tiling, CDSE and Overpass error handling, paleochannel/spring extraction, coordinate encryption, the Injection-Recovery benchmark, V8.1 DEM / inventory / WorldCover, `S1`–`S7` experiment helpers, rotated GÖKTÜRK-2 KML polygon matching, and Itiner-e Roman road corridor annotation.

---

## Project Layout

```text
.
├── .github/workflows/nightly_ghost_hunt.yml   # Nightly 03:30 UTC GitHub Actions job (5 tiles/night)
├── benchmarks/
│   ├── injection_recovery.py                  # TESS-style Injection-Recovery completeness & FP/100 km² benchmark
│   ├── a3_real_sites.py                       # Positive control on known Central Anatolian sites
│   ├── v7_prototype.py                        # V7 offline prototype: optical multi-band blob detector (0 PU)
│   └── s1_bare_soil.py .. s7_gokturk.py       # Pre-registered experiments S1-S7 (AWS S2, FABDEM, detrend, GÖKTÜRK-2)
├── core/
│   ├── crypto.py                              # Zero-dependency HMAC-SHA256 coordinate encryption
│   ├── notifier.py                            # Optional Telegram summary ping
│   └── state.py                               # Cursor & CSV helpers
├── pipeline/
│   ├── grid.py                                # Deterministic 2x2 km box & ancient-corridor polyline tile slicer
│   ├── cdse.py                                # Copernicus CDSE OAuth + 5-year ORBIT median Process API (BICUBIC)
│   ├── osm.py                                 # Batched 3-mirror Overpass road/canal/settlement rasterizer
│   ├── dem.py                                 # V8.1: GLO-30 DEM tile cache + plain-mound dome finder (0 PU)
│   ├── inventory.py                           # V8.1: Wikidata / OSM / Vici known-site & power-tower inventory (0 PU)
│   ├── worldcover.py                          # V8.1: ESA WorldCover 10m land-cover prefilter (0 PU)
│   ├── gokturk.py                             # Local 2.5 m GÖKTÜRK-2 L3B (rotated KML polygon) & 1968 CORONA reader
│   ├── roads.py                               # Itiner-e 2025 Roman road corridors & lost-station windows (non-vetoing)
│   ├── ghost_math.py                          # High-pass detrending, net persistence, segment-level vetos & byproducts
│   ├── vetos.py                               # Geometry, ephemerality, RGB visibility & Ghost Index vetos
│   └── worker.py                              # Nightly cloud scanner
├── tools/
│   └── v8_mound_hunt.py                       # V8.1 funnel: --stage dem (0 PU) | --stage full
├── journal/                                   # Weekly field logs, research protocol & results ledger
├── tests/                                     # 81 offline tests (zero network calls)
├── triage.py                                  # Dark-mode Sunday keyboard reviewer (V6 ghost + V8.1 DEM modes)
├── requirements-worker.txt                    # Lightweight CI dependencies
└── requirements.txt                           # Full local environment (+ matplotlib, pandas)
```

---

## Ethics & Responsible Archaeology

This project is strictly for **non-invasive remote sensing and citizen science**. Coordinates are encrypted in the repository specifically so potential archaeological features are never exposed publicly. Any genuinely promising multi-year subsurface anomaly should be reported to local museum authorities or university archaeology departments (such as the Niğde Museum Directorate or Tyana Excavation team) — never excavated privately.

---

## Credits
- Satellite imagery from the **ESA Copernicus Sentinel-2 Mission** and **Copernicus GLO-30 DEM** via the **Copernicus Data Space Ecosystem (CDSE)** and **ESA WorldCover**.
- Workflow & Sunday triage architecture adapted from my earlier **TESS Planet Hunter** project.
- Built and iterated with AI pair-programming via **Google Antigravity** and **Claude Code** (recent engineering logs in [AI_LOG.md](AI_LOG.md)).
