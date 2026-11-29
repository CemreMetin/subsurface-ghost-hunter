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
