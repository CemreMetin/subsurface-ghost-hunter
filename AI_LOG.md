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
