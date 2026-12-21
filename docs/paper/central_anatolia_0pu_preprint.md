# Zero-Cost Open-Data Screening and Disturbance Monitoring of Central Anatolian Mounds: Negative Optical Results, a Three-Province Elevation Funnel, and a Law No. 2863 Privacy Architecture

**Author:** Cemre Metin Karademir (ORCID: [0009-0009-1407-9980](https://orcid.org/0009-0009-1407-9980))  
**Repository:** [github.com/CemreMetin/subsurface-ghost-hunter](https://github.com/CemreMetin/subsurface-ghost-hunter)  
**Version:** Working Technical Preprint v0.3 (December 2026)  
**License:** MIT (code); CC-BY-4.0 (manuscript)

---

## Abstract

Satellite remote sensing is widely promoted as a low-cost method for detecting undocumented archaeological sites and monitoring heritage damage, yet published workflows seldom report pre-registered negative results, fixed-budget recall, or operational safeguards against looting. We present a zero-cost, open-data screening and heritage-monitoring pipeline evaluated across three Central Anatolian provinces—Niğde (30 cells), Aksaray (20 cells), and Nevşehir (16 cells)—under Türkiye's Cultural and Natural Heritage Protection Law No. 2863. Every candidate method was tested against pre-registered decision rules written prior to live execution, with strict architectural separation between public methodology and private coordinate storage.

Across nine pre-registered experiments (`S1`–`S7`, `L1`, and out-of-region DEM transfer), standalone optical detection failed at operational candidate budgets. Multi-year 10 m Sentinel-2 crop- and soil-mark screening recovered `0/6` buried control sites at matched false-alarm density (`6.25 / 100 km²`), single-date 2.5 m GÖKTÜRK-2 scoring performed near chance (`AUC 0.46–0.53`), and multi-date 2.5 m local scanning achieved only `1/11` (`9%`) rural recall within budget. In contrast, a 0-processing-unit (0-PU) elevation-first funnel—combining Copernicus GLO-30 30 m DEM dome detection, ESA WorldCover 10 m land-cover masking, fail-closed open inventory checks, free AWS Sentinel-2 L2A multi-year audits, and manual 2.5 m GÖKTÜRK-2 / 1968 CORONA triage—recovered `15–44%` of named plain mounds and blindly surfaced three genuine mounds absent from open digital inventories (**Çiller Höyük**, **Varavan Höyük**, and **Kızılözhöyüğü**), while yielding **zero** confirmed new archaeological sites to date. Finally, a pre-registered 15-site surface-change backtest (`4` dated surface-change events—three official excavation or protective-shelter works and one localized pit—plus `11` unchanged controls) for known-mound monitoring (`Class C`) produced `0/10` false alarms on scored controls (`max |z| = 2.07`) using an 8-sector ring median, but recalled only `1/4` positives at `|z| = 3.0`. This negative result indicates that 10 m Sentinel-2 spatial medians are insensitive to localized `10–25 m` trenches on large mounds, and motivates splitting heritage watch into automated whole-mound monitoring (`C-S2`, `>= 30–40 m`) and manual sub-3 m visual verification (`C-VIS`).

**Keywords:** Central Anatolia, archaeological remote sensing, negative results, Copernicus GLO-30 DEM, Sentinel-2, GÖKTÜRK-2, CORONA, heritage monitoring, Law No. 2863.

---

## 1. Introduction

Central Anatolia's alluvial basins—spanning Niğde, Aksaray, and Nevşehir—preserve hundreds of multi-period settlement mounds (*höyük*) dating from the Neolithic through the Iron Age and Classical periods. Many mounds remain unexcavated, dispersed across printed regional survey volumes (*Araştırma Sonuçları Toplantısı*, TAY archives), or exposed to agricultural levelling, infrastructure encroachment, and illicit excavation. Under Türkiye's **Law No. 2863 on the Protection of Cultural and Natural Property**, unauthorized field intervention is illegal and publishing raw coordinates of unverified or unprotected archaeological anomalies creates a direct looting risk.

Open satellite archives—Copernicus Sentinel-2, Copernicus GLO-30 DEM, ESA WorldCover, declassified 1968 CORONA KH-4B imagery, and national 2.5 m GÖKTÜRK-2 L3B scenes—allow independent researchers to conduct desk-based screening at zero data cost. In practice, however, two recurring problems undermine small-team remote-sensing studies:

1. **Missing denominators and post-hoc tuning:** Presenting selected true positives without stating total area scanned, false-positive density per `100 km²`, or blind recall under a fixed candidate budget produces fragile pipelines. Field validation of a convolutional-network burial-mound detector in Bulgaria, for example, found that tile-level false negative rates of 95–96% and false positive rates of 87–95% had been hidden behind favorable self-reported accuracy (Sobotkova et al., 2024).
2. **Coordinate exposure:** Publishing unredacted cutouts, interactive web maps, or open candidate tables exposes vulnerable sites before regional museum directorates or licensed university survey teams can inspect them.

This technical preprint documents the methods, pre-registered negative results, three-province elevation sweep, and known-mound disturbance backtest of **Subsurface Ghost Hunter**—a volunteer, non-invasive, zero-cost remote-sensing pipeline built to deliver private technical summaries to authorized Turkish museum directorates and university survey teams.

---

## 2. Study Area and Open Data Sources

The study spans three contiguous Central Anatolian provinces chosen to test both flat-basin performance and geomorphological domain shift:

- **Niğde (30 grid cells):** Flat alluvial basins (Bor–Altunhisar plain) framed by the Hasandağı and Melendiz volcanic massifs and Taurus foothills.
- **Aksaray (20 grid cells, ~7,659 km²):** Broad semi-arid plains extending toward Tuz Gölü, characterized by large mechanized parcels and salt-affected playa margins.
- **Nevşehir (16 grid cells):** Dissected Cappadocian volcanic tuff plateaus and narrow Kızılırmak alluvial corridors, providing an explicit terrain domain-shift test for flat-plain mound detectors.

All primary data layers are free and publicly reproducible:

| Layer | Spatial Resolution | Role in Pipeline | Cost / Access |
| :--- | :---: | :--- | :--- |
| Copernicus GLO-30 DEM | 30 m | Plain-mound dome detection, cross-section & summit snapping | 0 PU (AWS Open Data) |
| ESA WorldCover 2021 v200 | 10 m | Pre-detection land-cover veto (built-up, water, tree cover) | 0 PU (public GeoTIFF) |
| Sentinel-2 L2A (Earth Search COGs) | 10–20 m | 5-year August–September spectral audit & Class `C-S2` watch | 0 PU (AWS STAC) |
| GÖKTÜRK-2 L3B (R/G/B/NIR) | 2.5 m | Manual HD visual triage (`C-VIS` & candidate verification) | Free national portal (Gezgin) |
| 1968 CORONA KH-4B (Mission 1105) | ~2 m | Pre-modern baseline (eliminating post-1968 barns, roads, roofs) | Free (USGS / CAST Atlas) |
| Open Inventories (Wikidata, OSM, Vici) | Point / Poly | Automated known-site cross-check (fail-closed) | Free APIs (Vici returned HTTP errors in the December 2026 builds and contributed no records) |
| Itiner-e (2025) Roman Roads | Vector | Non-vetoing historical corridor proximity metadata | Open dataset |

### 2.1 Radiometric Audit: Sentinel-2 BOA Offset Double-Subtraction
Copernicus Sentinel-2 L2A products processed under Processing Baseline `>= 04.00` (post-January 2022) store surface reflectance with a `+1000` digital-number (DN) offset (`-0.1` reflectance). In the AWS Earth Search STAC catalog, items flagged `earthsearch:boa_offset_applied = true` have already had the `-1000` DN removed from the Cloud-Optimized GeoTIFF (COG) pixels, yet their `raster:bands` metadata still advertises `offset = -0.1`. During internal code audit, we detected and fixed a double-subtraction bug across all shared readers (`pipeline/spectral.py: band_scale_offset`), returning `offset = 0.0` whenever `earthsearch:boa_offset_applied` is true. All post-fix pipeline thresholds (`BRIGHT_MAX = 0.21`) and offline tests operate on single-corrected surface reflectance.

---

## 3. Privacy-Preserving Architecture and A/B/C/R Protocol

To maintain strict compliance with Law No. 2863 while keeping all scientific methods open and auditable, the system enforces a hard repository boundary:

```mermaid
flowchart LR
    subgraph PUBLIC["Public Repository (MIT / CC-BY-4.0)"]
        A["Pipeline Code & 139 Offline Tests"]
        B["Pre-Registered Benchmarks (S1-S7, L1, C)"]
        C["Anonymized Province Summaries & Preprint"]
    end

    subgraph CLOUD["0-PU GitHub Actions Runner (Daily 03:17 UTC)"]
        D["GLO-30 DEM + WorldCover 10 m"] --> E["Fail-Closed OSM / Wikidata Check"]
        E --> F["5-Yr AWS Sentinel-2 L2A Audit"]
        F --> G["Public Log: Coordinate-Free [OZET] Only"]
    end

    subgraph PRIVATE["Private Data Repository (Law No. 2863)"]
        H["coverage_grid.json & state.json"]
        I["candidates.json (Encrypted Coords) & PNGs"]
        J["known_mounds.json & Heritage Watch"]
    end

    subgraph TRIAGE["Manual Verification & Institutional Routing"]
        K["2.5 m GOKTURK-2 + 1968 CORONA + HGM Atlas"]
        L["Class C/B/A Private 1-Page Dossier -> Museum / Survey Director"]
        M["Class R Logged -> False-Positive Taxonomy"]
    end

    A --> D
    F --> I
    F --> H
    I --> K
    J --> K
    K --> L
    K --> M
```

Key operational safeguards:
- **Zero public coordinates:** Public GitHub Actions logs emit only `[OZET]` count lines; Telegram alerts carry only a truncated hash ID, province code, and score—never latitude/longitude, map links, or bounding boxes.
- **Fail-closed external gates:** If an Overpass or Wikidata query fails (e.g., HTTP 502/504) or a Sentinel-2 COG read fails, the grid cell is deferred to the tail of the queue rather than marked `DONE` or silently treated as `UNLISTED`.
- **Strict OSM non-addition rule:** Known sites missing from open digital inventories (`Class B1`) are never added to public OpenStreetMap, preventing the creation of an open looting map.

Every reviewed location is classified under our **A / B / C / R Protocol** (`docs/ABCR_PROTOCOL.md`):
- **Class `C` (Primary — Threat / Damage Watch):** Known or HGM-named mounds showing recent disturbance, split into automated whole-mound monitoring (`C-S2`, `>= 30–40 m`) and manual pit verification (`C-VIS`, `10–25 m`), scored with EAMENA damage severity (Bewley et al., 2016).
- **Class `B` (Inventory Gap / Shifted Pin):** Mounds present on official HGM topographic maps or published surveys but absent (`B1`) or offset by `> 500 m` (`B2`) in digital inventories.
- **Class `A` (Unlisted Anomaly):** Candidate anomalies absent from HGM, Kültür Envanteri, OSM, and Wikidata, routed privately to licensed regional university survey directors.
- **Class `R` (Rejected):** Natural outcrops, modern structures, agricultural artifacts, or shoreline landforms, retained with reason codes.

---

## 4. Methodology

### 4.1 0-PU Elevation-First Mound Funnel (`pipeline/dem.py`, `pipeline/cloud_mound_hunter.py`)

For each grid cell, Copernicus GLO-30 elevation tiles (30 m, geographic `EPSG:4326`) are loaded with an `800 m` context buffer. Before peak search, pixels classified as built-up or permanent water in ESA WorldCover 2021 (10 m, resampled to the DEM grid) are masked out (`exclude`). Local elevation maxima within a circular core disc (`r <= 120 m`) are compared against a surrounding plain annulus (`240 m <= r <= 480 m`).

Let $z(x, y)$ denote elevation, $z_{\text{plain}} = \text{median}(z_{\text{ring}})$, and $\Delta z = z - z_{\text{plain}}$. A peak passes the plain-dome detector if:
1. **Prominence & flatness:** $2.5\,\text{m} \le \Delta z_{\text{peak}} \le 25.0\,\text{m}$, exact ring standard deviation $\sigma_{\text{ring}} \le 2.0\,\text{m}$ (prefiltered at $3.0\,\text{m}$ via annular-kernel convolution), and local slope $\le 17^\circ$.
2. **Dome geometry:** Within $r \le 300\,\text{m}$, the 8-connected component $D$ satisfying $\Delta z \ge \max(1.5\,\text{m},\; 0.35\,\Delta z_{\text{peak}})$ must contain at least `6` DEM pixels (`min_dome_px = 6`), eliminating single-pixel TanDEM-X radar spikes such as high-voltage pylons. Computing the covariance matrix of metric coordinates $(x_i \cdot \Delta x,\; y_i \cdot \Delta y)$ for pixels in $D$ (correcting for $\cos(\phi)$ longitudinal foreshortening at $\sim 38^\circ\text{N}$), the eigenvalue elongation ratio must satisfy:
   $$E = \sqrt{\frac{\lambda_1}{\max(\lambda_0, 10^{-9})}} \le 2.5$$
   and the core fill ratio $\text{median}(\Delta z_{r \le 120\,\text{m}}) / \Delta z_{\text{peak}} \ge 0.08$.
3. **Land-cover & inventory vetoes (fail-closed):** Within the core, ESA WorldCover fractions must satisfy `built <= 0.15`, `tree <= 0.20`, and `water <= 0.25`. Candidates within `450 m` of any Wikidata, OSM (including Turkish `Höyük / Höyüğü / Hüyük` peak regex), or Vici record are tagged as known; cells with incomplete API responses are deferred (`INVENTORY_INCOMPLETE`).
4. **5-Year AWS Sentinel-2 L2A dry-core screen:** For each surviving unlisted dome, August–September cloud-free scenes across 5 years (`2021–2025`) are read directly from public AWS COGs (`0 PU`). Core-versus-ring spectral contrast is computed using a robust MAD-normalized z-score resistant to adjacent-parcel outliers (`pipeline/spectral.py`):
   $$z_{\text{ring}}(I) = \frac{\text{median}(I_{\text{core}}) - \text{median}(I_{\text{ring}})}{1.4826 \cdot \text{MAD}(I_{\text{ring}})}$$
   where $I \in \{\text{BSI}, \text{NDMI}, \text{VIS}, \text{TCB}, \text{TCW}\}$ (Shi & Xu, 2019). Dry persistence counts a year as dry when core `NDMI < -0.3` and `BSI > 0.3`. Finalists must pass dry-core strength (`dry >= 0.45`), DEM radial isolation (`iso >= 0.70`), surface brightness (`bright <= 0.21`), non-volcanic Tasseled Cap screening, and multi-year dry persistence (`>= 3/5` years in cloud mode).

| Stage | Module | Key Parameters | Purpose |
| :--- | :--- | :--- | :--- |
| DEM Dome Finder | `pipeline/dem.py` | `h ∈ [2.5, 25.0] m`, `σ_ring <= 2.0 m`, `slope <= 17°`, `dome_px >= 6`, `E <= 2.5` | Isolate compact plain mounds; reject mountains, pylons, canals |
| Land-Cover Gate | `pipeline/worldcover.py` | `built <= 0.15`, `tree <= 0.20`, `water <= 0.25` (fail-closed) | Remove unmapped villages, OIZ roofs, groves, reservoirs |
| Inventory Cross-Check | `pipeline/inventory.py` | `radius = 450 m` (Wikidata + OSM + Vici; fail-closed) | Separate known sites from unlisted candidates |
| 5-Yr S2 Audit | `pipeline/cloud_mound_hunter.py` | Aug–Sep `2021–2025`, `dry >= 0.45`, `iso >= 0.70`, `bright <= 0.21`, `>= 3/5 yr` | Screen dry anthrosol domes at `0 PU` |
| Class `C-S2` Watch | `pipeline/heritage_watch.py` | Summit snap `<= 300 m`, `FWHM ∈ [60, 200] m`, 8-sector ring `[1.5, 3.0]×FWHM`, `|z| >= 3.0` (`>= 2` dates) | Detect whole-mound disturbance against self-baseline |

### 4.2 Class `C-S2` Known-Mound Disturbance Detector (`pipeline/heritage_watch.py`)

For each registered mound in the private `known_mounds.json`, the detector first snaps the catalog pin to the most prominent GLO-30 local summit (`h >= 2.5 m`) within `300 m` and estimates the mound full-width at half-maximum ($\text{FWHM}$, clamped to `[60, 200] m`). Pins with no summit `>= 2.5 m` within `300 m` are not scored and are flagged as `B2_CANDIDATE` (shifted pin or low mound below the GLO-30 floor).

For each valid August–September Sentinel-2 scene (masking SCL classes `{0, 1, 3, 8, 9, 10, 11}`, while explicitly keeping class `7` so freshly turned bright earth is preserved), the detector defines a core disc ($r \le \text{FWHM}/2$) and a surrounding reference annulus ($1.5\,\text{FWHM} \le r \le 3.0\,\text{FWHM}$) partitioned into `8` equal angular sectors. Requiring `>= 70%` valid core pixels and `>= 5` valid sectors, scene contrast for $I \in \{\text{BSI}, \text{NDVI}\}$ is:
$$\Delta I_s = \text{median}(I_{\text{core}}) - \text{median}_{k \in \text{valid sectors}}\!\big(\text{median}(I_{\text{sector } k})\big)$$
Using the median of angular sector medians prevents a single irrigated or ploughed parcel on one side of a mound from biasing the reference level. Year-$t$ scenes are standardized against the site's own 5-year baseline ($t-1 \dots t-5$, requiring `>= 3` prior years) with a dispersion floor $\sigma_{\text{floor}} = 0.02$. An alert requires $|z| \ge 3.0$ on at least `2` distinct acquisition dates.

The values above are the production defaults of `pipeline/cloud_mound_hunter.py`. The Aksaray sweep (`tools/aksaray_sweep.py`) ran the dome finder with `h >= 3.0 m` and `σ_ring <= 3.0 m`, and the early Niğde benchmarks (`S1`–`S3`) used `h >= 3.5 m`, `σ_ring <= 3.0 m`, and slope `<= 18.5°`. Province-level counts in Section 6 therefore come from slightly looser or stricter settings than the table, and the Niğde and Nevşehir sweep settings were not re-checked against code for this version.

---

## 5. Pre-Registered Experiments and Negative Results

Every candidate method was evaluated against fixed decision rules recorded before live execution (`journal/research/results_ledger.md` and `docs/results/AUDIT_SUMMARY.md`).

### 5.1 Track A: The 10 m Optical Crop- and Soil-Mark Ceiling (V1–V7)
Initial nightly CDSE line scanning (`V1`–`V6`, `53` tiles / `212 km²` scanned; `29` tiles in `run_log.csv`) produced `92` paleochannel segments and `335` persistent moisture anomalies as hydrological byproducts, but `0` confirmed archaeological sites (`4/4` triaged V4 hits were modern roads or drainage ditches). Synthetic injection-recovery benchmarks on real consolidated Niğde farmland (`journal/figures/v5_injection_recovery.png`, `journal/figures/v6_injection_recovery_live.png`) exposed a `0–12%` recovery ceiling for Hough-based line detection caused by crop-rotation edge sign flips and parcel-boundary vetoes.

Testing a 10-site published Central Anatolian positive-control dataset (`A3`, 12 raw Sentinel-2 bands × 3 seasons) against 8 random Niğde farmland null tiles (`A2`) established three constraints:
1. Seven bands outperformed twelve bands while cutting processing-unit cost by `~45%`.
2. Late spring (`06-08..07-12`) and dry autumn outperformed early spring (`4 vs 4 vs 1` site detections).
3. At a matched false-positive density of `6.25 / 100 km²`, optical-only anomaly detection (`V7-dry`) reached `6/30` site-season recall overall but **`0/6` on buried/flat sites**, while random irrigated or unploughed farmland parcels routinely reached `|robust z| = 1.35–1.73` across `5/5` years. Track A was formally paused on November 30, 2026.

### 5.2 Summary of Pre-Registered Benchmarks (`S1`–`S7`, `L1`)

| Experiment | Hypothesis Tested | Denominator | Measured Result | Verdict |
| :--- | :--- | :--- | :--- | :---: |
| Out-of-region DEM | Does a looser Niğde-tuned DEM threshold improve outside recall? | 18 cells, 27 named mounds | Recall `11/27 → 12/27` (+3.7 pp), candidates `+23%` | **RED** |
| `S1` Bare-soil composite | Does a bare-soil S2 composite separate unexcavated mounds? | 25 mounds vs 71 background | Aug–Sep all-scene median best (`AUC 0.745`); bare-soil worse in every window | **PASS** (Aug–Sep all-scene) |
| `S2` Spectral + DEM gen. | Does combined generation beat DEM alone at fixed budget? | 5 cells (`3,353 km²`), 15 mounds | At `2 cand / 100 km²`: DEM `5`, combined `3`, spectral `0` | **RED** |
| `S3` Spectral re-ranking | Does spectral scoring improve DEM candidate ranks? | 7 areas, 5 known mounds | Recall `4 → 5` (rule needed `+2`), median rank worse | **INCONCLUSIVE** |
| `S4` FABDEM vs GLO-30 | Does bare-earth FABDEM outperform GLO-30? | 18 cells, 19 named mounds | Recall `8 → 5`, candidates `-71%` | **RED** |
| `S5` Slope-removed relief | Does plain-edge slope removal recover more mounds? | 18 cells, 19 named mounds | Recall `8 → 8`, candidates `+68%` | **RED** |
| `S6` GLO-30 ∩ FABDEM | Does intersecting both DEMs help at fixed budget? | 18 cells, 19 named mounds | Recall at budget `7 → 5` | **RED** |
| `S7` 2.5 m single-date | Does single-date GÖKTÜRK-2 scoring separate known sites? | 8 sites vs 24 background | `AUC 0.46–0.53` (chance level)¹ | **RED** (auto-scorer) |
| `L1` 2.5 m multi-date | Does local multi-epoch 2.5 m scan find rural sites blind? | 11 rural known sites in budget | `1/11` (`9%`, rule `>= 50%`); raw density `48.4 / 100 km²` | **RED** (generator); **GREEN** (triage) |

¹ *Caveat:* `S7` originally contained a cloud-metadata unit bug (`0.15` fraction vs percent), omitting three clean scenes; `S7` was not re-run after the fix.

---

## 6. Three-Province 0-PU Elevation Sweep and Blind Positive Controls

Applying the 0-PU DEM-first funnel across Niğde, Aksaray, and Nevşehir yielded auditable province-level denominators without spending commercial or CDSE processing quotas:

| Province | Cells | Clean Rural Mounds | Finalists (S2/DEM) | Named Plain-Mound Recall | Blind Positive Controls | Confirmed New Sites |
| :--- | :---: | :---: | :---: | :---: | :--- | :---: |
| **Niğde** (Phase 1: 10 zones, `4,987 km²`) | 10 zones | 170 DEM → 83 S2 | 9 passed (`0.18 FP/100 km²`) | `4/9` (`44%`) | *Yazıhöyük, Limnae, Tyana aqueduct, Kınık, Karahüyük, Aşlama* (unmasked check) | 0 |
| **Niğde** (Remaining 21 cells, complete `30/30`) | 21 | 82 | 13 (4 audited 5-yr) | — | **Çiller Höyük** (`#1/82` blind; in TAY, absent from OSM/Wikidata/KE) | 0 |
| **Aksaray** (Complete `20/20`, `7,659 km²`) | 20 | 833 | 200 → 181 fail-closed | `12/79` (`~15%`) | **Varavan Höyük** (blind); *Çağlak Höyük* (inventory leak, not blind) | 0 |
| **Nevşehir** (Complete `16/16`) | 16 | 177 | 54 (20 audited 5-yr) | Near-zero (tuff terrain shift) | **Kızılözhöyüğü** (on HGM Atlas, 0 pins in OSM/Wikidata/KE) | 0 |

![Pre-registered recall across optical vs. DEM-first methods and three-province 0-PU funnel attrition](figures/fig1_benchmark_summary.png)
*Figure 1. (A) Measured recall across pre-registered optical generators (`V7-dry`, `S2`, `L1`) versus Copernicus GLO-30 DEM-first screening at fixed operational budgets, showing the collapse of standalone optical generation. (B) Three-province 0-PU elevation funnel attrition across Niğde (remaining 21 cells), Aksaray (`20/20`), and Nevşehir (`16/16`), yielding three blind positive controls absent from open digital inventories and zero confirmed new discoveries.*

### 6.1 Geomorphological Domain Shift in Nevşehir
In Nevşehir, almost none of the province's recorded archaeological sites passed the flat-plain relief filter (`max_plain_sd_m = 2.0 m`). Rather than representing an algorithmic bug, this result delineates a hard **geomorphological domain boundary**: plain-dome detectors are valid strictly on flat alluvial basins and must explicitly classify dissected volcanic tuff plateaus and mountain zones as out of scope. Even within that constrained domain, the funnel blindly surfaced **Kızılözhöyüğü** (`10.5 m` conical dome on the Kızılırmak alluvial corridor, zero pins in OSM, Wikidata, or online Kültür Envanteri, verified on the official HGM topographic atlas).

### 6.2 False-Positive Taxonomy and Peer-Review Self-Correction
Pooled visual triage across all three provinces (`62` unique rejections across `local25`, DEM, and Track A) established five recurring false-positive classes on the Central Anatolian steppe:

1. **Modern rural structures** (barns, sheepfolds, OIZ warehouses)—most reliably rejected by absence on 1968 CORONA KH-4B imagery.
2. **Dark volcanic basalt and tuff outcrops**—identifiable via low visible brightness and characteristic Tasseled Cap inversions (core-versus-ring `TCB z < -1.5` with `TCW z > +0.5`, or `VIS z < -1.5`).
3. **Unploughed pasture (*mera*) and upland grazing plots**—which remain brighter and drier than irrigated neighboring fields in `5/5` years, demonstrating that 5-year dry persistence alone does not distinguish tells from unploughed steppe.
4. **Irrigation canal embankments and karst ridges**—largely suppressed by elongation (`E <= 2.5`) and radial isolation filters, though borderline ridges (`E ≈ 2.49`) still require visual rejection.
5. **Playa and wetland shoreline promontories with salt-crust rims**—illustrated during internal peer review of a playa-margin landform (`+4.2 m`), where diagonal cross-sections (`108 × 160 m`, circularity `0.27`), a `+1 m` contour connection to the northern terrace, and post-offset reflectance (`0.22 > 0.21`) correctly downgraded the feature to a probable natural shoreline promontory rather than an isolated mound.

---

## 7. Class C Heritage Disturbance Backtest (`C-S2` vs. `C-VIS`)

Protecting registered mounds from ongoing destruction offers higher immediate heritage value than generating unverified discovery candidates. We evaluated `pipeline/heritage_watch.py` (`Class C`) on a **pre-registered 0-PU backtest** (`benchmarks/heritage_watch_backtest.py`) of `15` dated Central Anatolian mounds verified on Google Earth Pro historical imagery (`2020–2025`): `4` dated surface-change events (`2021–2023`, three official excavation or protective-shelter works and one localized pit, anonymized as `Pos-1..Pos-4`) and `11` unchanged controls (`Ctrl-1..Ctrl-11`). The pre-registered pass rule required `>= 60%` recall (`>= 3/4`) and `<= 1` false positive within top `K = 5` at `|z| = 3.0`.

| Group | Sites | Summit Snapped (`>= 2.5 m`) | `B2_CANDIDATE` (Below Floor) | Score Range (`max \|z\|`) | Alerted (`\|z\| >= 3.0`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Dated Surface-Change Positives (`2021–2023`)** | 4 | 3 | 1 | `0.51 – 7.11` (`0.51, 1.52, 7.11`) | `1 / 4` (`25%`) |
| **Unchanged Controls (`2023`)** | 11 | 10 | 1 | `0.87 – 2.07` (median `1.43`) | `0 / 10` (`0%`) |

![Class C (C-S2) 15-mound pre-registered disturbance backtest scores and threshold sweep](figures/fig2_class_c_backtest.png)
*Figure 2. (A) Anonymized site-level `max(|z_BSI|, |z_NDVI|)` scores for the 13 DEM-snapped mounds in the pre-registered 15-site Central Anatolia disturbance backtest (`2` sites below the `2.5 m` GLO-30 floor routed to `B2_CANDIDATE`). (B) Threshold sweep (`|z| ∈ {2.0, 2.5, 3.0, 3.5}`): the 8-sector ring median achieves `0/10` false positives at `|z| >= 2.5`, while recall remains flat at `25%` (`1/4`), consistent with a resolution boundary between automated whole-mound watch (`C-S2`) and manual sub-3 m pit inspection (`C-VIS`), which a 15-site backtest cannot establish on its own.*

Across the threshold sweep (`|z| ∈ {2.0, 2.5, 3.0, 3.5}`), false positives dropped from `1` at `|z| = 2.0` to **`0` for all `|z| >= 2.5`**, while recall remained `1/4` (`25%`):

- **Verdict: FAIL (`1/4` recall, `0/10` false positives).**
- **Physical explanation:** The 8-sector ring median produced no false alarms among the ten scored controls (highest `|z| = 2.07`), although ten controls cannot bound the false-alarm rate tightly. Three of the four positive events were missed: a localized `10–25 m` excavation trench, a protective roof removal returning the surface to its pre-2019 baseline (predicted in our pre-registration notes), and a low-relief mound below the `2.5 m` GLO-30 summit floor. Because `C-S2` computes the spatial median over the mound core, a `10–25 m` scar covering a small fraction of a `60–200 m` crown is expected to leave the median almost unchanged. The single detection (`|z| = 7.11`) was on the smallest mound of the set (`FWHM = 60 m`, `4.2 m` high), where a pit occupies a larger share of the crown; with one detected event, this supports a scale dependence but does not establish it.
- **Operational split:** These 15 events are spent and will not be reused for tuning. Class `C` is split into two non-interchangeable tiers:
  - **`C-S2` (Automated Sentinel-2, `>= 30–40 m` whole-mound disturbance):** Backed by a compiled private target inventory (`known_mounds.json`: `128` known mounds across Aksaray `58`, Nevşehir `37`, and Niğde `33`; `115` Wikidata, `13` OSM; `114` with Kültür Envanteri IDs; `6` tagged `built_on_mound`), exposed only via manual `workflow_dispatch` (`dry_run=true` default, `no cron`) until a new, independent pre-registered backtest built strictly from whole-mound levelling, road-cut, or construction events passes.
  - **`C-VIS` (Manual `10–25 m` pit monitoring via 2.5 m GÖKTÜRK-2 & Google Earth Pro):** Illustrated by the detected positive, a mound with an intact crown in June 2020 and a large northwestern excavation pit by August 2023.

---

## 8. Discussion

Three broader lessons emerge for open-source archaeological remote sensing:

1. **Performance does not transfer across terrain, and reported accuracy needs field or inventory validation.** Our `0–12%` optical recovery ceiling on consolidated parcels and near-zero DEM recall on Cappadocian tuff are consistent with the large gap between reported and field-validated accuracy that Sobotkova et al. (2024) documented for a mound detector. Explicit geomorphological scope boundaries (`plain_sd <= 2.0 m`, `h >= 2.5 m`) and pre-registered negative benchmarks prevent wasted field verification.
2. **Reliability frameworks must be coupled with anti-looting architecture.** Standard reporting frameworks such as Tapete (2019) and EAMENA (Bewley et al., 2016) provide rigorous ways to grade remote-sensing confidence and damage severity. Under national heritage statutes such as Türkiye Law No. 2863, those scores should be paired with strict repository separation, encrypted coordinate storage, and a non-addition policy for open crowd-sourced maps.
3. **Zero-cost AWS Open Data enables long-horizon volunteer monitoring.** Early CDSE-based nightly scanning approached the `10,000 PU/month` free-tier ceiling (`~6,530 PU/month` at `43.6 PU/tile`). Migrating to AWS Open Data (`GLO-30 DEM`, `ESA WorldCover`, `Earth Search Sentinel-2 COGs`) reduced processing-unit cost to **`0 PU`**, enabling autonomous multi-province GitHub Actions sweeps (Kayseri is next in the queue after Niğde, Aksaray, and Nevşehir) with zero recurring API spend.

---

## 9. Limitations, Ethics, and Reproducibility

1. **Zero confirmed discoveries:** Every open candidate remains an unverified remote-sensing anomaly until examined on the ground by authorized archaeologists or museum specialists.
2. **Elevation floor:** Ploughed mounds below `~2.5 m` relative height or narrower than `~150 m` cannot be separated from 30 m GLO-30 DSM noise and are explicitly out of scope.
3. **Inventory incompleteness:** Absence from Wikidata, OSM, or online Kültür Envanteri does not imply absence from printed *Araştırma Sonuçları Toplantısı* volumes, TAY archives, or museum registries—as proven by **Çiller Höyük**, **Varavan Höyük**, and **Kızılözhöyüğü**.
4. **Code & data availability:** All pipeline code, benchmark harnesses, and `139` offline unit tests are publicly archived under the MIT license at [github.com/CemreMetin/subsurface-ghost-hunter](https://github.com/CemreMetin/subsurface-ghost-hunter) and run continuously in GitHub Actions without network access or private secrets. Private candidate coordinates and `known_mounds.json` remain strictly excluded under Law No. 2863 and are shared solely through closed correspondence with authorized museum directorates and licensed university survey teams.
5. **AI-assisted engineering disclosure:** Code implementation, automated test authoring, and adversarial peer review of candidate dossiers were conducted with AI coding assistants (Claude and Gemini) under direct human direction, verification, and responsibility for all scientific claims.

---

## References

- **Bewley, R., Wilson, A., Kennedy, D., Mattingly, D., Banks, R., Bishop, M., Bradbury, J., Cunliffe, E., Fradley, M., Jennings, R., Mason, R., Rayne, L., Sterry, M., Sheldrick, N., & Zerbini, A. (2016).** Endangered Archaeology in the Middle East and North Africa: Introducing the EAMENA Project. *CAA2015*, 919–932.
- **de Soto, P., Pažout, A., Brughmans, T., Bjerregaard Vahlstrup, P., et al. (2025).** Itiner-e: A high-resolution dataset of roads of the Roman Empire. *Scientific Data*, 12, 1731. https://doi.org/10.1038/s41597-025-06140-z
- **European Space Agency / Airbus (2021).** *Copernicus Global and European Digital Elevation Model (GLO-30)*. Open AWS Registry.
- **Republic of Türkiye (1983).** *Kültür ve Tabiat Varlıklarını Koruma Kanunu* (Law No. 2863 on the Protection of Cultural and Natural Property).
- **Shi, T., & Xu, H. (2019).** Derivation of Tasseled Cap Transformation Coefficients for Sentinel-2 MSI At-Sensor Reflectance Data. *IEEE Journal of Selected Topics in Applied Earth Observations and Remote Sensing*, 12(10), 4038–4048.
- **Sobotkova, A., Kristensen-McLachlan, R. D., Mallon, O., & Ross, S. A. (2024).** Validating predictions of burial mounds with field data: the promise and reality of machine learning. *Journal of Documentation*, 80. https://doi.org/10.1108/JD-05-2022-0096
- **Tapete, D. (2019).** Earth Observation, Remote Sensing, and Geoscientific Ground Investigations for Archaeological and Heritage Research (editorial). *Geosciences*, 9(4), 161. https://doi.org/10.3390/geosciences9040161
- **Zanaga, D., Van De Kerchove, R., Daems, D., De Keersmaecker, W., Brockmann, C., Kirches, G., Wevers, J., Cartus, O., Santoro, M., Fritz, S., Lesiv, M., Herold, M., Tsendbazar, N. E., Xu, P., Ramoino, F., & Arino, O. (2022).** *ESA WorldCover 10 m 2021 v200*. Zenodo.

---

## Citation (BibTeX)

```bibtex
@misc{karademir2026centralanatolia0pu,
  author       = {Karademir, Cemre Metin},
  title        = {Zero-Cost Open-Data Screening and Disturbance Monitoring of Central Anatolian Mounds: Negative Optical Results, a Three-Province Elevation Funnel, and a Law No. 2863 Privacy Architecture},
  year         = {2026},
  month        = dec,
  version      = {v0.3},
  howpublished = {Working Technical Preprint, GitHub},
  url          = {https://github.com/CemreMetin/subsurface-ghost-hunter}
}
```
