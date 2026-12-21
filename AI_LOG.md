# AI_LOG

## 2026-11-29 — Claude Opus 5.5 — V8 DEM-first mound hunt (code + tests, no live run)

- New: `pipeline/dem.py` (GLO-30 tile cache + plain-mound finder), `pipeline/inventory.py` (Wikidata / OSM / Vici
  inventory with per-source cache + `match_inventory`), `tools/v8_mound_hunt.py` (`--stage dem|full` funnel, 5 vetos,
  encrypted npz / gallery / CSV under `data/v8_hunt/`).
- Changed: `pipeline/osm.py` (Overpass mirror loop moved into `overpass_elements`, behaviour unchanged),
  `triage.py` (`[k]` Kültür Envanteri, `[c]` CORONA, buttons, DEM panel + mound HUD for V8 batches; V6 view unchanged).
- Tests: 33 -> 54, all offline (network calls fail the tests).
- Not done: no live call to AWS / Wikidata / Overpass / Vici / CDSE. Vici `bounds` order (west,south,east,north) unverified.
- Next: first live `python -m tools.v8_mound_hunt --stage dem`, then `--stage full`; calibrate the open veto thresholds
  at the top of `tools/v8_mound_hunt.py`.

## 2026-11-29 — Claude Opus 5.5 — V8.1 calibration (0-PU WorldCover + dome geometry, triage layout)

- New: `pipeline/worldcover.py` (ESA WorldCover 2021 10 m core fractions, cached under `data/worldcover_cache/`).
- `pipeline/dem.py`: `dome_px` / `elongation` / `fill_ratio` per candidate + filters; download shared via `cached_download`.
- `pipeline/inventory.py`: OSM `power=tower`; cache key versioned (`|v2`) so the old cache is not reused without towers.
- `tools/v8_mound_hunt.py`: 0-PU prefilter (KNOWN_INVENTORY, BUILT_WC, TREE_WC, WATER_WC, QUARRY, OSM_INFRA tower,
  VOLCANIC_ROCK 1.5 km) before Sentinel-2; TREE_CANOPY + NOT_DRY_CORE vetos; BUILT_UP brightness 0.21; DEM CLI flags.
- `triage.py`: HUD 9.5 pt two balanced lines; shortcut line moved above the buttons.
- Tests: 54 -> 61, offline. Pushed to origin/main.
- Next: re-run `--stage dem` (0 PU, inventory re-fetched once for towers) and compare the clean UNLISTED count.

## 2026-12-02 — Antigravity — GÖKTÜRK-2 2.5 m Pilot (S7) + 1968 CORONA + Itiner-e 2025 Roman Roads

- New: `pipeline/gokturk.py` (exact rotated KML polygon matching, lazy LZMA zip extraction, 2.5 m R/G/B/NIR chip &
  index reader, 1968 CORONA GeoTIFF chip reader), `benchmarks/s7_gokturk.py` (pre-registered Experiment S7 pilot),
  `pipeline/roads.py` (Itiner-e 2025 EPSG:3395→WGS84 clipper, non-vetoing Roman road distance + lost station windows:
  Scolla, Tracias, Caena, Salaberina).
- Tests: 75 -> 81 offline tests (`tests/test_gokturk.py`, `tests/test_roads.py`).
- S7 Result (logged in `journal/research/results_ledger.md`): single-date 2.5 m GÖKTÜRK-2 scalar scores (NDVI / HP
  texture) scored at chance (`AUC 0.51–0.53`, RED for automated scoring due to single-season crop noise, missing SWIR,
  and arid-steppe green-ring sign flip on Kızıl Höyük `−3.83`), but visually (`s7_gokturk_pilot_gallery.png`) 2.5 m
  GÖKTÜRK-2 + 1968 CORONA is a major triage upgrade.
- Itiner-e 2025: downloaded & clipped 417 Central Anatolia Roman road segments to `data/roads_cache/anatolia_itinere.geojson`
  (gitignored); all 8 covered rural sites sit within 0.12–4.48 km of a Main Roman Road (`Kınık Höyük` 0.12 km, `Tracias` window).
- Next: optionally wire local GÖKTÜRK-2 2.5 m + CORONA chip & Itiner-e road distance into `triage.py` HUD, and remove
  `top_n = 60` DEM cap (Plan v3 Step 2).

## 2026-12-02 (Late) — Antigravity — Public Repo Push (`a87f9c6`) + Local 2.5 m Multi-Date Hunter (`tools/local_25m_hunt.py`)

- Public repo: security/PII/coordinate audit passed (zero leaks), `README.md` rewritten cleanly for the Two-Tier
  Architecture (Cloud Open-Data Baseline + Local 2.5 m Mode) and pushed to `origin/main` (`a87f9c6`).
- New (local, uncommitted): `tools/local_25m_hunt.py` + `tests/test_local_25m_hunt.py` unifying all 4 local 2.5 m methods
  (1968 CORONA contrast, sign-pure unsigned multi-date persistence, compact circular/island geometry, and non-vetoing
  settlement-gap × Itiner-e 2025 Roman road ranking + Wikidata `P11729` / WorldCover prefilters).
- Tests: 81 -> 85 offline tests passing.
- Next (tomorrow): drop +15 GÖKTÜRK-2 (Jul–Oct, cloud < 10%) & +1–2 southern CORONA 1968 GeoTIFFs into `Kaynaklar/`,
  run first live 2.5 m multi-date hunt, wire 4-panel 2.5 m view into `triage.py`, and add NASA ICESat-2 laser checks.

## 2026-12-03 — Claude Opus 5.5 — Local 2.5 m hunter audit fixes (6 local commits, not pushed)

- Cloud filter now percent (`max_cloud_pct=10`; S7 footnote: 3/15 clean scenes had been dropped); persistence mean only
  over dominant-sign epochs; same-date tiles mosaicked; independent epochs need >= 180 d (`--min-gap-days`), < 2 → stop.
- `.env` + `require_secret` before scanning; `cx`/`cy` no longer saved; normalized-convolution z with swath-edge mask;
  NDVI/BRIGHT blobs extracted separately and merged; atomic `ensure_extracted`; stop if Wikidata and OSM both fail;
  WorldCover outage tolerated; `Resampling.average`; CORONA CRS-aware chip and non-square pixel ring.
- New: blind positive-control line, `benchmarks/local25_injection.py`, L1 pre-registration in `results_ledger.md`
  (decision rule still a draft for Cemre). Synthetic recovery: 80–240 m ≈ 1.0 at 6 sd contrast, 40 m never, 320 m
  0.2–0.5 at σ 150 m vs 0.9–1.0 at σ 300 m. Tests: 85 -> 99, offline.
- Not done: no live scan, triage 4-panel view, v8 `top_n`, P3 items.

## 2026-12-03 (Live L1 + Triage HD) — Antigravity — First Live 2.5 m Scans (`Z01`, `Z02`, `Z04`) & 4-Panel `triage.py` HD

- `pipeline/gokturk.py`: `index_bundle()` now recurses (`rglob("*.kml")`) and deduplicates by stem across multi-bundle directories (30 unique GÖKTÜRK-2 L3B scenes + 16 CORONA 1968 GeoTIFFs in `aritalar/`).
- `tools/local_25m_hunt.py`: added `dry_only=True` (`NDVI -1` / `BRIGHT +1` default, `--allow-green` opt-in), bbox-sliced component extraction (~4x faster on `Z04`: 413s -> 99.7s), and L1 budget-capped rural positive control printout.
- Live L1 verdict (logged in `journal/research/results_ledger.md` + 3 anonymized galleries in `journal/personal/`):
  - All-sign `Z01`/`Z04` flooded by `NDVI(+1)` irrigated orchards & valley springs.
  - Dry-only `Z02` (`Tracias` corridor): blindly rediscovered `Sıraçakıl Han` at `#04` (`corZ=1.38`, `0.37 km` from Roman road; `1/2` rural budget recall @ 10.7/100 km²); `Z04` dry-only scored `0/9` inside top-30 budget -> combined `1/11` (`9%`) **L1 RED** as standalone optical generator, **GREEN** as 2.5 m + 1968 CORONA visual triage layer.
- `triage.py`: wired 4-panel 2.5 m GÖKTÜRK-2 True RGB + 1968 CORONA + NDMI/NDVI + DEM/BRIGHT HD mode (`[h]` key + `HD 2.5m` button + `--bundle` / `LOCAL_25M_BUNDLE`), Itiner-e 2025 Roman road HUD info, local 30 m GLO-30 DEM relief fallback on Panel 4, and `.json` (`local25`) batch support.
- Niğde 30/30 complete (0-PU V8.1 DEM + WorldCover + Itiner-e sweep across all 21 remaining `NIG` cells, `987 s`): 82 fresh deduplicated rural `UNLISTED` mounds saved to `data/v8_hunt/nigde_remaining_all_hd_triage.json` without overwriting `v81_tonight_master_batch.npz`.
  - **Blind #1/82 Positive Control:** Candidate `#01` (`NIG-A4`, `15.7 m`, `prom 15.5`, `sd 1.0 m`) visually verified on HD satellite + 1968 CORONA and confirmed via TAY Projesi as **Çiller Höyük** (Ereğli/Konya, Neolithic–Byzantine tell surveyed by Mellaart, Güneri, and Maner 2014; absent from Wikidata, OSM, and Kültür Envanteri). Logged as blind 0-PU positive control; rejected in triage as already published in TAY.
  - **0-PU AWS Sentinel-2 (`W2_dry`) + DEM Isolation Screen & 5-Year Audit:** Narrowed 82 mounds -> 13 finalists; 5-year (2021–2025) AWS S2 + Shi & Xu TCB/TCW audit: 3 Tier-1 non-volcanic candidates passed, 1 downgraded.
- Tests: 99 -> 102 offline tests passing.

## 2026-12-04 — Claude Opus 5.5 and Antigravity — Private review notes for one open candidate (no commit)

- Built a one-page visual note for one open candidate (2.5 m GÖKTÜRK-2, DEM profile, inventory check) for private review by archaeologists. The note and its source imagery stay local and gitignored; nothing about the candidate's location is in this repo.
- Local imagery folders reorganised; no code changes.

## 2026-12-09 — Claude Opus 5.5 — Fail-closed inventory, province sweep, Nevşehir run (`35b4f73`, `c0be502`)

- Fail-closed inventory and WorldCover veto: a cell whose inventory query fails is treated as unscanned, not empty.
- `tools/aksaray_sweep.py --province`, `tools/champions_audit.py --out`, and a `known_positive_control` triage label.
- 5-year audit of 7 Aksaray candidates and 1 Niğde candidate.
- Nevşehir 16/16 cells: 177 clean rural → 54 finalists → 20 audited → 11 open candidates left.
- Tests: 102 -> 114 offline tests passing.

## 2026-12-10 — Claude Opus 5.5 — Nevşehir positive control and triage cleanup (no commit)

- One Nevşehir finalist matched a known mound on the HGM atlas map (Kızılözhöyüğü, no pin in any open inventory). Logged as a blind positive control.
- One Niğde candidate was downgraded after review and dropped from the open list.
- Why Nevşehir found almost no inventory sites: the DEM finder only keeps domes on flat plains, and nearly all recorded sites there sit in rugged terrain.

## 2026-12-14 — Claude Sonnet 5.5 — Class C heritage watch (no commit)

- New: `pipeline/heritage_watch.py`, `pipeline/spectral.py`, `tests/test_heritage_watch.py`; change PNG + heritage alert in `core/`.
- Shared ring masks / spectral maps moved into `pipeline/spectral.py`; old names still work.
- `docs/ABCR_PROTOCOL.md`: 30-40 m floor, Aug-Sep main window, no cron before the backtest.
- Tests: 122 -> 129 offline, self-check OK. No live run: the private target list does not exist yet.
- Next: fill the private `known_mounds.json`, then the 2017-2025 disturbance backtest.

## 2026-12-14 — Claude Sonnet 5.5 — Heritage watch backtest, live: FAIL (no commit)

- New: `benchmarks/heritage_watch_backtest.py`; `heritage_watch` no longer applies the BOA offset twice.
- Result at z=3.0: recall 1/4, control alerts 0/10 scored. Rule (>=60%) failed; cron stays off. Details in `results_ledger.md`.
- The double offset was also in `read_scene` / `read_6band` (S1, audits, cloud hunter): now one helper, `spectral.band_scale_offset`.
  Past S1, audit and cloud-hunt results were computed on reflectance 0.1 too low and were not rerun.
- `BRIGHT_MAX` stays 0.21, the V8 built-up cut: on corrected reflectance it is stricter than before (old data: 0.11). `DRY_MIN` / dry-year counts are ratio based and not re-calibrated.
- `ABCR_PROTOCOL.md`: class C split into `C-S2` (whole mound) and `C-VIS` (10-25 m pits, visual).
- Tests: 129 -> 131 offline.
- Measured on 11 controls before/after: bright rises 0.100 (now 0.11-0.21, all pass either cut); dry gates 7/11 -> 8/11 pass.

## 2026-12-16 — Claude Sonnet 5.5 — Cloud hunter hardening

- CI: matplotlib in worker requirements; a failed test step no longer scans or pushes.
- Hunter: skips DONE_V81/DEM_DONE, deferred cells go to the back, unreadable Sentinel-2 defers the cell, saves per cell.
- `pending_candidates/*.npz` untracked (still in git history). Tests 131 -> 134.

## 2026-12-18 to 2026-12-20 — backfilled from git history, session author not recorded

- Known-mounds builder, heritage watch workflow with per-site checkpoints, and preprint v0.3 with figures.
- Heritage watch: water masked, pin shift capped at 150 m, only the disturbance direction is scored (`7e1bb54`). A Wed/Sat schedule was enabled (`e2d9a8b`).

## 2026-12-21 — Claude Opus 5.5 — Heritage watch back to manual, session close

- Schedule removed and `dry_run` defaults to true again (`507a493`): the Class C backtest failed (1/4), and `ABCR_PROTOCOL.md` bars scheduled runs until a new pre-registered whole-mound backtest passes.
- Checked with a synthetic alert: a dry run writes nothing and sends nothing. Tests: 144 offline, all pass.
- Preprint: the four backtest positives are now called dated surface-change events, not damage (`b9eb84a`).
- First outreach round sent; replies pending. No damage or discovery reports for now.
- Next: replies, visual review of the remaining Class C alerts, finish the Kayseri sweep, then design a new whole-mound backtest.
