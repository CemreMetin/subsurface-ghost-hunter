# Subsurface Ghost Hunter

> A non-invasive remote-sensing pipeline that looks for low, ploughed archaeological mounds in Central Anatolia using only free satellite and elevation data: no digging, no field collection, and candidate coordinates stay encrypted.

![Python](https://img.shields.io/badge/Python-3.11-blue?logo=python&logoColor=white)
![Open Data](https://img.shields.io/badge/Cloud-GLO--30%20%2B%20Sentinel--2%20%2B%20Itiner--e-0B3D91)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-Automated-2088FF?logo=githubactions&logoColor=white)
![Privacy](https://img.shields.io/badge/Coords-Encrypted%20%2B%20HMAC--SHA256-2ea44f)

**Part II of the Sunday Hunter Trilogy.** After building [TESS Planet Hunter](https://github.com/CemreMetin/tess-planet-hunter) and learning the hard way that the IAU won't let me name an exoplanet after myself, I aimed the next satellite closer to home: straight down at the wheat fields outside my window.

I have lived in Niğde, Turkey for years, surrounded by a 2nd-century Roman pool, rock-cut churches, volcanic cones, and the ancient city of Tyana. Two millennia of history sit under this province, yet I have still never stumbled onto a *"Marcus Aurelius slept here"* plaque that wasn't already on TripAdvisor. Grabbing a shovel is both illegal and way too much cardio, so I built a satellite pipeline instead.

The rule is simple: free open data runs automatically in the cloud, coordinates stay encrypted so nothing leaks to looters, and I review whatever survives in 15 minutes on Sunday morning with a dark-mode keyboard UI.

### The Sunday Hunter Trilogy

| Part | Project | What It Hunts | Open Data |
| :---: | :--- | :--- | :--- |
| **I** | [TESS Planet Hunter](https://github.com/CemreMetin/tess-planet-hunter) | Undiscovered exoplanets | NASA TESS |
| **II** | **Subsurface Ghost Hunter** *(this repo)* | Low ploughed-mound & buried-structure candidates in Central Anatolia | GLO-30 DEM, Sentinel-2, Itiner-e, CORONA, GÖKTÜRK-2 |
| **III** | [ZTF Shadow & Blindspot Hunter](https://github.com/CemreMetin/ztf-shadow-hunter) | Suddenly dimming stars & AI blind spots | ZTF / ALeRCE |

### Glossary (for the curious)

| Term | Meaning |
| :--- | :--- |
| **Höyük** | A settlement mound: centuries of mud-brick villages built on top of each other until they form a hill. Ploughing slowly flattens them. |
| **GLO-30** | Copernicus 30 m global elevation model. Free, but its vertical error is a few metres, about the height of the mounds we hunt. |
| **PU / 0-PU** | Copernicus Data Space *Processing Units*, the free monthly quota. "0-PU" means a step that spends none of it (e.g. AWS `sentinel-cogs`). |
| **CORONA** | 1960s US spy-satellite film, declassified. Shows Anatolia before tractors and irrigation erased many mounds. |
| **GÖKTÜRK-2** | Türkiye's 2.5 m Earth-observation satellite; imagery is free for citizens via `gezgin.gov.tr`. |
| **S1–S7, V1–V8.1** | Pre-registered experiments and pipeline versions; each one is logged with its result in the journal. |
| **Positive control** | A known site hidden from the pipeline to check that it can find real things blind. |

---

## What Actually Worked (and What Hit a Wall)

![Why V1 found 0 villas: a 125 m minimum line length was blind to a simulated 85 m Roman villa; recalibrating to 62 m locked on](journal/figures/week01_stadium_trap_explainer.png)
*Week 1's first lesson, on a simulated villa: a detector tuned for 125 m lines is blind to an 85 m building.*

When I started, I assumed stacking 5 years of 10 m Sentinel-2 imagery would expose buried Roman walls like a long-exposure astrophoto. Then I ran proper benchmarks and **7 pre-registered experiments (`S1`–`S7`)** on real Anatolian farmland (all logged in [`journal/research/results_ledger.md`](journal/research/results_ledger.md)). The numbers were humbling:

- **10 m optical line & spectral scanning failed area sweeps.** The V1–V6 nightly line detector caught only 1 of 30 known site-seasons (`A3`), and 92% of live vetos were modern roads or field edges. In `S2`, a 10 m Sentinel-2 spectral area scan found `0 / 15` known unexcavated mounds because every cell has hundreds of stronger modern anomalies (quarries, unmapped roofs, threshing floors).
- **30 m global DEM works, up to a hard ceiling.** Switching to elevation-first (`V8.1`, free Copernicus GLO-30 30 m + ESA WorldCover 10 m + open inventories) cut false alarms to `0.18 / 100 km²` and blindly rediscovered 6 published Anatolian mounds and monuments down to `4.8 m` relief at 0 Sentinel-2 cost. Across 18 out-of-region cells, though, 30 m DEM tops out around `41–44%` recall. It misses low `<3.5 m` ploughed mounds and flat buried Roman settlements like Faustinopolis.
- **Global August–September Sentinel-2 helps confirm, not discover.** In `S1` (0 PU via AWS `sentinel-cogs`), August–September all-scene medians separated unexcavated mounds from random fields (`AUC 0.745`), beating bare-soil filtering and winter windows.
- **Single-date 2.5 m automated scoring also hits crop noise.** In `S7`, single-date 2.5 m GÖKTÜRK-2 scalar scores sat at chance (`AUC 0.51–0.53`) because one ploughed field looks just as sharp as a mound, and arid-steppe mounds like Kızıl Höyük flip sign (greener than the steppe around them, `−3.83`). Visually, though, 2.5 m GÖKTÜRK-2 paired with 1968 CORONA (~2.2 m) shows mound rings, citadel walls, and soil marks that are completely invisible at 10 m.
- **The first full province sweep passed its blind test.** Across the remaining 21 Niğde cells, the 0-PU elevation funnel kept 82 rural mound candidates missing from every open inventory. Ranked blind, `#1 / 82` turned out to be **Çiller Höyük** (Ereğli, Konya): a Neolithic–Byzantine tell recorded by archaeological surveys but absent from Wikidata, OSM and the online Kültür Envanteri.
- **Three provinces later, still 0 confirmed new sites.** The same funnel then ran over Aksaray (20 cells) and Nevşehir (16 cells). It found two more known mounds blind (Varavan Höyük, Kızılözhöyüğü). A third, Çağlak Höyük, turned out to be an open-inventory site that leaked through the first pass, so it doesn't count as a blind find. A few open candidates remain; they are candidate anomalies, and none is a site until someone checks it on the ground or with geophysics. Numbers and denominators: [`docs/results/AUDIT_SUMMARY.md`](docs/results/AUDIT_SUMMARY.md).
- **Automated 2.5 m scanning is a triage tool, not a generator.** Live dry-only GÖKTÜRK-2 scans recovered `1 / 11` known sites (`9%`) inside a fixed false-alarm budget, so the 2.5 m layer is used to *look at* DEM candidates, not to find them.

---

## Two-Tier Architecture: Cloud Baseline + Local 2.5 m Hunt

Because global free satellites hit a 10 m / 30 m physics wall, this project splits cleanly into two jobs instead of pretending cloud 10 m data can do everything:

### 1. Cloud Baseline (This Repo + GitHub Actions, $0 Cost)
This is as far as free global satellites can go automatically in CI. It runs as a reproducible open-source reference pipeline:

```mermaid
flowchart TD
    A[Global Open Data<br/>GLO-30 30m DEM + WorldCover 10m] --> B[0-PU Mound & Geometry Filter<br/>pipeline/dem.py + pipeline/worldcover.py]
    B --> C[Open Inventory & Roman Roads<br/>Wikidata / OSM / Vici + Itiner-e 2025]
    C --> D[Multi-Year Sentinel-2 Verification<br/>CDSE or 0-PU AWS sentinel-cogs]
    D --> E[Encrypted Batches<br/>pending_candidates/*.npz]
    E --> F[Sunday Local Triage UI<br/>triage.py: Maps · Envanter · 1968 CORONA]
```

- **Elevation-first mound funnel (`V8.1`):** `pipeline/dem.py` scans GLO-30 30 m for isolated plain domes; `pipeline/worldcover.py` and `pipeline/inventory.py` strip out mapped sites, roofs, trees, water, quarries, power towers, and volcanic outcrops at 0 PU before touching Sentinel-2.
- **Itiner-e 2025 Roman roads (`pipeline/roads.py`):** Clips the open CC BY 4.0 Roman road network to Central Anatolia (`417` segments) and tags distance to the nearest ancient road plus lost-station search windows (`Scolla`, `Tracias`, `Caena`, `Salaberina`). Priority layers only rank and label; they never veto.
- **Encrypted public repo (`core/crypto.py`):** Raw coordinates never enter Git. Candidate packs and logs are encrypted with a SHA-256 keystream keyed by `COORD_SECRET`, authenticated with an HMAC-SHA256 tag, and decrypted only locally during Sunday triage. It is standard-library only and deliberately simple; it is not a vetted cipher such as AES-GCM, so treat it as "keeps coordinates out of casual view", not as bank-grade security.
- **Original V6 line scanner & byproducts (`pipeline/worker.py`):** Kept intact in the repo along with its paleochannel (`data/paleochannels.csv`) and subsurface spring (`data/subsurface_springs.csv`) outputs; the nightly line-scan schedule is paused after `S1`–`S6` proved its 10 m limit.

### 2. Local 2.5 m Mode (High-Resolution Triage & Multi-Epoch Scans)
You cannot push 5+ GB national satellite bundles or historical spy-satellite GeoTIFFs to GitHub Actions, and you don't need to. To break past the 10 m / 30 m wall locally, plug two high-resolution sources into `pipeline/gokturk.py`:

1. **Your country's open 2.5 m national satellite:** In Turkey, **GÖKTÜRK-2 L3B** (2.5 m, 4-band R/G/B/NIR, orthorectified UTM) is free via e-Devlet (`gezgin.gov.tr`). Outside Turkey, swap in your own national or regional 2–5 m archive. `pipeline/gokturk.py` handles LZMA zip caching and exact rotated KML polygon matching (so diagonal swath corners never produce false nodata matches).
2. **1968 CORONA KH-4B (~2 m):** Orthorectified GeoTIFFs from the [CAST CORONA Atlas](https://corona.cast.uark.edu/) (CC BY-SA 4.0) show the landscape before 55 years of deep ploughing, orchards, and highways.

#### Local 2.5 m quick guide

1. Download GÖKTÜRK-2 L3B scenes for your area from `gezgin.gov.tr` (the KML footprint + LZMA zip pairs) into one folder, e.g. `D:\gk2_bundle\`.
2. Optionally download 1968 CORONA GeoTIFFs for the same area from the CAST Atlas into a second folder.
3. Scan a small box (keep it to a few km² at first):
   ```bash
   python tools/local_25m_hunt.py --bundle D:\gk2_bundle --corona-dir D:\corona --bbox min_lon,min_lat,max_lon,max_lat --top 20
   ```
   It is dry-only by default (`--allow-green` adds vegetation anomalies, which in irrigated valleys are mostly orchards).
4. Review the output, or any V8 `.npz` batch, side by side with 2.5 m and 1968 imagery:
   ```bash
   python triage.py <batch.npz|local25.json> --bundle D:\gk2_bundle
   ```
   Press `h` for the 4-panel HD view (2.5 m RGB · 1968 CORONA · moisture/vegetation · DEM relief). Set `LOCAL_25M_BUNDLE` in `.env` to skip `--bundle`.

Never commit the bundle, the outputs, or anything printed with `--show-local`.

---

## Field Journal & Evidence

Every failure, bug, blind test, and pre-registered experiment is documented in [`journal/`](journal/week01_calibration.md):

- **[Audit Summary](docs/results/AUDIT_SUMMARY.md):** One page with every result so far and its denominator: Track A, the pre-registered experiments, the three-province sweep, and the triage counts.
- **[Week 1 — The "125m Stadium Trap" & V1 → V4 Calibration](journal/week01_calibration.md):** First 96 km² Niğde sweep, why V1 returned 0 hits, and how `run_log.csv` exposed a 70 m RGB dilation blanket vetoing 67 of 70 windows.
- **[Week 1 (Part II) — The Humbling Benchmark & Scientific Pivot](journal/week01_part2_scientific_pivot.md):** TESS-style Injection-Recovery benchmark (`benchmarks/injection_recovery.py`) catching V5 collapsing from `100%` to `0–12%` on realistic consolidated farmland, plus the Central Anatolian literature review.
- **[Week 1 (Part IV) — Decision Log](journal/week01_part4_decision_log.md) (Turkish) & [Results Ledger (`S1`–`S7`)](journal/research/results_ledger.md) (Turkish):** 32 engineering decisions, the LLM blind test (why API LLMs were dropped), out-of-region DEM overfitting checks, and all 7 pre-registered experiments.

---

## Run It Yourself

### 1. Local setup
```bash
python -m venv venv
# Windows PowerShell:
.\venv\Scripts\Activate.ps1
# macOS / Linux:
# source venv/bin/activate

pip install -r requirements.txt
```

Create a local `.env` file (gitignored) with a 16+ character `COORD_SECRET`:
```env
COORD_SECRET=your-secret-key-here
```

### 2. Run the offline test suite (114 tests, zero network calls)
```bash
PYTHONPATH=. python -m unittest discover -s tests -v
```
Any accidental network call fails the test suite. It covers coordinate encryption, corridor polyline tiling, V6 line vetos and paleochannels, V8.1 DEM/WorldCover/inventory prefilters, `S1`–`S7` experiment helpers, rotated GÖKTÜRK-2 KML polygon matching, and Itiner-e Roman road corridor annotation.

### 3. Run the Sunday triage UI
```bash
git pull
python triage.py
```
Keys: `Right` verify, `Down` reject, `Up` flag, `Left` undo, `g` Google Maps Satellite, `k` Kültür Envanteri, `c` 1968 CORONA Atlas centered directly on the candidate.

### 4. Optional GitHub Actions secrets (for cloud runs)
Under **Settings → Secrets and variables → Actions**, add `COORD_SECRET` (required), `TARGET_BBOX` or `TARGET_CORRIDORS`, and `CDSE_CLIENT_ID` / `CDSE_CLIENT_SECRET` (free OAuth client from [dataspace.copernicus.eu](https://dataspace.copernicus.eu)). `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` are optional and skipped if unset.

---

## Project Layout

```text
.
├── .github/workflows/nightly_ghost_hunt.yml   # GitHub Actions cloud worker template
├── benchmarks/
│   ├── injection_recovery.py                  # TESS-style Injection-Recovery completeness & FP/100 km² benchmark
│   ├── a3_real_sites.py                       # Positive control on known Central Anatolian sites
│   ├── v7_prototype.py                        # V7 offline multi-band blob prototype (negative result)
│   └── s1_bare_soil.py .. s7_gokturk.py       # Pre-registered experiments S1–S7
├── core/
│   ├── crypto.py                              # Stdlib SHA-256 keystream encryption + HMAC-SHA256 tag
│   ├── notifier.py                            # Optional Telegram summary ping
│   └── state.py                               # Cursor & CSV helpers
├── pipeline/
│   ├── dem.py                                 # GLO-30 30 m DEM tile cache & plain-mound dome finder (0 PU)
│   ├── worldcover.py                          # ESA WorldCover 10 m land-cover prefilter (0 PU)
│   ├── inventory.py                           # Wikidata / OSM / Vici known-site & power-tower inventory (0 PU)
│   ├── roads.py                               # Itiner-e 2025 Roman road corridors & lost-station windows
│   ├── gokturk.py                             # Local 2.5 m GÖKTÜRK-2 (rotated KML polygon) & 1968 CORONA reader
│   ├── grid.py                                # Deterministic 2x2 km box & corridor polyline slicer
│   ├── cdse.py                                # Copernicus CDSE OAuth + 5-year ORBIT median Process API
│   ├── osm.py                                 # Batched 3-mirror Overpass road/canal/settlement rasterizer
│   ├── ghost_math.py                          # High-pass detrending, persistence & hydrological byproducts
│   ├── vetos.py                               # Geometry, ephemerality, RGB visibility & Ghost Index vetos
│   └── worker.py                              # Cloud scanner worker
├── tools/
│   ├── v8_mound_hunt.py                       # V8.1 elevation-first funnel (--stage dem | full)
│   ├── aksaray_sweep.py                       # Province-wide 0-PU funnel sweep (--province)
│   ├── champions_audit.py                     # 5-year Sentinel-2 + DEM audit of finalists
│   └── local_25m_hunt.py                      # Local 2.5 m GÖKTÜRK-2 multi-date dry-only hunter
├── docs/results/AUDIT_SUMMARY.md              # Coordinate-free summary of all results so far
├── journal/                                   # Field logs, decision log, research protocol & results ledger
├── tests/                                     # 114 offline tests
├── triage.py                                  # Dark-mode Sunday keyboard reviewer
├── requirements-worker.txt                    # Lightweight CI dependencies
└── requirements.txt                           # Full local environment
```

---

## Ethics & Responsible Archaeology

This project is strictly non-invasive remote sensing and citizen science. Coordinates stay encrypted in the repository so potential sites are never exposed publicly. Any genuinely promising anomaly should be reported privately to local museum authorities or university archaeology departments (under Türkiye Law No. 2863), never excavated privately.

## Credits
- Satellite & elevation data: **ESA Copernicus Sentinel-2**, **Copernicus GLO-30 DEM**, **ESA WorldCover**, **AWS Open Data (`sentinel-cogs`)**, **CAST CORONA Atlas (CC BY-SA 4.0)**, and **GÖKTÜRK-2 L3B**.
- Ancient road network: **Itiner-e 2025** (de Soto, Pažout, Brughmans et al., *Scientific Data*, CC BY 4.0).
- Part of the code and sweeps were run with AI coding assistants (see [AI_LOG.md](AI_LOG.md)); the research questions, decisions, interpretations, and mistakes are mine.
- Author: Cemre Metin Karademir · [cemremetin.xyz](https://cemremetin.xyz) · ORCID [0009-0009-1407-9980](https://orcid.org/0009-0009-1407-9980). To cite this repo, see [`CITATION.cff`](CITATION.cff).
