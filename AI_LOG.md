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
