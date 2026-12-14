# A / B / C / R Scientific Triage & Heritage Watch Protocol

> A non-invasive, coordinate-safe remote-sensing protocol for monitoring archaeological mounds and documenting inventory discrepancies in Türkiye under **Law No. 2863** (scalable globally).

---

## 1. Strategic Focus (Next 3 Months)

- **Primary Focus — Class `C` (Known-Mound Damage & Status Watch):** Monitoring known and HGM-named mounds for recent disturbance using a **3-layer temporal stack**:
  1. **Historical & Decision Layer:** `1968 CORONA KH-4B (~2.2 m)` + `2.5 m GÖKTÜRK-2` + `Google Earth Pro historical imagery (30–50 cm, visual verification only — never copied into dossiers; cited by platform & date)`.
  2. **Multi-Year Baseline & Discovery Layer:** `GLO-30 30 m DEM` (planned upgrade: `DLR TanDEM-X 12 m`) + `5-year Sentinel-2 median`.
  3. **Annual Status Control Layer:** split in two by the size of the change. The two are not interchangeable.
     - **Class `C-S2` — whole-mound change (automated, `pipeline/heritage_watch.py`, 10 m Sentinel-2):** levelling, ploughing over the whole mound, a road or canal cut through it, construction on it. The **fixed August–September window** of year `t` is compared with the same window of `t-1 … t-5` (`ΔBSI`, `ΔNDVI` only), which avoids winter sun shadows and ploughing-date drift. A rolling **90–120 day** window is an optional urgent check (`--urgent-days`), never the default.
       - **Detection floor:** changes **`>= 30–40 m` wide** at the very least. The detector takes the median of the mound core, so a change covering only a small part of the core does not move it.
     - **Class `C-VIS` — localized looting and excavation pits of `10–25 m` (visual, manual):** `2.5 m GÖKTÜRK-2` + `Google Earth Pro historical imagery`. Sentinel-2 makes **no claim** about these, and a quiet `C-S2` result says nothing about them.
     - **Validation status:** the pre-registered backtest of 2021–2023 events (4 changed, 11 unchanged) **FAILED**: 1 of 4 recalled at `|z| = 3.0` (rule: 60%), 0 false alarms on 10 scored controls. Three of the four positives were localized trenches or roofs, below the `C-S2` floor. Those 15 events are now spent and must not be used to tune or re-validate.
       - **No scheduled (cron) run of `heritage_watch`** until a new pre-registered backtest, built from new whole-mound change events, passes. The `|z|` threshold (3.0, in at least 2 distinct acquisition dates) stays uncalibrated.
       - **Targets:** only the private `known_mounds.json`. A pin with no DEM summit (`>= 2.5 m`) within 300 m is not scored and is marked as a `B2` candidate (this also catches mounds too low for GLO-30).
- **Secondary / Background Focus — Class `A` & `B`:** Automated cloud scanning continues quietly in the background (fixed top-K budget per cell) while Class `B` inventory gaps/offsets are logged whenever encountered.

---

## 2. Scope Limits & Honest Reporting

- **Elevation floor (`< 2.5 m`):** Ploughed mounds lower than ~2.5 m or narrower than ~150 m cannot be mathematically separated from GLO-30 30 m DSM vertical noise. They are explicitly **out of scope** for GLO-30 automated discovery (not claimed as "missed" or "absent").
- **Terrain scope:** The plain-dome detector applies strictly to **flat alluvial plains and basins**. Mountainous/steep regions (Black Sea, Eastern Anatolia, steep Aegean slopes) are marked **unmapped / out of scope** rather than generating zero-recall false positives.
- **Village-covered mounds (`built_on_mound`):** Mounds under modern settlements are not discarded silently; they are tagged `built_on_mound` and routed to the **Class `B` / `C`** queue instead of Class `A`.
- **PPV honesty line:** Every institutional dossier explicitly states the cumulative track record:
  > *"Cumulative record to date: N submitted candidates, X blind positive controls recovered, 0 field-verified new sites."*

---

## 3. Privacy & Security Rules (Law No. 2863)

1. **Zero field intervention:** 100% desk-based remote sensing and archival verification.
2. **Zero public coordinates:** Raw coordinates, download boxes, and cutouts live strictly in the private repository (`subsurface-ghost-hunter-data`).
3. **Zero coordinates over Telegram:** Because Telegram bot messages are not end-to-end encrypted, Telegram alerts carry **only the candidate hash ID, province, and score** — never raw lat/lon, Google Maps coordinate URLs, or `±2 km` download boxes.
4. **Strict OSM non-addition rule:** Missing sites found in Class `B1` are **NEVER** added to public OpenStreetMap (which would create a public looter map). Shifted pins (`B2`) may be intentionally offset for protection and are shared **only privately** with museum directorates or licensed survey directors.

---

## 4. The Four-Class System (`A / B / C / R`)

| Class | Name | Criteria | Private Deliverable & Recipient |
| :---: | :--- | :--- | :--- |
| **`C`** | **Threat / Damage Watch *(Primary)*** | Known or HGM-named mound showing fresh or cumulative disturbance (heavy ploughing, road/canal cut, construction encroachment, or looting pits verified at 30–50 cm) between 1968 CORONA, the 5-yr August–September baseline, the current year's Sentinel-2 and 2.5 m GÖKTÜRK-2. Scored with **EAMENA damage type & severity scale** + **registration/sit status**. | Priority 1-page Threat Watch Dossier (1968 vs. recent visual comparison + EAMENA severity + registration status) → Regional Museum Directorate / Ministry of Culture. |
| **`B`** | **Inventory Gap / Shifted Pin** | **B1:** Named on HGM Atlas or published survey, visible on satellite/DEM, absent from Kültür Envanteri / digital catalogs.<br>**B2:** Listed in an inventory, but pin offset by `> 500 m` from the actual mound. | Private Inventory Discrepancy Sheet (also logged as a **Blind Positive Control**). Never pushed to public OSM. |
| **`A`** | **Unlisted in Open Digital Sources** | Absent from HGM Atlas, Kültür Envanteri, OSM, and Wikidata (explicitly acknowledging that offline *AST* volumes and offline TAY records are not exhaustively searchable). | 1-page private technical dossier → Licensed regional university survey director (who holds official surface-survey permits). |
| **`R`** | **Rejected (Natural / Modern)** | Basalt/volcanic knoll, karst ridge, irrigation berm, modern structure, or field boundary. | Logged with reason code to calibrate false-positive rates and train future lightweight re-rankers. |

---

## 5. Standard 1-Page Dossier Template (`C`, `B`, `A`)

1. **Identity & Registration:** Candidate/Site ID, province/district, WGS84 coordinates (private dossier only), cadastral land class, and official registration/sit status (where known).
2. **Temporal Visual Evidence:** `1968 CORONA (~2.2 m)` · `2.5 m GÖKTÜRK-2 (RGB/NIR)` · `GLO-30 DEM profile` · `Current-year Aug–Sep Sentinel-2 vs. 5-year same-season change map` (plus citation of Google Earth Pro historical date if checked visually).
3. **EAMENA Damage & Tapete Reliability:** EAMENA damage class & severity (`C` class) and Tapete (2021) 1–5 reliability score.
4. **Cross-Inventory Summary & PPV Line:** HGM Atlas · Kültür Envanteri · OSM/Wikidata · honest cumulative PPV line + mandatory ground-truthing disclaimer.
