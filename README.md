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
| **II** | **Subsurface Ghost Hunter** *(this repo)* | Buried Roman foundations in Niğde | ESA Sentinel-2 |
| **III** | [ZTF Shadow & Blindspot Hunter](https://github.com/CemreMetin/ztf-shadow-hunter) | Suddenly dimming stars & AI blind spots | ZTF / ALeRCE |

### My Twist on Satellite Archaeology
- **5-year "long exposure" of the ground:** Farmers rotate crops, plow differently, and leave tractor tracks that vanish the next season. A buried Roman stone wall hasn't moved in 2,000 years. Stacking 5 consecutive May–July dry-transition seasons cancels out modern farming noise and leaves only stubborn subsurface scars.
- **The Ghost Index (anti-Google-Earth filter):** Instead of flagging every straight line in a field, I score **persistent subsurface spectral geometry (NDVI + Red-Edge + SWIR Moisture)** divided by **visible RGB edge energy**. If a road, fence, or canal is already obvious on Google Earth, it gets vetoed automatically.
- **Zero-cost cloud autopilot + encrypted public repo:** A nightly GitHub Actions job crawls through a deterministic 2×2 km grid using a single integer cursor (`data/cursor.txt`). Raw coordinates are never committed to Git — they're HMAC-SHA256 encrypted inside the `.npz` packs and only decrypted locally during Sunday triage so nothing leaks to looters.
- **Hydrological byproducts instead of trash:** While hunting buried foundations, the pipeline also logs persistent buried riverbeds (`data/paleochannels.csv`) and drought-resistant subsurface moisture spots (`data/subsurface_springs.csv`) — classic clues for where ancient settlements and cisterns actually sat.

---

## What It Looks For

1. **Subsurface Ghosts (Main Target):** Buried stone walls, Roman *villa rustica* foundations, forts, or paved *Via Romana* road segments that starve crop roots of water in the exact same pixels across at least 3 of the last 5 years — while looking like flat, empty farmland in normal RGB.
2. **Paleochannels (Byproduct):** Sinuous, multi-year high-moisture SWIR (`NDMI`) corridors marking dried-up ancient riverbeds, logged to `data/paleochannels.csv`.
3. **Subsurface Springs / Cisterns (Byproduct):** Tiny, localized wet spots that stay stubbornly moist during peak Anatolian summer drought, logged to `data/subsurface_springs.csv`.

---

## How It Works

Downloading full 800 MB Sentinel-2 scenes in CI would blow up both disk space and runtime. Instead, the pipeline uses Copernicus's **Compute-to-Data Process API** to pull only tiny `256×256` 7-band composites straight into RAM and splits the work into **three stages**:

```mermaid
flowchart TD
    A[Secret TARGET_BBOX<br/>2x2 km Deterministic Grid] --> B[Nightly GitHub Actions<br/>cursor.txt -> Next 8 Tiles]
    B --> C[CDSE Compute-to-Data<br/>5 Years x 7 Bands Least-CC Mosaic]
    C --> D[Spatial High-Pass + 5-Year Persistence<br/>NDVI + Red-Edge NDRE + SWIR NDMI]
    D -->|Sinuous Moisture Corridor| E[data/paleochannels.csv]
    D -->|Compact Drought-Resistant Spot| F[data/subsurface_springs.csv]
    D --> G[Ghost Index + Right-Angle / Parallel Geometry<br/>+ Analytical Vetos]
    G --> H[Encrypted Compact Packs<br/>pending_candidates/ghost_batch_*.npz]
    H --> I[Sunday Local Triage UI<br/>Right: Verify · Down: Reject · Up: Flag · g: Maps]
```

- **Stage 1 — Nightly Cloud Sweep (`pipeline/worker.py`):** Every night at `03:30 UTC`, GitHub Actions reads the cursor (`data/cursor.txt` for box mode or `data/cursor_corridors.txt` for multi-corridor polyline mode), pulls the next 6 tiles (5 years × 7 bands using server-side `ORBIT` pixel-wise median composites across `May 5 – June 20` with `BICUBIC` upsampling: `R, G, B, NDVI, NDRE, NDMI, NDBI`), removes whole-field crop bias via Gaussian high-pass detrending, and runs sign-pure persistence (`|pos - neg|`) and geometric detection strictly on native 10m `NDVI` (with 20m `NDRE`/`NDMI` as supporting spectral confirmation).
- **Stage 2 — Analytical Vetos (`pipeline/vetos.py` & `pipeline/osm.py`):** Runs a single batched Overpass query (with 3-mirror fallback) to mask mapped roads/canals (`OSM_INFRA`) and settlements (`BUILT_UP`) per segment, alongside segment-level RGB surface masking (`SURFACE_VISIBLE`), length-filtered cadastre suppression (`CADASTRE_ALIGNED`), side-lobe echo removal, `EPHEMERAL`, and `NO_GEOMETRY` gates.
- **Stage 3 — Sunday Keyboard Review (`triage.py`):** A dark-mode 4-panel viewer (`True Color RGB | 5-Year Crop-Mark | 5-Year SWIR Moisture | Persistence + Detected Geometry`) plus a year-by-year persistence bar chart (`2022–2026`). Hit `Right` to verify, `Down` to reject, `Up` to flag, `g` to pop open Google Maps Satellite directly in your browser, and `Left` to undo.

---

## Field Journal (Real Bugs & Calibration)

I document every Sunday's real results — including failures, naive assumptions, and calibration fixes — under [`journal/`](journal/week01_calibration.md):
- **[Week 1 — The "125m Stadium Trap" & V1 → V4 Calibration](journal/week01_calibration.md):** First 96 km² Niğde sweep, why V1 found 0 villas, how `run_log.csv` exposed a 70m RGB dilation blanket (`67/70` windows vetoed), and the V4 overhaul (10m-only NDVI geometry, `BICUBIC` upsampling, and cadastral grid suppression).
- **[Week 1 (Part II) — The Humbling Benchmark & Scientific Pivot](journal/week01_part2_scientific_pivot.md):** Why we killed Landsat/CNN hype, how our NASA TESS-style Injection-Recovery benchmark (`benchmarks/injection_recovery.py`) caught V5 collapsing from `100%` to `0–12%` on realistic farmland, and the 148-reference Central Anatolian literature review shaping V6.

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
The 22-test offline suite (zero network calls) verifies the full pipeline and benchmark against synthetic 5-year scenarios: a buried rectangular Roman foundation (detected), a 30°-rotated villa inside an invisible modern parcel grid (detected), a pure modern parcel grid (vetoed), mapped OSM highways/canals (`OSM_INFRA` vetoed) and settlements (`BUILT_UP` vetoed while dry bare soil survives), a modern road visible in RGB (vetoed), a single-year tractor track (erased), collinear broken lines (not counted as parallel), corridor polyline tiling/deduping/end-exclusion, batched Overpass mirrors, CDSE 401 refresh / 403 fail-fast, paleochannel/spring extraction, coordinate encryption, and benchmark completeness/FP normalization.

---

## Project Layout

```text
.
├── .github/workflows/nightly_ghost_hunt.yml   # Nightly 03:30 UTC GitHub Actions job (6 tiles/night)
├── benchmarks/
│   └── injection_recovery.py                  # TESS-style Injection-Recovery completeness & FP/100 km² benchmark
├── core/
│   ├── crypto.py                              # Zero-dependency HMAC-SHA256 coordinate encryption
│   ├── notifier.py                            # Optional Telegram summary ping
│   └── state.py                               # Cursor & CSV helpers
├── pipeline/
│   ├── grid.py                                # Deterministic 2x2 km box & ancient-corridor polyline tile slicer
│   ├── cdse.py                                # Copernicus CDSE OAuth + 5-year ORBIT median Process API (BICUBIC)
│   ├── osm.py                                 # Batched 3-mirror Overpass road/canal/settlement rasterizer
│   ├── ghost_math.py                          # High-pass detrending, net persistence, segment-level vetos & byproducts
│   ├── vetos.py                               # Geometry, ephemerality, RGB visibility & Ghost Index vetos
│   └── worker.py                              # Nightly cloud scanner
├── journal/                                   # Weekly field logs & anonymized dark-mode figures
├── tests/
│   ├── test_ghost_pipeline.py                 # End-to-end synthetic 5-year pipeline tests (19 tests)
│   └── test_benchmark.py                      # Offline Injection-Recovery benchmark tests (3 tests)
├── triage.py                                  # Dark-mode 4-panel Sunday keyboard reviewer
├── requirements-worker.txt                    # Lightweight CI dependencies
└── requirements.txt                           # Full local environment (+ matplotlib, pandas)
```

---

## Ethics & Responsible Archaeology

This project is strictly for **non-invasive remote sensing and citizen science**. Coordinates are encrypted in the repository specifically so potential archaeological features are never exposed publicly. Any genuinely promising multi-year subsurface anomaly should be reported to local museum authorities or university archaeology departments (such as the Niğde Museum Directorate or Tyana Excavation team) — never excavated privately.

---

## Credits
- Satellite imagery from the **ESA Copernicus Sentinel-2 Mission** via the **Copernicus Data Space Ecosystem (CDSE)**.
- Workflow & Sunday triage architecture adapted from my earlier **TESS Planet Hunter** project.
- Built and iterated with AI pair-programming via **Google Antigravity**.
