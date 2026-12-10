# Audit Summary

Period covered: 2026-11-26 to 2026-12-10.

This is the short version of what the pipeline has actually produced so far, with the denominator next to every number. Nothing here is a confirmed archaeological discovery. A satellite or elevation signal is a candidate anomaly until someone checks it on the ground, with geophysics, or through an authorised excavation.

No coordinates, cell IDs, or per-candidate measurements are published for open candidates. Open candidates are only counted per province. Named sites below are already recorded in a published source (survey, atlas, or inventory), and the source is given.

Where a number comes from a file that is not in this repository, it is marked **(local, gitignored)**. Those files hold raw coordinates, so they stay on my machine.

---

## 1. Track A: Nightly line scanner (V1–V6, paused)

Dates: 2026-11-26 to 2026-11-30. The schedule was paused on 2026-11-30 after `S1`–`S6` showed the 10 m limit.

Two different denominators, kept apart:

| Scope | Source | Numbers |
|---|---|---|
| All tiles scanned | `data/cursor.txt` | 53 tiles × 4 km² = 212 km² |
| Byproducts over all 53 tiles | `data/paleochannels.csv`, `data/subsurface_springs.csv` | 92 paleochannel segments, 335 persistent moisture spots |
| Runs with a run log (tiles 24–52) | `data/run_log.csv` | 29 tiles ≈ 116 km², 2026-11-29 to 2026-11-30, 4 runs |
| Candidates from those runs | `data/run_log.csv`, `pending_candidates/*.npz` | 6 candidates: 4 rejected in triage, 2 (in `ghost_batch_20261129_1231.npz`) still awaiting triage, 0 confirmed |

Tiles 0–23 ran before the run log existed, so their candidate counts are not recorded. The ledger's 2026-11-30 snapshot (48 tiles, 88 paleochannels, 328 moisture spots) was taken before the last run; the numbers above are from the final files.

## 2. Pre-registered experiments

Full write-ups, decision rules and raw numbers: [`journal/research/results_ledger.md`](../../journal/research/results_ledger.md) (Turkish). Each decision rule was written before the result.

| Test | Question | Denominator | Result | Decision |
|---|---|---|---|---|
| Out-of-region threshold | Does the looser DEM setting tuned on Niğde find more known mounds elsewhere? | 18 cells outside Niğde, 27 named mounds | Recall 11/27 → 12/27 (+3.7 points), candidates +23% | RED |
| `S1` | Does a bare-soil Sentinel-2 composite separate unexcavated mounds from fields? | 25 known mounds vs 71 background points | Best: Aug–Sep all-scene median, AUC 0.745. Bare-soil composite worse in every window | PASS for Aug–Sep all-scene check; bare-soil idea rejected |
| `S2` | Does DEM + spectral candidate generation beat DEM alone at a fixed budget? | 5 cells, 3,353 km², 15 known mounds | At 2 candidates / 100 km²: DEM 5, combined 3, spectral alone 0 | RED |
| `S3` | Does a spectral score re-rank DEM candidates better? | 7 areas, 5 known mounds in the DEM lists | Recall 4 → 5 (rule needed +2), median rank worse | INCONCLUSIVE |
| `S5` | Does a slope-removed ("plain edge") relief mode help? | 18 outside cells, 19 known mounds | Recall 8 → 8, candidates +68% | RED |
| `S4` | Does FABDEM beat GLO-30? | 18 outside cells, 19 known mounds | Recall 8 → 5, candidates −71% | RED |
| `S6` | Does GLO-30 ∩ FABDEM work as a filter at a fixed budget? | 18 outside cells, 19 known mounds | Recall at budget 7 → 5 | RED |
| `S7` | Does a single-date 2.5 m GÖKTÜRK-2 score separate known sites from fields? | 8 sites (4 unexcavated) vs 24 background | AUC 0.46–0.53, around chance | RED as an automatic scorer¹ |
| `L1` | Does the local multi-date 2.5 m hunter find known sites blind within a candidate budget? | 11 rural known sites in budget | 1/11 (9%), rule needed ≥ 50%; raw density 48.4 / 100 km² in one area, rule needed ≤ 20 | RED as a generator; kept as a visual triage layer |

¹ `S7` cloud filter bug: the scene metadata gives cloud cover in percent, but the code treated the 0.15 threshold as a fraction, so in practice only scenes under 0.15% cloud were used. Three clean scenes were left out. `S7` was not rerun after the fix, so the RED should be read with that caveat.

## 3. Three-province 0-PU elevation funnel

Same funnel in each province: GLO-30 30 m DEM dome finder → ESA WorldCover land-cover filter → open inventories (Wikidata, OSM, Vici) → free AWS Sentinel-2 checks → visual triage with 2.5 m GÖKTÜRK-2 and 1968 CORONA. "Clean rural" means a candidate passed land cover and was not in any open inventory. It does not mean it is unknown to archaeologists.

### Niğde

First campaign (ledger, 2026-11-30), 10 zones, 4,987 km² after removing overlaps:

- 170 DEM candidates → 83 sent to Sentinel-2 → 9 passed → 9/9 rejected in triage. 0 new sites. False alarms after the Sentinel-2 check: 0.18 / 100 km².
- 6 known places found again without the pipeline seeing the inventory: Yazıhöyük, Limnae, the Tyana aqueduct, Kınık Höyük, Karahüyük, Aşlama Höyüğü.
- Recall of inventory sites named höyük/hüyük: 4/9 (44%).

Remaining 21 cells (2026-12-03), completing the province:

- 82 clean rural mounds → 13 finalists after the Sentinel-2 and isolation screen. 4 of them went through a 5-year audit (local, gitignored).
- Ranked blind, `#1 / 82` was **Çiller Höyük**, a tell recorded in the TAY survey database but absent from Wikidata, OSM and the online Kültür Envanteri. It counts as a blind positive control, not a discovery.

### Aksaray (20 cells, 2026-12-09)

Source: `aksaray_sweep_summary.json`, `aksaray_recheck_summary.json` (local, gitignored).

- 833 clean rural → 200 finalists.
- Fail-closed recheck of the 200 (a cell whose inventory query fails is now treated as unscanned rather than empty): 181 clean, 14 built-up by WorldCover, 4 water, 1 already in an open inventory.
- Named inventory mounds recovered: 12/79 (about 15% recall).
- 7 candidates went through a 5-year Sentinel-2 audit.
- **Varavan Höyük** came up among the 181 and was identified in live triage as a known mound missing from the open inventories: a blind positive control.
- **Çağlak Höyük** is a different case. It *is* in an open inventory but still got through the first pass; the fail-closed recheck caught it. It is an inventory leak, not a blind find.

### Nevşehir (16 cells, 2026-12-09)

Source: `nevsehir_sweep_summary.json`, `nevsehir_champions_audit.json`, `nevsehir_survivors_audit.json` (local, gitignored).

- 177 clean rural → 54 finalists → 20 through a 5-year audit → 12 left: 11 open candidates plus one known site.
- That known site is **Kızılözhöyüğü**, recorded on the HGM atlas map but with no pin in any open inventory: a blind positive control.
- Almost none of the province's recorded sites passed the DEM step. The finder is built for isolated domes on flat plains, and most recorded sites in this rugged Cappadocian terrain do not sit on flat plains. So the Nevşehir run says little about recall there.

## 4. Triage and false positives

Source: `triage_logs/*.csv` (local, gitignored). Counts are pooled across the three provinces and Track A.

| Outcome | Count |
|---|---|
| 2.5 m (`local25`) candidates rejected | 43 unique (44 rows; one ID was logged twice) |
| DEM mound candidates rejected | 15 |
| Track A line-scanner candidates rejected | 4 |
| Logged as known positive controls | 3 (Varavan, Çağlak, Kızılözhöyüğü)² |
| Flagged for closer review | 5 rows; 1 later downgraded, so 4 open |
| Confirmed new archaeological sites | 0 |

² Çiller Höyük was logged as a rejection ("already published") before the positive-control label existed, and Çağlak is an inventory leak, not a blind find (see above). Counted strictly, the blind positive controls are Çiller, Varavan and Kızılözhöyüğü.

The four open items are candidate anomalies. Some will turn out to be natural or modern. Before anything is said about them, they go privately to archaeologists who know the area.

What kept getting flagged by mistake:

- modern roofs, barns and sheepfolds (absent on 1968 CORONA, which is the quickest way to rule them out)
- basalt and tuff outcrops, and bare ridges
- unploughed pasture and upland grazing plots that stay brighter and drier than the fields around them
- irrigation canal embankments
- salt and playa crust

One lesson from the 5-year audits (local audit notes): on arid steppe, "dry in 5 out of 5 years" is common for false positives too. It is a useful check but it does not separate mounds from rock or pasture on its own.

## 5. Limits and what would count as confirmation

- Every candidate here is a candidate anomaly: a dome in a 30 m elevation model, a crop-mark signal, or a soil mark. None is confirmed.
- 30 m DEM recall for named mounds stayed around 40% in every test, and the finder misses low (< 3.5 m) mounds, mounds under villages, and sites off flat plains.
- "Not in an open inventory" is not the same as "unknown". Surveys like TAY and regional reports are much more complete than Wikidata or OSM.
- Confirmation needs a site visit, geophysics, or an authorised excavation by the people legally responsible for it. Under Türkiye Law No. 2863, promising candidates are reported privately to the museum directorate or university archaeologists, not published and not dug.
