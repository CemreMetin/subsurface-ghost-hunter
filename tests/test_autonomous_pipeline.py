import datetime
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import numpy as np

from core.data_store import PrivateDataStore, render_candidate_png
from core.notifier import (
    format_candidate_alert,
    format_tr_day_month,
    format_weekly_digest,
    progress_bar,
    send_telegram_photo,
    send_telegram_summary,
)
from pipeline.cdse import CdseApiError
from pipeline.cloud_mound_hunter import (
    download_bbox_for_point,
    format_download_hint,
    run_cloud_hunt,
    SceneReadError,
    _audit_mound_0pu,
    _load_target_cells,
    self_check as mound_self_check,
)
from pipeline.sunday_digest import collect_weekly_metrics, run_digest
from pipeline.worker import run_batch
from tests.test_ghost_pipeline import _make_5year_stack


class TestAutonomousPipeline(unittest.TestCase):
    def test_progress_bar_and_turkish_date(self) -> None:
        self.assertEqual(progress_bar(0, 10), "[░░░░░░░░░░]")
        self.assertEqual(progress_bar(3, 10), "[███░░░░░░░]")
        self.assertEqual(progress_bar(10, 10), "[██████████]")
        self.assertEqual(progress_bar(14, 10), "[██████████]")
        dt = datetime.datetime(2026, 12, 14, 12, 0, tzinfo=datetime.timezone(datetime.timedelta(hours=3)))
        self.assertEqual(format_tr_day_month(dt), "14 Aralık")

    def test_candidate_alert_template_and_redaction(self) -> None:
        msg = format_candidate_alert(
            region="Niğde / Orta Anadolu",
            candidate_id="abc12345",
            cell_code="NIG-A1",
            lat=37.87543,
            lon=34.61234,
            kind="Geometrik ekin izi",
            size_label="~85×95 m",
            confidence_pct=84,
            multi_pass_count=5,
            pack_count=2,
            html_mode=True,
        )
        self.assertIn("🛰️ <b>YENİ RADAR İZİ · Niğde / Orta Anadolu (NIG-A1)</b>", msg)
        self.assertIn("#abc12345", msg)
        self.assertIn("Geometrik ekin izi · ~85×95 m", msg)
        self.assertIn("5 farklı yıl/geçiş", msg)
        self.assertIn("%84", msg)
        self.assertIn("2 / 10", msg)
        self.assertIn("[██░░░░░░░░]", msg)
        self.assertIn("subsurface-ghost-hunter-data", msg)
        # Telegram bot messages are not E2E encrypted: raw coordinates & Maps URLs must NEVER appear!
        self.assertNotIn("37.87543", msg)
        self.assertNotIn("34.61234", msg)
        self.assertNotIn("maps.google.com", msg)

    def test_weekly_digest_empty_and_with_candidates(self) -> None:
        empty_msg = format_weekly_digest(
            date_label="14 Aralık",
            new_candidates=[],
            clear_passes_scanned=4,
            pending_count=2,
        )
        self.assertIn("COPERNICUS · PAZAR BRİFİNGİ (14 Aralık)", empty_msg)
        self.assertIn("Yeni aday çıkmadı", empty_msg)
        self.assertIn("4 bulutsuz geçiş", empty_msg)
        self.assertIn("2 / 10", empty_msg)
        self.assertIn("[██░░░░░░░░]", empty_msg)
        self.assertIn("güzel bir Pazar olsun.", empty_msg)

        active_msg = format_weekly_digest(
            date_label="14 Aralık",
            new_candidates=[
                {"region": "Niğde / Bor", "cell": "KAY-B2", "size_label": "+10.0 m", "kind": "Geometrik ekin izi", "confidence_pct": 86, "status": "flagged"},
            ],
            clear_passes_scanned=6,
            pending_count=3,
            cells_scanned_week=4,
            province_progress="Kayseri 8 / 35 hücre",
            heritage_summary="70 / 128 tescilli höyük tarandı",
            flagged_count=1,
        )
        self.assertIn("KAY-B2 — +10.0 m · %86 (bayraklı)", active_msg)
        self.assertIn("Kayseri 8 / 35 hücre", active_msg)
        self.assertIn("70 / 128 tescilli höyük tarandı", active_msg)
        self.assertNotIn("Yeni aday çıkmadı", active_msg)

    def test_dry_run_never_calls_telegram_http(self) -> None:
        with mock.patch("core.notifier.requests.post") as post_mock:
            buf = io.StringIO()
            with redirect_stdout(buf):
                sent_text = send_telegram_summary("test message", dry_run=True)
                sent_photo = send_telegram_photo("test caption", photo_bytes=b"123", dry_run=True)
            self.assertFalse(sent_text)
            self.assertFalse(sent_photo)
            post_mock.assert_not_called()

    def test_render_candidate_png(self) -> None:
        rgb = np.full((96, 96, 3), 120, dtype=np.uint8)
        crop = np.zeros((96, 96), dtype=np.float32)
        ndmi = np.zeros((96, 96), dtype=np.float32)
        pers = np.full((96, 96), 0.7, dtype=np.float32)
        edges = np.zeros((96, 96), dtype=np.uint8)
        edges[20:40, 20:22] = 255

        with tempfile.TemporaryDirectory() as tmp:
            out_png = Path(tmp) / "candidates" / "png" / "sample.png"
            data = render_candidate_png(rgb, crop, ndmi, pers, edges, out_path=out_png)
            self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertTrue(out_png.exists())
            self.assertLess(len(data), 150_000)

    def test_private_store_dedup_and_weekly_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = PrivateDataStore(tmp)
            state = store.load_state()
            self.assertFalse(store.is_scene_processed(state, "s2:SCENE_001"))

            store.mark_scene_processed(state, "s2:SCENE_001", sensing_date="2026-12-12", cloud_cover=4.5)
            store.record_run(state, clear_passes=3, tiles_scanned=5, candidates_found=1)
            store.save_state(state)

            reloaded = store.load_state()
            self.assertTrue(store.is_scene_processed(reloaded, "s2:SCENE_001"))
            self.assertFalse(store.is_scene_processed(reloaded, "s2:FAILED_SCENE"))

            now = datetime.datetime(2026, 12, 14, 9, 0, tzinfo=datetime.timezone.utc)
            added = store.append_candidates(
                [
                    {
                        "id": "abc1234567890def",
                        "detected_at": "2026-12-13T04:00:00Z",
                        "region": "Niğde",
                        "lat": 37.87543,
                        "lon": 34.61234,
                        "kind": "Geometrik ekin izi",
                        "confidence_pct": 82,
                        "status": "pending",
                    },
                    {
                        "id": "abc1234567890def",  # duplicate must be ignored
                        "detected_at": "2026-12-13T05:00:00Z",
                        "region": "Niğde",
                        "lat": 37.87543,
                        "lon": 34.61234,
                        "kind": "Geometrik ekin izi",
                        "confidence_pct": 82,
                        "status": "pending",
                    },
                ]
            )
            self.assertEqual(len(added), 1)
            self.assertEqual(store.pending_count(), 1)

            new_cands, passes, pending = collect_weekly_metrics(store, days=7, now_utc=now)
            self.assertEqual(len(new_cands), 1)
            self.assertEqual(passes, 3)
            self.assertEqual(pending, 1)
            # Raw coordinates must not be present in digest summary items
            self.assertNotIn("lat", new_cands[0])
            self.assertNotIn("lon", new_cands[0])

            buf = io.StringIO()
            with redirect_stdout(buf):
                digest_text = run_digest(data_repo_dir=tmp, days=7, dry_run=True, now_utc=now)
            self.assertIn("14 Aralık", digest_text)
            self.assertNotIn("37.87543", buf.getvalue())
            self.assertNotIn("34.61234", buf.getvalue())

    def test_worker_private_repo_skip_retry_and_no_coord_leak(self) -> None:
        years, stack, tf = _make_5year_stack(buried_roman_villa=True, visible_in_rgb=False)
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                "CDSE_CLIENT_ID": "test-client",
                "CDSE_CLIENT_SECRET": "test-secret",
                "COORD_SECRET": "super-secret-coord-key-2026",
                "TARGET_BBOX": "34.50,37.80,34.56,37.84",
                "DATA_REPO_DIR": tmp,
                "BATCH_TILES": "2",
                "REGION_NAME": "Niğde / Orta Anadolu",
            }
            call_count = {"n": 0}

            def fake_stack(_auth, _bbox, _years, size=256):
                call_count["n"] += 1
                if call_count["n"] == 2:
                    raise CdseApiError("HTTP 503 temporary")
                return years, stack, tf

            stdout_buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, env, clear=False),
                mock.patch("pipeline.worker.CdseAuth"),
                mock.patch("pipeline.worker.fetch_osm_ways", return_value=(None, "offline")),
                mock.patch(
                    "pipeline.worker.fetch_recent_clear_scenes",
                    return_value=[{"scene_id": "S2A_MSIL2A_20261212", "sensing_date": "2026-12-12", "cloud_cover": 5.0}],
                ),
                mock.patch("pipeline.worker.fetch_multiyear_stack", side_effect=fake_stack),
                mock.patch("pipeline.worker.send_telegram_photo", return_value=True) as tg_mock,
                redirect_stdout(stdout_buf),
            ):
                with self.assertRaises(SystemExit) as ctx:
                    run_batch()
                self.assertEqual(ctx.exception.code, 2)

            logs = stdout_buf.getvalue()
            # Public Actions logs must NEVER leak coordinates
            self.assertNotIn("37.8", logs)
            self.assertNotIn("34.5", logs)

            store = PrivateDataStore(tmp)
            state = store.load_state()
            years_key = "-".join(str(y) for y in years)
            # Tile 0 succeeded -> marked processed
            self.assertTrue(store.is_scene_processed(state, f"tile:0:years:{years_key}"))
            # Tile 1 failed with CdseApiError -> NOT marked processed (will retry!)
            self.assertFalse(store.is_scene_processed(state, f"tile:1:years:{years_key}"))
            # Candidates & PNG saved in private repo, and Telegram photo alert triggered
            cands = store.load_candidates()
            self.assertGreaterEqual(len(cands), 1)
            self.assertTrue((Path(tmp) / cands[0]["png_path"]).exists())
            tg_mock.assert_called()

    def test_cloud_mound_hunter_0pu_download_queue_and_fail_closed_retry(self) -> None:
        buf_sc = io.StringIO()
        with redirect_stdout(buf_sc):
            mound_self_check()
        self.assertIn("[SELF_CHECK] cloud_mound_hunter OK", buf_sc.getvalue())

        hint = format_download_hint(38.65, 35.42, cell_code="KAY-B2")
        self.assertIn("kutu", hint)
        self.assertIn("KAY-B2", hint)
        box = download_bbox_for_point(38.65, 35.42, half_km=2.0)
        self.assertLess(box[0], 35.42)
        self.assertGreater(box[2], 35.42)

        with tempfile.TemporaryDirectory() as tmp:
            grid = {
                "provinces": [
                    {
                        "prefix": "KAY",
                        "name": "Kayseri",
                        "cells": [
                            {"code": "KAY-A1", "bbox": [35.30, 38.60, 35.45, 38.75], "status": "PENDING"},
                            {"code": "KAY-A2", "bbox": [35.45, 38.60, 35.60, 38.75], "status": "PENDING"},
                        ],
                    }
                ]
            }
            (Path(tmp) / "coverage_grid.json").write_text(
                __import__("json").dumps(grid), encoding="utf-8"
            )

            fake_mound = {
                "lat": 38.67543,
                "lon": 35.37123,
                "height_m": 8.2,
                "plain_sd_m": 1.1,
                "prominence_z": 7.4,
                "max_slope_deg": 6.5,
                "dome_px": 12,
                "elongation": 1.2,
                "fill_ratio": 0.72,
            }
            fake_audit = {
                "scene_ids": ["S2A_20250815", "S2B_20240820"],
                "n_scenes": 2,
                "n_dry": 4,
                "dry_score": 1.65,
                "bright_core": 0.14,
                "volcanic": False,
                "z5": {"ndmi": -1.8, "bsi": 1.5, "tcb": -0.3, "tcw": -0.9, "vis": 0.2},
                "rgb_u8": np.full((64, 64, 3), 110, dtype=np.uint8),
                "bsi_map": np.zeros((64, 64), dtype=np.float32),
                "ndmi_map": np.zeros((64, 64), dtype=np.float32),
                "dem_map": np.full((32, 32), 1050.0, dtype=np.float32),
            }

            inv_calls = {"n": 0}

            def fake_inventory(_bbox):
                inv_calls["n"] += 1
                # First cell passes inventory; second cell simulates Overpass 502 failure
                if inv_calls["n"] == 1:
                    return [], {"wikidata": "ok", "osm": "ok", "vici": "ok"}
                return [], {"wikidata": "ok", "osm": "HTTP 502", "vici": "ok"}

            stdout_buf = io.StringIO()
            with (
                mock.patch("pipeline.cloud_mound_hunter.find_plain_mounds", return_value=[fake_mound]),
                mock.patch("pipeline.cloud_mound_hunter.fetch_inventory", side_effect=fake_inventory),
                mock.patch(
                    "pipeline.cloud_mound_hunter.landcover_fractions",
                    return_value={"built_frac": 0.0, "tree_frac": 0.0, "water_frac": 0.0, "rural_frac": 1.0},
                ),
                mock.patch("pipeline.cloud_mound_hunter.dem_isolation", return_value=0.92),
                mock.patch("pipeline.cloud_mound_hunter._audit_mound_0pu", return_value=fake_audit),
                mock.patch("pipeline.cloud_mound_hunter.send_telegram_photo", return_value=True) as tg_mock,
                redirect_stdout(stdout_buf),
            ):
                summary = run_cloud_hunt(data_repo_dir=tmp, max_cells=2, dry_run=False)

            logs = stdout_buf.getvalue()
            self.assertIn("[OZET]", logs)
            # Zero coordinates or cell coordinates in public logs
            self.assertNotIn("38.67543", logs)
            self.assertNotIn("35.37123", logs)

            self.assertEqual(summary["cells_scanned"], 1)
            self.assertEqual(summary["cells_retried"], 1)
            self.assertEqual(summary["clear_passes"], 2)
            self.assertEqual(summary["candidates_found"], 1)

            store = PrivateDataStore(tmp)
            state = store.load_state()
            self.assertTrue(store.is_scene_processed(state, "cell:KAY-A1"))
            # KAY-A2 hit OSM failure -> must NOT be marked processed!
            self.assertFalse(store.is_scene_processed(state, "cell:KAY-A2"))

            cands = store.load_candidates()
            self.assertEqual(len(cands), 1)
            self.assertTrue((Path(tmp) / cands[0]["png_path"]).exists())
            dl_queue = __import__("json").loads((Path(tmp) / "download_queue.json").read_text(encoding="utf-8"))
            self.assertEqual(len(dl_queue["items"]), 1)
            self.assertEqual(dl_queue["items"][0]["cell"], "KAY-A1")

            tg_mock.assert_called_once()
            caption = tg_mock.call_args[0][0]
            self.assertIn("KAY-A1", caption)
            self.assertIn("subsurface-ghost-hunter-data", caption)
            self.assertNotIn("38.67543", caption)
            self.assertNotIn("35.37123", caption)

    @staticmethod
    def _grid(tmp: str, *cells: tuple) -> None:
        rows = [{"code": code, "status": status, "bbox": [35.0, 38.0, 35.1, 38.1]} for code, status in cells]
        grid = {"provinces": [{"prefix": "KAY", "province": "Kayseri", "cells": rows}]}
        (Path(tmp) / "coverage_grid.json").write_text(json.dumps(grid), encoding="utf-8")

    def test_surveyed_grid_statuses_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self._grid(tmp, ("A", "DONE"), ("B", "DONE_V81"), ("C", "DEM_DONE"), ("D", "PARTIAL_V81"), ("E", "PENDING"))
            self.assertEqual([c["code"] for c in _load_target_cells(PrivateDataStore(tmp))], ["D", "E"])

    def test_deferred_cell_does_not_block_queue_and_finished_cells_survive_a_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self._grid(tmp, ("A", "PENDING"), ("B", "PENDING"), ("C", "PENDING"))
            seen = []

            def scan(_store, _state, cell, _png, **_kw):
                seen.append(cell["code"])
                if cell["code"] == "A":
                    raise SceneReadError("boom")
                if cell["code"] == "C":
                    raise KeyboardInterrupt  # stands in for a killed job
                return [{"id": "x1", "region": "Kayseri", "kind": "k", "size_label": "s",
                         "confidence_pct": 80, "multi_pass_count": 3}], [{"id": "x1"}], 1

            with (
                mock.patch("pipeline.cloud_mound_hunter._scan_cell", side_effect=scan),
                mock.patch("pipeline.cloud_mound_hunter.send_telegram_photo") as tg,
                redirect_stdout(io.StringIO()),
                self.assertRaises(KeyboardInterrupt),
            ):
                run_cloud_hunt(data_repo_dir=tmp, max_cells=2)

            store = PrivateDataStore(tmp)
            state = store.load_state()
            self.assertEqual(seen, ["A", "B", "C"])
            self.assertTrue(store.is_scene_processed(state, "cell:B"))
            self.assertFalse(store.is_scene_processed(state, "cell:A"))
            self.assertEqual(state["deferred_cells"], {"A": 1})
            self.assertEqual(state["recent_runs"][-1]["tiles_scanned"], 1)
            self.assertEqual([c["id"] for c in store.load_candidates()], ["x1"])
            tg.assert_called_once()

            seen.clear()
            with (
                mock.patch("pipeline.cloud_mound_hunter._scan_cell",
                           side_effect=lambda _s, _st, cell, _p, **_k: seen.append(cell["code"]) or ([], [], 0)),
                redirect_stdout(io.StringIO()),
            ):
                run_cloud_hunt(data_repo_dir=tmp, max_cells=2)
            self.assertEqual(seen, ["C", "A"])  # the deferred cell went to the back
            self.assertEqual(PrivateDataStore(tmp).load_state()["deferred_cells"], {})

    def test_unreadable_sentinel2_is_not_reported_as_no_trace(self) -> None:
        item = {"id": "S2"}
        cases = (
            {"search": mock.Mock(side_effect=OSError)},
            {"search": mock.Mock(return_value=[item]), "read_6band": mock.Mock(side_effect=OSError)},
            {"search": mock.Mock(return_value=[])},
        )
        for patches in cases:
            with mock.patch.multiple("pipeline.cloud_mound_hunter", **patches), self.assertRaises(SceneReadError):
                _audit_mound_0pu(38.0, 35.0)


if __name__ == "__main__":
    unittest.main()
