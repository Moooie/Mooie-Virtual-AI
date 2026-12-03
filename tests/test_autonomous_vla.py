"""Unit Test Suite untuk Autonomous VLA, Parameterized Tools, Atomic Actions, & Gatekeeper.
Menguji arsitektur 100% LLM-driven tanpa nilai statis / loop refleks:
1. LearningStore (SQLite FTS5 persistensi kausalitas & ensiklopedia tanpa auto-seeding).
2. SpatialGroundingEngine (Parameterized perception tools dengan parameter eksplisit dari LLM).
3. Pure Atomic Actions (Validasi ketat, penolakan missing/out-of-range params, multi-aksi berurutan).
4. CognitiveAutonomousAgent (VLM-native tick, zero prompt numbers, parser AST tag, rencana combat LLM).
5. StateGatekeeper (Validasi evidence murni, tidak pernah memilih atau mengeksekusi aksi).
6. game_watcher Dispatcher & Sanitasi Cleaner.
"""

import json
import os
import re
import unittest
from unittest.mock import MagicMock, patch
import cv2
import numpy as np

from modules.cleaner import clean_for_tts, clean_for_display
from modules.game_controller.learning_store import LearningStore
from modules.game_controller.spatial_grounding import SpatialGroundingEngine
from modules.game_controller.actions.atomic import execute_atomic_action, SAFETY_LIMITS
from modules.game_controller.cognitive_agent import (
    CognitiveAutonomousAgent,
    TICK_HISTORY_LIMIT,
)
from game_watcher.game_watcher import _execute_llm_game_action


class TestAutonomousVLA(unittest.TestCase):
    """Pengujian Komprehensif Arsitektur Autonomous VLA & Pure Atomic Primitives."""

    def setUp(self):
        import tempfile
        self._tmp_vla = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.test_db_path = os.path.join(self._tmp_vla.name, "test_game_knowledge.db")
        self.store = LearningStore(db_path=self.test_db_path)
        self.spatial = SpatialGroundingEngine()

    def tearDown(self):
        if hasattr(self, "_tmp_vla") and self._tmp_vla is not None:
            try:
                self._tmp_vla.cleanup()
            except Exception:
                pass

    # -------------------------------------------------------------
    # 1. LEARNING STORE (SQLITE FTS5 TANPA AUTO-SEEDING)
    # -------------------------------------------------------------
    def test_learning_store_save_and_retrieve_rules(self):
        """Memastikan aturan disimpan dan di-retrieve melalui SQLite FTS5."""
        self.store.save_learned_rule(
            ui_or_world_context="overworld shiny_ore",
            causal_rule="Menyerang ore batu mineral dengan Claymore menghancurkannya dalam 3 pukulan.",
            confidence_score=0.92,
        )
        found = self.store.retrieve_rules("ore mineral Claymore")
        self.assertTrue(len(found) > 0)
        self.assertIn("Claymore", found[0]["rule"])
        self.assertAlmostEqual(found[0]["confidence"], 0.92, places=2)

    def test_learning_store_save_and_retrieve_knowledge(self):
        """Memastikan pengetahuan ensiklopedia disimpan dan dicari via FTS5."""
        self.store.save_knowledge("shield_hydro", "Perisai Hydro efektif dipecahkan oleh Dendro.")
        knowledge = self.store.retrieve_knowledge("shield hydro")
        self.assertTrue(len(knowledge) > 0)
        self.assertIn("Dendro", knowledge[0]["content"])

    # -------------------------------------------------------------
    # 2. PARAMETERIZED SPATIAL GROUNDING TOOLS
    # -------------------------------------------------------------
    def test_spatial_tools_required_params_enforced(self):
        """Memastikan semua tool persepsi mewajibkan parameter eksplisit."""
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)

        # 1. ocr tanpa region
        res = self.spatial.run_tool("ocr", frame, {})
        self.assertFalse(res["ok"])
        self.assertIn("Parameter wajib", res["error"])

        # 2. detect_objects tanpa confidence
        res = self.spatial.run_tool("detect_objects", frame, {"region": [0, 0, 100, 100]})
        self.assertFalse(res["ok"])
        self.assertIn("confidence", res["error"])

        # 3. minimap_hazards tanpa parameter lengkap
        res = self.spatial.run_tool("minimap_hazards", frame, {"minimap": [100, 100, 50]})
        self.assertFalse(res["ok"])
        self.assertIn("Parameter wajib", res["error"])

    def test_spatial_tool_frame_delta(self):
        """Memastikan frame_delta menghitung perbedaan frame tanpa ambang keputusan tersembunyi."""
        frame1 = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame2 = frame1.copy()
        res_same = self.spatial.run_tool("frame_delta", frame2, previous_frame=frame1)
        self.assertTrue(res_same["ok"])
        self.assertEqual(res_same["delta"], 0.0)

        frame2[:, 640:] = 255
        res_diff = self.spatial.run_tool("frame_delta", frame2, previous_frame=frame1)
        self.assertTrue(res_diff["ok"])
        self.assertGreater(res_diff["delta"], 0.3)

    def test_spatial_tool_minimap_road(self):
        """Memastikan tool minimap_road memproses garis jalan dengan parameter eksplisit."""
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        # Gambar garis jalan berwarna kuning/tanah pada minimap di [200, 200, radius 80]
        cv2.line(frame, (200, 140), (200, 260), (30, 180, 200), 5)

        params = {
            "minimap": [200, 200, 80],
            "hue_range": [15, 35],
            "sat_min": 100,
            "val_min": 100,
            "min_pixels": 10,
        }
        res = self.spatial.run_tool("minimap_road", frame, params)
        self.assertTrue(res["ok"])
        self.assertIn("road", res)

    # -------------------------------------------------------------
    # 3. PURE ATOMIC ACTIONS & STRICT PARAMETER VALIDATION
    # -------------------------------------------------------------
    def test_atomic_actions_required_params_missing_rejected(self):
        """Memastikan semua aksi atomik menolak eksekusi jika parameter kurang (tanpa fallback)."""
        mock_ctrl = MagicMock()

        # walk tanpa direction atau duration
        succ, desc = execute_atomic_action("walk", {"direction": "forward"}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("duration", desc.lower())

        succ, desc = execute_atomic_action("walk", {"duration": 0.1}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("direction", desc.lower())

        # rotate_camera tanpa dy
        succ, desc = execute_atomic_action("rotate_camera", {"dx": 100}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("dy", desc.lower())

        # press_key tanpa duration
        succ, desc = execute_atomic_action("press_key", {"key": "w"}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("duration", desc.lower())

        # click_xy tanpa button atau duration
        succ, desc = execute_atomic_action("click_xy", {"x": 100, "y": 200}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("button", desc.lower())

        # drag_map tanpa steps
        succ, desc = execute_atomic_action("drag_map", {"dx": 50, "dy": 50}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("steps", desc.lower())

        # wait tanpa duration
        succ, desc = execute_atomic_action("wait", {}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("duration", desc.lower())

        # engage_combat tanpa duration
        succ, desc = execute_atomic_action("engage_combat", {}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("duration", desc.lower())

    def test_atomic_actions_safety_limits_out_of_range_rejected(self):
        """Memastikan nilai di luar batas keselamatan ditolak, bukan di-clamp diam-diam."""
        mock_ctrl = MagicMock()

        # Durasi negatif atau melebihi 60s
        succ, desc = execute_atomic_action("wait", {"duration": -1.0}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("batas keselamatan", desc)

        succ, desc = execute_atomic_action("wait", {"duration": 120.0}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("batas keselamatan", desc)

        # dx melebihi batas 10000
        succ, desc = execute_atomic_action("rotate_camera", {"dx": 99999, "dy": 0}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("batas keselamatan", desc)

        # steps di luar 1..100
        succ, desc = execute_atomic_action("drag_map", {"dx": 10, "dy": 10, "steps": 0}, mock_ctrl)
        self.assertFalse(succ)
        self.assertIn("batas keselamatan", desc)

    def test_atomic_actions_execution_success(self):
        """Memastikan eksekusi aksi atomik berhasil saat semua parameter valid."""
        mock_ctrl = MagicMock()

        # 1. walk
        succ, desc = execute_atomic_action("walk", {"direction": "forward", "duration": 0.05}, mock_ctrl)
        self.assertTrue(succ)
        mock_ctrl.key_down.assert_called_with("w")
        mock_ctrl.key_up.assert_called_with("w")

        # 2. rotate_camera
        succ, desc = execute_atomic_action("rotate_camera", {"dx": 120, "dy": -40}, mock_ctrl)
        self.assertTrue(succ)
        mock_ctrl.move_camera.assert_called_with(dx=120, dy=-40)

        # 3. press_key
        succ, desc = execute_atomic_action("press_key", {"key": "f", "duration": 0.05}, mock_ctrl)
        self.assertTrue(succ)
        mock_ctrl.press_key.assert_called_with("f", duration=0.05)

        # 4. click_xy (validasi terhadap ukuran frame)
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        succ, desc = execute_atomic_action(
            "click_xy",
            {"x": 500, "y": 600, "button": "left", "duration": 0.04},
            mock_ctrl,
            frame=frame,
        )
        self.assertTrue(succ)
        mock_ctrl.click_at.assert_called_with(x=500, y=600, button="left", duration=0.04)

        # 5. drag_map
        succ, desc = execute_atomic_action("drag_map", {"dx": 30, "dy": 20, "steps": 5}, mock_ctrl)
        self.assertTrue(succ)
        mock_ctrl.drag_map_canvas.assert_called_with(dx=30, dy=20, steps=5)

        # 6. zoom_map
        succ, desc = execute_atomic_action("zoom_map", {"direction": "in", "steps": 3}, mock_ctrl)
        self.assertTrue(succ)
        mock_ctrl.scroll_wheel.assert_called_with(direction="in", steps=3)

    # -------------------------------------------------------------
    # 4. COGNITIVE AGENT TICK, AST PARSER & MULTI-ACTION
    # -------------------------------------------------------------
    def test_prompt_instruction_contains_zero_digits(self):
        """Memastikan prompt instruksi tidak memiliki angka satupun."""
        instruction = CognitiveAutonomousAgent.build_instruction()
        digits = re.findall(r"\d", instruction)
        self.assertEqual(len(digits), 0, f"Instruksi mengandung angka: {digits}")

    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_cognitive_agent_sequential_multi_action(self, mock_router):
        """Memastikan balasan dengan beberapa aksi atomik dieksekusi secara berurutan."""
        mock_ctrl = MagicMock()
        mock_safety = MagicMock()
        mock_safety.is_safe_to_act.return_value = True

        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=mock_safety,
        )
        agent.current_goal = "Putar kamera lalu berjalan"
        agent.is_autonomous_active = True

        # Balasan LLM berisi 2 aksi berurutan
        reply = (
            "Arahkan kamera ke kanan lalu melangkah maju. "
            "[action: rotate_camera(dx=150, dy=0)] "
            "[action: walk(direction='forward', duration=0.2)]"
        )
        mock_resp = MagicMock()
        mock_resp.choices = [MagicMock(message=MagicMock(content=reply))]
        mock_router.chat.completions.create.return_value = mock_resp

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        res = agent.step_tick(manual_frame=frame)

        self.assertEqual(res["status"], "stepped")
        self.assertEqual(len(res["actions"]), 2)
        self.assertEqual(res["actions"][0]["action"], "rotate_camera")
        self.assertEqual(res["actions"][1]["action"], "walk")
        mock_ctrl.move_camera.assert_called_with(dx=150, dy=0)
        mock_ctrl.key_down.assert_called_with("w")
        mock_ctrl.key_up.assert_called_with("w")

    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_cognitive_agent_combat_plan_and_execution(self, mock_router):
        """Memastikan blok combat_plan dari LLM disimpan lalu diputar ulang melalui engage_combat."""
        mock_ctrl = MagicMock()
        from modules.game_controller.genshin_combat import GenshinCombatEngine
        combat = GenshinCombatEngine(controller=mock_ctrl)

        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=MagicMock(),
            combat_engine=combat,
            safety_guard=MagicMock(),
        )
        agent.current_goal = "Kalahkan monster"
        agent.is_autonomous_active = True

        reply = (
            "Rencana rotasi serang musuh.\n"
            "[combat_plan]\n"
            '{"steps": ['
            '  {"action": "press_key", "args": {"key": "e", "duration": 0.05}},'
            '  {"action": "click_xy", "args": {"x": 640, "y": 360, "button": "left", "duration": 0.04}}'
            ']}\n'
            "[/combat_plan]\n"
            "[action: engage_combat(duration=2.0)]"
        )
        mock_resp = MagicMock()
        mock_resp.choices = [MagicMock(message=MagicMock(content=reply))]
        mock_router.chat.completions.create.return_value = mock_resp

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        res = agent.step_tick(manual_frame=frame)

        self.assertEqual(res["status"], "stepped")
        self.assertEqual(res["action"], "engage_combat")
        self.assertEqual(len(combat.plan), 2)
        mock_ctrl.press_key.assert_called_with("e", duration=0.05)
        mock_ctrl.click_at.assert_called_with(x=640, y=360, button="left", duration=0.04)

    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_cognitive_agent_optional_observation_tool(self, mock_router):
        """Memastikan tag [observe: ...] mencatat hasil pengamatan untuk denyut berikutnya."""
        mock_ctrl = MagicMock()
        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.current_goal = "Periksa delta layar"
        agent.is_autonomous_active = True

        reply = "Minta cek delta visual. [observe: frame_delta()]"
        mock_resp = MagicMock()
        mock_resp.choices = [MagicMock(message=MagicMock(content=reply))]
        mock_router.chat.completions.create.return_value = mock_resp

        frame1 = np.zeros((720, 1280, 3), dtype=np.uint8)
        agent.last_frame = frame1
        res = agent.step_tick(manual_frame=frame1)

        self.assertEqual(res["status"], "observed")
        self.assertEqual(len(agent.last_observation), 1)
        self.assertEqual(agent.last_observation[0]["tool"], "frame_delta")

    # -------------------------------------------------------------
    # 5. STATE GATEKEEPER VALIDATION (EVIDENCE ONLY, NO ACTIONS)
    # -------------------------------------------------------------
    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_gatekeeper_rejects_empty_evidence(self, mock_router):
        """Gatekeeper menolak klaim selesai tanpa bukti pengamatan visual."""
        mock_ctrl = MagicMock()
        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.current_goal = "Ambil bunga"
        agent.is_autonomous_active = True

        mock_resp = MagicMock()
        mock_resp.choices = [
            MagicMock(message=MagicMock(content="Sudah selesai! [goal_reached: Selesai]"))
        ]
        mock_router.chat.completions.create.return_value = mock_resp

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        res = agent.step_tick(manual_frame=frame)

        self.assertEqual(res["status"], "goal_rejected")
        self.assertFalse(res["goal_reached"])
        self.assertIn("evidence", res["reason"].lower())
        mock_ctrl.press_key.assert_not_called()

    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_gatekeeper_rejects_concurrent_action_or_observe(self, mock_router):
        """Gatekeeper menolak klaim jika digabung dengan aksi atau observasi lain."""
        mock_ctrl = MagicMock()
        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.current_goal = "Bicara NPC"
        agent.is_autonomous_active = True

        # Gabungan aksi dan klaim selesai
        mock_resp = MagicMock()
        mock_resp.choices = [
            MagicMock(message=MagicMock(
                content="[evidence: NPC hilang] [goal_reached: Selesai] [action: wait(duration=0.5)]"
            ))
        ]
        mock_router.chat.completions.create.return_value = mock_resp

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        res = agent.step_tick(manual_frame=frame)

        self.assertEqual(res["status"], "goal_rejected")
        self.assertFalse(res["goal_reached"])
        mock_ctrl.press_key.assert_not_called()

    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_gatekeeper_accepts_clean_evidence_and_records_learning(self, mock_router):
        """Gatekeeper menyetujui klaim berbukti, menyelesaikan sesi, dan mencatat kausalitas."""
        mock_ctrl = MagicMock()
        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.learning_store = self.store
        agent.current_goal = "Buka map dan teleport"
        agent.is_autonomous_active = True

        mock_resp = MagicMock()
        mock_resp.choices = [
            MagicMock(message=MagicMock(
                content="Karakter berada di kota Mondstadt. [evidence: Gerbang Mondstadt dan party HUD terlihat] [goal_reached: Teleport selesai]"
            ))
        ]
        mock_router.chat.completions.create.return_value = mock_resp

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        res = agent.step_tick(manual_frame=frame)

        self.assertEqual(res["status"], "success")
        self.assertTrue(res["goal_reached"])
        self.assertIsNone(agent.current_goal)
        self.assertFalse(agent.is_autonomous_active)

    # -------------------------------------------------------------
    # 6. DISPATCHER GAME WATCHER & CLEANER SANITATION
    # -------------------------------------------------------------
    @patch("game_watcher.game_watcher.genshin_agent")
    def test_game_watcher_executes_atomic_actions_with_params(self, mock_agent):
        """Memastikan game_watcher meneruskan parameter aksi atomik ke execute_atomic_action."""
        mock_agent.controller = MagicMock()
        mock_agent.combat = MagicMock()

        reply = "[motion: talk] Menekan tombol interaksi. [action: press_key(key='f', duration=0.08)]"
        _execute_llm_game_action(reply)
        mock_agent.controller.press_key.assert_called_with("f", duration=0.08)

    def test_clean_goal_tags_from_tts_and_display(self):
        """Memastikan tag [goal: ...], [evidence: ...], [goal_reached: ...] dibersihkan dari TTS."""
        raw = (
            "[motion: happy] Siap! [goal: Teleport] "
            "[evidence: Karakter di daratan] [goal_reached: Tiba di tujuan]"
        )
        tts_clean = clean_for_tts(raw)
        self.assertNotIn("goal:", tts_clean)
        self.assertNotIn("evidence:", tts_clean)
        self.assertNotIn("goal_reached:", tts_clean)
        self.assertIn("Siap", tts_clean)

        disp_clean = clean_for_display(raw)
        self.assertNotIn("goal:", disp_clean)
        self.assertNotIn("evidence:", disp_clean)
        self.assertNotIn("goal_reached:", disp_clean)
        self.assertIn("Siap", disp_clean)


class TestSelfCorrectionTools(unittest.TestCase):
    """Pengujian validasi klik, alat warna, koreksi mandiri, dan kalibrasi eksplisit."""

    def setUp(self):
        import tempfile
        self._tmp_cal = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.spatial = SpatialGroundingEngine()
        self.frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        self.db_path = os.path.join(self._tmp_cal.name, "test_calibration_store.db")

    def tearDown(self):
        if hasattr(self, "_tmp_cal") and self._tmp_cal is not None:
            try:
                self._tmp_cal.cleanup()
            except Exception:
                pass

    def _make_agent(self):
        ctrl = MagicMock()
        agent = CognitiveAutonomousAgent(
            controller=ctrl,
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.learning_store = LearningStore(db_path=self.db_path)
        agent.current_goal = "Uji koreksi"
        agent.is_autonomous_active = True
        return agent, ctrl

    # 1. VALIDASI KLIK TERHADAP FRAME
    def test_click_xy_rejects_out_of_frame_coordinates(self):
        ctrl = MagicMock()
        ok, message = execute_atomic_action(
            "click_xy",
            {"x": 5000, "y": 100, "button": "left", "duration": 0.04},
            ctrl,
            frame=self.frame,
        )
        self.assertFalse(ok)
        self.assertIn("di luar frame", message)

        ok, message = execute_atomic_action(
            "click_xy",
            {"x": 100, "y": 5000, "button": "left", "duration": 0.04},
            ctrl,
            frame=self.frame,
        )
        self.assertFalse(ok)
        self.assertIn("di luar frame", message)

        ok, message = execute_atomic_action(
            "click_xy",
            {"x": 100, "y": 100, "button": "left", "duration": 0.04},
            ctrl,
        )
        self.assertFalse(ok)
        self.assertIn("Frame layar", message)
        ctrl.click_at.assert_not_called()

    # 2. TOOL WARNA
    def test_color_palette_and_color_mask_stats(self):
        frame = np.zeros((200, 200, 3), dtype=np.uint8)
        frame[:, :100] = (0, 0, 255)
        frame[:, 100:] = (0, 255, 0)

        palette = self.spatial.run_tool(
            "color_palette",
            frame,
            {"region": [0, 0, 200, 200], "clusters": 2, "sample_step": 2},
        )
        self.assertTrue(palette["ok"])
        self.assertEqual(len(palette["palette"]), 2)
        self.assertAlmostEqual(
            sum(item["coverage"] for item in palette["palette"]), 1.0, places=2
        )

        stats = self.spatial.run_tool(
            "color_mask_stats",
            frame,
            {
                "region": [0, 0, 200, 200],
                "hue_range": [0, 10],
                "sat_min": 100,
                "val_min": 100,
                "min_pixels": 10,
            },
        )
        self.assertTrue(stats["ok"])
        self.assertGreater(stats["coverage"], 0.4)
        self.assertGreaterEqual(stats["blob_count"], 1)

    def test_minimap_palette_ignores_pixels_outside_circle(self):
        frame = np.zeros((400, 400, 3), dtype=np.uint8)
        cv2.circle(frame, (200, 200), 50, (0, 0, 255), -1)
        frame[0:10, 0:10] = (255, 255, 255)

        result = self.spatial.run_tool(
            "minimap_palette",
            frame,
            {"minimap": [200, 200, 50], "clusters": 1, "sample_step": 2},
        )
        self.assertTrue(result["ok"])
        self.assertGreater(result["palette"][0]["bgr"][2], 200)

    # 3. GRID, CROP, ANCHOR, POINT OFFSET, REGION DELTA
    def test_grid_crop_anchor_point(self):
        grid = self.spatial.run_tool(
            "grid",
            self.frame,
            {"spacing": 100, "label_every": 1, "mark_last_click": False},
        )
        self.assertTrue(grid["ok"])
        self.assertEqual(grid["image"].shape, self.frame.shape)
        self.assertEqual(grid["image_role"], "frame")

        crop = self.spatial.run_tool(
            "crop",
            self.frame,
            {
                "region": [0, 0, 200, 100],
                "scale": 2,
                "grid_spacing": 50,
                "mark_last_click": False,
            },
        )
        self.assertTrue(crop["ok"])
        self.assertEqual(crop["image"].shape[:2], (200, 400))
        self.assertEqual(crop["offset"], [0, 0])

        anchor = self.spatial.run_tool(
            "anchor_point", self.frame, {"ratios": [0.5, 0.5]}
        )
        self.assertEqual(anchor["point"], [640, 360])

    def test_grid_crop_require_params_and_draw_crosshair(self):
        missing = self.spatial.run_tool("grid", self.frame, {"spacing": 100})
        self.assertFalse(missing["ok"])
        self.assertIn("label_every", missing["error"])

        crop = self.spatial.run_tool(
            "crop",
            self.frame,
            {
                "region": [0, 0, 100, 100],
                "scale": 2,
                "grid_spacing": 25,
                "mark_last_click": True,
            },
            last_click={"x": 50, "y": 50},
        )
        self.assertTrue(crop["ok"])
        self.assertTrue(crop["crosshair"])

    def test_point_offset_math(self):
        result = self.spatial.run_tool(
            "point_offset",
            self.frame,
            {"from_x": 1700, "from_y": 1000, "to_x": 1776, "to_y": 1019},
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["delta"], [76.0, 19.0])
        self.assertEqual(result["target"], [1776, 1019])
        self.assertAlmostEqual(result["distance"], 78.34, places=1)

    def test_region_delta_detects_change(self):
        previous = np.zeros((720, 1280, 3), dtype=np.uint8)
        same = self.spatial.run_tool(
            "region_delta",
            previous.copy(),
            {"region": [0, 0, 100, 100], "pixel_threshold": 10},
            previous_frame=previous,
        )
        self.assertTrue(same["ok"])
        self.assertEqual(same["changed_ratio"], 0.0)

        changed = previous.copy()
        changed[0:100, 0:100] = 255
        result = self.spatial.run_tool(
            "region_delta",
            changed,
            {"region": [0, 0, 100, 100], "pixel_threshold": 10},
            previous_frame=previous,
        )
        self.assertTrue(result["ok"])
        self.assertAlmostEqual(result["changed_ratio"], 1.0, places=3)

    # 4. PENGAMATAN PENDING
    def test_crop_pending_image_sent_on_next_tick(self):
        agent, _ = self._make_agent()
        seen_extra = []

        def fake_vlm(prompt, frame, extra_images=None):
            seen_extra.append(len(extra_images or []))
            if len(seen_extra) == 1:
                return "[observe: crop(region=[0, 0, 100, 100], scale=2, grid_spacing=50, mark_last_click=False)]"
            return "[action: wait(duration=0.01)]"

        agent.query_vlm_vision = fake_vlm
        agent.step_tick(manual_frame=self.frame)
        self.assertEqual(len(agent._pending_images), 1)

        agent.step_tick(manual_frame=self.frame)
        self.assertEqual(seen_extra, [0, 1])
        self.assertEqual(agent._pending_images, [])

    # 5. PENGAMAN KLIK IDENTIK
    def test_identical_click_guard_and_observation_reset(self):
        agent, ctrl = self._make_agent()
        replies = [
            "[action: click_xy(x=100, y=100, button='left', duration=0.04)]",
            "[action: click_xy(x=100, y=100, button='left', duration=0.04)]",
            "[observe: frame_delta()]",
            "[action: click_xy(x=100, y=100, button='left', duration=0.04)]",
        ]
        agent.query_vlm_vision = lambda prompt, frame, extra_images=None: replies.pop(0)

        first = agent.step_tick(manual_frame=self.frame)
        self.assertTrue(first["actions"][0]["success"])

        second = agent.step_tick(manual_frame=self.frame)
        self.assertFalse(second["actions"][0]["success"])
        self.assertIn("identik", second["actions"][0]["desc"])
        self.assertEqual(ctrl.click_at.call_count, 1)

        agent.step_tick(manual_frame=self.frame)
        self.assertIsNone(agent._last_atomic_action)

        fourth = agent.step_tick(manual_frame=self.frame)
        self.assertTrue(fourth["actions"][0]["success"])
        self.assertEqual(ctrl.click_at.call_count, 2)

    # 6. TAG TANPA KUTIP DAN TAG RUSAK
    def test_unquoted_text_args_are_accepted(self):
        args, error = CognitiveAutonomousAgent._parse_args(
            "x=998, y=513, button=left, duration=0.1"
        )
        self.assertIsNone(error)
        self.assertEqual(args["button"], "left")
        self.assertEqual(args["x"], 998)

        args, error = CognitiveAutonomousAgent._parse_args("key=m, duration=0.1")
        self.assertIsNone(error)
        self.assertEqual(args["key"], "m")

        args, error = CognitiveAutonomousAgent._parse_args(
            "direction=forward, duration=0.2"
        )
        self.assertIsNone(error)
        self.assertEqual(args["direction"], "forward")

        args, error = CognitiveAutonomousAgent._parse_args("button=left right")
        self.assertIsNotNone(error)

    def test_unquoted_click_is_executed(self):
        agent, ctrl = self._make_agent()
        agent.query_vlm_vision = lambda prompt, frame, extra_images=None: (
            "[action: click_xy(x=100, y=100, button=left, duration=0.04)]"
        )
        result = agent.step_tick(manual_frame=self.frame)
        self.assertEqual(result["status"], "stepped")
        self.assertTrue(result["actions"][0]["success"])
        self.assertEqual(result["actions"][0]["args"]["button"], "left")
        ctrl.click_at.assert_called_once()

    def test_invalid_tag_does_not_discard_valid_action(self):
        agent, ctrl = self._make_agent()
        agent.query_vlm_vision = lambda prompt, frame, extra_images=None: (
            "[action: walk(direction=forward, duration=0.01)] "
            "[action: press_key(key='f', duration=(0.05]"
        )
        result = agent.step_tick(manual_frame=self.frame)
        self.assertEqual(result["status"], "stepped")
        self.assertEqual(result["actions"][0]["action"], "walk")
        self.assertTrue(result["parse_errors"])
        ctrl.key_down.assert_called_with("w")

    def test_json_booleans_are_accepted(self):
        args, error = CognitiveAutonomousAgent._parse_args(
            "region=[960, 540, 1070, 650], scale=6, grid_spacing=50, mark_last_click=true"
        )
        self.assertIsNone(error)
        self.assertIs(args["mark_last_click"], True)

        args, error = CognitiveAutonomousAgent._parse_args(
            "spacing=100, label_every=1, mark_last_click=false"
        )
        self.assertIsNone(error)
        self.assertIs(args["mark_last_click"], False)

        crop = self.spatial.run_tool(
            "crop",
            self.frame,
            {
                "region": [960, 540, 1070, 650],
                "scale": 6,
                "grid_spacing": 50,
                "mark_last_click": True,
            },
        )
        self.assertTrue(crop["ok"])
        self.assertEqual(crop["image_role"], "crop")

    def test_crop_observation_succeeds_with_json_boolean(self):
        agent, _ = self._make_agent()
        agent.query_vlm_vision = lambda prompt, frame, extra_images=None: (
            "[observe: crop(region=[100, 100, 200, 200], scale=2, "
            "grid_spacing=25, mark_last_click=false)]"
        )
        result = agent.step_tick(manual_frame=self.frame)
        self.assertEqual(result["status"], "observed")
        self.assertTrue(result["observations"][0]["result"]["ok"])
        self.assertEqual(len(agent._pending_images), 1)

    # 6. RIWAYAT TICK
    def test_tick_history_is_recorded_and_bounded(self):
        """Memastikan setiap tick tercatat dan riwayat dibatasi oleh ring buffer."""
        agent, _ = self._make_agent()
        agent.query_vlm_vision = lambda prompt, frame, extra_images=None: (
            "[action: wait(duration=0.01)]"
        )

        for _ in range(TICK_HISTORY_LIMIT + 2):
            agent.step_tick(manual_frame=self.frame)

        self.assertEqual(len(agent._tick_history), TICK_HISTORY_LIMIT)
        self.assertEqual(agent._tick_history[-1]["tick"], TICK_HISTORY_LIMIT + 2)
        self.assertEqual(agent._tick_history[-1]["actions"][0]["name"], "wait")

    def test_tick_history_reset_on_new_goal(self):
        """Memastikan riwayat tidak menyeberang ke tujuan otonom berikutnya."""
        agent, _ = self._make_agent()
        agent.debug_viewer = MagicMock()
        agent.query_vlm_vision = lambda prompt, frame, extra_images=None: (
            "[action: wait(duration=0.01)]"
        )
        agent.step_tick(manual_frame=self.frame)
        self.assertTrue(agent._tick_history)

        with patch.object(agent, "_autonomous_worker", return_value=None):
            agent.set_goal("Berada di region Fontaine")

        self.assertEqual(agent._tick_history, [])
        self.assertEqual(agent._tick_index, 0)

    def test_build_observation_includes_tick_history_and_successful_action(self):
        """Memastikan prompt berikutnya memuat riwayat tick dan aksi yang sudah berhasil."""
        agent, _ = self._make_agent()
        replies = [
            "[action: click_xy(x=100, y=100, button='left', duration=0.04)]",
            "[observe: frame_delta()]",
        ]
        agent.query_vlm_vision = lambda prompt, frame, extra_images=None: replies.pop(0)

        agent.step_tick(manual_frame=self.frame)
        agent.step_tick(manual_frame=self.frame)
        observation = agent.build_observation(self.frame)

        self.assertIn("Riwayat tick", observation)
        self.assertIn("Aksi berhasil terakhir", observation)
        self.assertIn("click_xy", observation)

    def test_idle_tick_not_recorded(self):
        """Memastikan tick tanpa tujuan aktif tidak mengotori riwayat."""
        agent, _ = self._make_agent()
        agent.current_goal = None

        result = agent.step_tick(manual_frame=self.frame)

        self.assertEqual(result["status"], "idle")
        self.assertEqual(agent._tick_history, [])

    # 7. KALIBRASI EKSPLISIT DENGAN SIDIK JARI
    def test_calibration_requires_evidence_and_reports_mismatch(self):
        agent, _ = self._make_agent()
        missing = agent._execute_tool(
            "save_calibration",
            {
                "name": "map_star",
                "ratios": [0.925, 0.944],
                "screen_width": 1920,
                "screen_height": 1080,
                "window_width": 1920,
                "window_height": 1080,
                "confidence": 0.9,
            },
            self.frame,
        )
        self.assertFalse(missing["ok"])
        self.assertIn("evidence", missing["error"])

        saved = agent._execute_tool(
            "save_calibration",
            {
                "name": "map_star",
                "ratios": [0.925, 0.944],
                "screen_width": 1920,
                "screen_height": 1080,
                "window_width": 1920,
                "window_height": 1080,
                "evidence": "drawer region terbuka",
                "confidence": 0.9,
            },
            self.frame,
        )
        self.assertTrue(saved["ok"])

        loaded = agent._execute_tool(
            "load_calibration",
            {
                "name": "map_star",
                "screen_width": 2560,
                "screen_height": 1440,
                "window_width": 2560,
                "window_height": 1440,
            },
            self.frame,
        )
        self.assertTrue(loaded["found"])
        self.assertFalse(loaded["screen_match"])
        self.assertFalse(loaded["window_match"])

        observation = agent.build_observation(self.frame)
        self.assertNotIn("map_star", observation)
        self.assertNotIn("calibration", observation)


if __name__ == "__main__":
    unittest.main()
