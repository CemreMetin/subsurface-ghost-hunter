# Week 1 (Part II) — The Humbling Benchmark & The Scientific Pivot (Nov 29, 2026)

> **The turning point:** After our first Sunday triage ended `0/4` (all four V4 hits were O-21 highway, farm roads, and narrow drainage ditches), my first instinct was classic developer hype: *add more satellites, bolt on a CNN, let three AIs vote together!* Instead, we stopped, audited the physics, built a NASA TESS-style Injection-Recovery benchmark, and ran a 148-reference literature review on Central Anatolia. The benchmark delivered the single most valuable shock of the project: **on realistic Niğde farmland, V5 was silently killing 88–100% of real buried structures.**

---

## 1. The Idea That Actually Made Sense: Ancient Inter-Node Corridors (V5)

During Sunday #1, one thing became obvious: everyone has already excavated **Tyana's Roman pool**, **Kemerhisar**, and the famous **rock-cut churches**. Scanning a blind rectangle centered on already-famous landmarks wastes time and quota.

Instead, we shifted to **Inter-Node Corridor Hunting** (*Via Romana / Mansio* logic):
* Roman relay stations (*mansiones*), roadside villas, and Seljuk caravanserais sat at regular intervals along the corridors linking major hubs — **Tyana ↔ Konya Plain (Ereğli)**, **Niğde ↔ Aladağlar plain**, **Tyana ↔ Cilician Gates (Ulukışla)**, and **Bor/Altunhisar ↔ Aksaray caravanserai routes**.
* **V5** implemented multi-point polyline corridors (`TARGET_CORRIDORS`), automatic `3 km` exclusion around already-excavated endpoints, shared-grid deduplication, round-robin interleaving across corridors, and **OpenStreetMap (`highway` + `waterway`) vector masking** (`pipeline/osm.py`) with 17/17 offline tests passing.

---

## 2. The "More Sensors & 3 AIs" Temptation — and the Physics Reality Check

Once V5 went live, ambition spiked. Long-term, I want to expand beyond Niğde to **Aksaray, Nevşehir, Konya, Kayseri** (and eventually a separate radar pipeline for forested **Zonguldak**). My first brainstorm was:
1. Stack **Landsat 8** with Sentinel-2 to boost spatial resolution and add thermal sensing.
2. Match Sentinel-2 infrared reflectance against lab spectra for **metal, stone, clay, and soil**.
3. Train a **2D CNN (`ArchaeoNet2D`)** on 25–30 famous Anatolian sites (Tyana, Kültepe, Köşk Höyük, Acemhöyük, Göllüdağ, Çatalhöyük) and have **three separate AIs** cross-check LiDAR, maps, and imagery.

Before writing a single line of code, we ran a brutally honest physics & ML feasibility audit — and **killed almost all of the hype**:

| Tempting Idea | Reality Check Verdict | Why |
| :--- | :---: | :--- |
| **Landsat 8/9 for resolution / walls** | **Killed** | Coarser than Sentinel-2 (30 m optical, 100 m native TIR) and daytime-only (~10:30 AM) — cannot resolve buried walls or capture pre-dawn thermal inertia. |
| **Sentinel-2 for buried metal / lab clay spectra** | **Killed / Reframed** | Optical/SWIR satellites only see the top few millimeters of soil — buried metal is invisible, and Cappadocia's hydrothermally altered volcanic tuffs & red trachytes swamp raw `B11/B12` and `B04/B02` ratios. |
| **Sentinel-1 C-band "ground penetration"** | **Killed** | C-band microwave penetration is ~3 cm in typical moist/calcareous soil (not meters). Useful only for surface roughness/moisture fusion on major *höyüks* and InSAR subsidence/looting monitoring. |
| **Uncurated CNN trained on famous mounds** | **Deferred** | Classic **category error + domain shift**: Tyana has Kemerhisar village on top (`BUILT_UP`); Kültepe/Çatalhöyük/Köşk are excavated mounds (`SURFACE_VISIBLE`). In peer-reviewed deployment audits (Sobotkova et al.), uncurated CNNs with `0.87` internal F1 collapsed to **`12.8%` tile precision and `4.9%` recall** in the field. |
| **Vision LLM "3 AIs voting" filter** | **Killed** | General VLMs hallucinate on subtle crop-marks, and sending high-res Google tiles to external APIs violates licensing terms. |
| **1968 CORONA KH-4B (~2 m spy imagery)** | **Kept (Manual Triage)** | Declassified US Cold War imagery (especially **Mission 1105**, Nov 1968) shows Anatolia *before* modern highways, deep plowing, and *arazi toplulaştırma* — priceless for manually verifying our top Sunday candidates. |
| **Copernicus GLO-30 DEM (30 m)** | **Scoped Correctly** | Blind to individual walls and small tumuli (`<2 m` high), but proven for major *höyüks* (`>4 m`), hydrological depression checks, and hard `<17°` slope vetos (which lifted field precision from `27%` to `47%` in Alto Minho without losing a single true site). |

---

## 3. The Humbling Moment: V5 Injection-Recovery Benchmark

Instead of guessing whether V5 was working, we froze `pipeline/` and built a NASA TESS-style **Injection-Recovery Completeness & False-Positive Benchmark** (`benchmarks/injection_recovery.py`, 20/20 offline tests passing).

We injected rotated, 4-room buried foundations (`30–140 m`, `1–2 px` wall width, `4x` sub-pixel rendering, `0.5–1.0 px` random inter-year registration jitter, `ΔNDVI = 0.04–0.25`, active `4/5` years) across two backgrounds (`8 tiles × 8 trials/cell`):

### A. Clean Single-Field Control (`--background field`)
Measures raw detector sensitivity with field texture and noise only (`FP / 100 km² = 0.0`, chance-credit floor `0%`):

| Structure Size \ `ΔNDVI` | `0.04` | `0.08` | `0.12` | `0.18` | `0.25` |
| :---: | :---: | :---: | :---: | :---: | :---: |
| **30 m** | `0%` | `0%` | `0%` | `0%` | `0%` |
| **50 m** | `0%` | `0%` | `0%` | `12%` | `0%` |
| **70 m** | `0%` | `75%` | `38%` | `12%` | `75%` |
| **100 m** | `0%` | `75%` | `100%` | `88%` | `100%` |
| **140 m** | `0%` | `100%` | `100%` | `100%` | `100%` |

### B. Realistic Consolidated Farmland (`--background parcels`)
Rotated *arazi toplulaştırma* parcels with yearly crop rotation, an OSM-mapped dirt road, an unmapped drainage ditch, and occasional center-pivot irrigation (`FP / 100 km² = 3.1`, vetos: `CADASTRE_ALIGNED 63`, `SURFACE_VISIBLE 58`, `OSM_INFRA 3`):

![V5 Injection-Recovery Completeness on Realistic Parcels](figures/v5_injection_recovery.png)

> **The brutal verdict:** A `140 m × 140 m` Roman complex detected **100%** of the time in a clean field drops to **`0–12%`** the moment realistic Central Anatolian parcels enter the tile.

### What Actually Killed Our Buried Structures (3 Root-Cause Bugs)

Reading `pipeline/ghost_math.py` and `pipeline/vetos.py` side by side with the benchmark numbers exposed **three exact bugs**:

1. **Window-Level Veto Collateral Damage (`ghost_math.py:464` & `vetos.py`):**
   Even after `_split_infra()` and `_split_cadastral()` isolated `free_lines`, the code still built `overlay` and `rgb_visibility` from *all* `lines` in the `96×96 px` (`~750 m`) window — and `vetos.py` still killed the whole window if `cadastre_ratio > 0.70` or `infra_ratio > 0.50`. One parcel border or dirt road grazing the corner of a 750 m window wiped out an entire buried complex sitting right next to it.
2. **Sign-Flipping Crop-Rotation Boundaries (`ghost_math.py:331–335`):**
   `_persistence()` computed `max(neg, pos)`. A sharp border between two rotating wheat/fallow parcels flips sign year to year (`+3σ` one spring, `-3σ` the next). By the pigeonhole principle, out of 5 years at least 3 share the same sign (`3/5 = 0.60 >= 0.50`), so rotating modern parcel edges slipped straight through the `EPHEMERAL` gate.
3. **Cadastre Self-Suppression (the `70 m` Dip):**
   In the clean field control, recovery at `70 m` dipped from `75%` (`ΔNDVI = 0.08`) down to `12%` (`ΔNDVI = 0.18`). When a strong subsurface structure sat near the tile center with no parcels around it, its own walls spanned 4 cells of the `3×3` grid in `_cadastre_angles()`, convincing V5 that the Roman building itself was a modern cadastral grid.

The benchmark also established our true **physical resolution floor**: `30–50 m` structures sit at `0%` even in a clean field (`minLineLength = 8 px ≈ 62 m` at `7.8 m/px`), placing Sentinel-2's realistic enclosed-structure floor at **`~70–100 m`**.

---

## 4. Literature Synthesis: Central Anatolian Prospection (148 References)

In parallel with the benchmark, we synthesized peer-reviewed open-data archaeology studies across Central Anatolia (Konya Plain, Aksaray, Niğde/Tyana/Kınık Höyük, Cappadocia, Kayseri/Kültepe) and semi-arid Mediterranean/Near Eastern analogues. Beyond confirming every single call in Section 2, the review uncovered a **huge operational bug** hiding in `pipeline/cdse.py`:

* **The July Harvest Stubble Trap (Phenology Fix):**
  Central Anatolian rainfed winter wheat peaks in moisture-stress crop-mark sensitivity during booting, heading, anthesis, and early grain filling — **late April through mid-June**. By early July, wheat is already senesced or harvested stubble. Because V5 requested `May 10 – Jul 10` with `leastCC` mosaicking, cloudless early-July scenes could silently beat slightly cloudier May/June crop-mark scenes! Tightening the spring window to **`Apr 25 – Jun 20`** fixes this in one line.
* **Proven Multi-Season & Multi-Band Upgrades for Later Sprints:**
  * **Bare-soil windows (`NDVI < 0.20`):** Two proven Anatolian plowing windows — **March–April** (spring *nadas* plowing) and **mid-September – mid-November** (autumn tillage).
  * **Tasseled Cap Transformation (TCT — Brightness & Greenness):** Fixed sensor-specific axes outperform 2-band vegetation ratios across multi-year Mediterranean stacks.
  * **Target Realism:** At `10 m` native GSD, Sentinel-2 reliably detects large architectural complexes / Roman forts (`≥ 70–100 m`), wide *Via Romana* corridors (`≥ 15 m` roadbed + ditches), palaeochannels/canals, and plowed-down mudbrick *höyüks* (`> 1–5 ha`, where Orengo et al. 2020 hit `100%` holdout recall).
* **Pre-Reporting Protocol & Turkish Law No. 2863:**
  Adopted the **Tapete et al. (2021) 1–5 Archaeological Reliability Scale**: any high-priority candidate must be cross-checked across 4 independent open sources (`Sentinel-2 multi-year` + `VHR Google Earth time slider` + `1968 CORONA KH-4B` + `Copernicus GLO-30 DEM`), and only **Reliability 4–5** candidates warrant a confidential GeoJSON dossier delivered privately to museum authorities or permitted university survey teams — strictly zero unauthorized ground walking, digging, or public coordinate disclosure.

---

## 5. V6 Shipped & Live Niğde Reality Check (`ca413d3`)

Before shipping V6, a code-level audit caught an even subtler coupling: `mosaickingOrder: "leastCC"` inside a 60-day Anatolian spring window (where nearly every day is cloud-free) picks an **arbitrary date** each year (e.g., lush green May 12 one year vs. harvested golden July 8 the next), flipping crop-mark signs purely from phenology mismatch.

So **V6 (`ca413d3`, 22/22 offline tests passing)** rebuilt the stack end-to-end and tested it directly against **8 real Niğde farmland tiles** via CDSE:

1. **Phenology-Locked `ORBIT` Median Composite (`pipeline/cdse.py`):** Replaced single-scene `leastCC` with server-side `mosaicking: "ORBIT"` pixel-wise median across all clear passes (`100%` valid pixels across all 5 years, zero random-date jumps). Tightened the spring window to `05-05 .. 06-20` (cutting July stubble) and lowered nightly `batch_tiles` from `8` to `6`.
2. **Quota Check (`10,000 PU/month` free tier):** Live CDSE headers (`x-processingunits-spent`) showed the 61-day `ORBIT` window burned **`~52.6 PU/tile`** (`~12,600 PU/month` at 8 tiles/night — would have exhausted the free quota!). Trimming to `05-05 .. 06-20` + 6 tiles/night cut cost to **`~31.8 PU/tile` (`~5,700 PU/month`)**, safely inside the free tier.
3. **Fixing a Hidden Real-World `BUILT_UP` Bug:** On real dry Niğde tiles (median `NDVI ≤ 0.17`), **26–46% of rural farmland** triggered `NDBI > 0.08` (`63%` of bare dry soil!). V6 dropped `NDBI > 0.08` completely and added OpenStreetMap `building` + `landuse=residential|industrial|commercial` polygon masking in the same Overpass request.
4. **Overpass Resilience:** Added 3-mirror fallback (`overpass-api.de`, `overpass.kumi.systems`, `lz4.overpass-api.de`) and switched nightly batches from 8 separate requests to **1 batched Overpass query** per run.
5. **Sign-Pure Net Persistence (`|pos - neg|`), Length-Filtered Cadastre (`>= 24 px`), & Segment-Level Vetos (`ghost_math.py`):** Replaced window-ratio vetos with per-segment filtering (`OSM_INFRA`, `BUILT_UP`, `SURFACE_VISIBLE`, `CADASTRE_ALIGNED`, plus side-lobe echo removal) and removed the `±4 px` cadastre corridor.

### Live Niğde Benchmark Result (8 Real Tiles, `05-05 .. 06-20`)

* **False Positives (Upper Bound):** `FP / 100 km² = 9.4` (down from `12.5` on the old window; only 3 untouched candidates across 8 real tiles, not yet triaged).
* **Veto Distribution:** `SURFACE_VISIBLE 80`, `EPHEMERAL 36`, `OSM_INFRA 7`, chance floor `0%`.

![V6 Live Niğde Injection-Recovery Completeness](figures/v6_injection_recovery_live.png)

### The Hard, Honest Takeaway — and Why V7 Needs a Paradigm Shift

V6 solved our **infrastructure, quota, phenology-locking, OSM settlement, and false-positive** problems cleanly. Yet `v6_injection_recovery_live.png` refuses to let us fool ourselves: **on real fragmented Central Anatolian farmland, Hough-line detection over a global Gaussian high-pass still hits a hard `0–12%` ceiling** (`12–38%` on the drier `05-10..07-10` window).

Running four systematic ablations on both synthetic and real Niğde tiles proved *why*:
* Shrinking the Gaussian `sigma` (`9 → 4 px`) raised synthetic parcel recovery (`140 m` at `0.18`: `8% → 42%`; at `0.25`: `42% → 62%`), but destroyed sensitivity on weak clean-field structures (`79% → 8%`).
* Shrinking the RGB edge mask (`±4 px → ±2 px → ±0 px`) **more than doubled false positives (`12.5 → 28.1 / 100 km²`)** without rescuing recovery — because in green Anatolian farmland, most sharp straight edges in the persistence map genuinely *are* visible parcel borders and farm tracks.
* **The structural bottleneck is the detector paradigm itself:** a global Gaussian high-pass blurs across rotating parcel boundaries, and `Canny + HoughLinesP` tries to match thin CAD-style lines in a landscape dominated by rectilinear farm parcels.

That sets a crystal-clear agenda for **Sprint B / V7**:
1. **Build A3 (Real Positive-Control Sites)** to calibrate the phenology window (`05-05..06-20` vs `05-10..07-10`) on genuine Anatolian ground truth instead of synthetic walls alone.
2. **Test a Post-Hough / Parcel-Aware Paradigm:** either **parcel-interior (edge-preserving) detrending** so rotating field steps never bleed onto buried walls, or **multi-band Tasseled Cap (TCT Brightness/Greenness) & blob/morphology anomaly detection** — the exact family of methods proven in peer-reviewed semi-arid Sentinel-2 archaeology.

