"""Dry-run validation suite for VLM-native autonomous VLA and evidence-based gatekeeper.
Runs against real captured Genshin Impact screenshots and synthetic frames.
"""

import os
import re
import unittest
from unittest.mock import MagicMock, patch
import cv2
import numpy as np

from modules.game_controller.spatial_grounding import SpatialGroundingEngine
from modules.game_controller.cognitive_agent import CognitiveAutonomousAgent
from modules.game_controller.learning_store import LearningStore
from modules.game_controller.debug_viewer import DebugViewer, get_debug_viewer
from modules.game_controller.virtual_controller import VirtualController


class TestDryrunAutonomousVLA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        cls._tmp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.spatial = SpatialGroundingEngine()
        cls.db_path = os.path.join(cls._tmp_dir.name, "test_dryrun_store.db")
        cls.store = LearningStore(db_path=cls.db_path)

        screenshot_dir = os.getenv("MOOIE_TEST_SCREENSHOT_DIR", "")
        cls.real_screenshots = {
            "dialog_choices": os.path.join(screenshot_dir, "dialog_choices.png") if screenshot_dir else "",
            "dialog_subtitle": os.path.join(screenshot_dir, "dialog_subtitle.png") if screenshot_dir else "",
            "overworld_mint_far": os.path.join(screenshot_dir, "overworld_mint_far.png") if screenshot_dir else "",
            "overworld_mint_near": os.path.join(screenshot_dir, "overworld_mint_near.png") if screenshot_dir else "",
        }

    @classmethod
    def tearDownClass(cls):
        if os.path.exists(cls.db_path):
            try:
                os.remove(cls.db_path)
            except OSError:
                pass

    def _load_real_frame(self, key: str) -> np.ndarray:
        path = self.real_screenshots[key]
        self.assertTrue(os.path.exists(path), f"File screenshot tidak ditemukan: {path}")
        img = cv2.imread(path)
        self.assertIsNotNone(img, f"Gagal membaca gambar: {path}")
        return img[:, :1920]

    # 1. VALIDASI PROMPT INSTRUCTION (BEBAS ANGKA / DIGIT-FREE)
    def test_prompt_instruction_zero_digits(self):
        """Memastikan blok instruksi sistem sama sekali tidak mengandung angka."""
        instruction = CognitiveAutonomousAgent.build_instruction()
        digits_found = re.findall(r"\d", instruction)
        self.assertEqual(
            len(digits_found),
            0,
            f"Instruksi prompt tidak boleh mengandung angka, tetapi ditemukan: {digits_found}"
        )

    # 2. VLM-NATIVE TICK DENGAN TANGKAPAN LAYAR LENGKAP
    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_vlm_native_tick_sends_screenshot(self, mock_router):
        """Memastikan setiap tick mengirim screenshot ke VLM tanpa intervensi detektor otomatis."""
        mock_ctrl = MagicMock()
        mock_sc = MagicMock()
        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=mock_sc,
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.learning_store = self.store
        agent.current_goal = "Dekati NPC"
        agent.is_autonomous_active = True

        mock_resp = MagicMock()
        mock_resp.choices = [
            MagicMock(message=MagicMock(content="Maju ke depan. [action: walk(direction='forward', duration=0.5)]"))
        ]
        mock_router.chat.completions.create.return_value = mock_resp

        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        res = agent.step_tick(manual_frame=frame)

        self.assertEqual(res["status"], "stepped")
        self.assertEqual(res["action"], "walk")
        self.assertEqual(res["args"]["duration"], 0.5)
        mock_ctrl.key_down.assert_called_with("w")
        mock_ctrl.key_up.assert_called_with("w")
        mock_router.chat.completions.create.assert_called_once()

    # 3. PENANGANAN LOADING SCREEN DIPUTUSKAN OLEH LLM (BUKAN REFLEKS OTOMATIS)
    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_loading_screen_action_decided_by_llm(self, mock_router):
        """Memastikan durasi menunggu pada loading screen ditentukan oleh LLM."""
        mock_ctrl = MagicMock()
        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.current_goal = "Tunggu teleportasi"
        agent.is_autonomous_active = True

        mock_resp = MagicMock()
        mock_resp.choices = [
            MagicMock(message=MagicMock(content="Layar sedang memuat. [action: wait(duration=1.75)]"))
        ]
        mock_router.chat.completions.create.return_value = mock_resp

        loading_frame = np.full((1080, 1920, 3), 16, dtype=np.uint8)
        res = agent.step_tick(manual_frame=loading_frame)

        self.assertEqual(res["status"], "stepped")
        self.assertEqual(res["action"], "wait")
        self.assertEqual(res["args"]["duration"], 1.75)
        self.assertFalse(res["goal_reached"])

    # 4. GATEKEEPER MENOLAK KLAIM TANPA EVIDENCE
    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_gatekeeper_rejects_without_evidence(self, mock_router):
        """Memastikan gatekeeper menolak goal_reached jika tidak ada tag evidence."""
        mock_ctrl = MagicMock()
        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.current_goal = "Ambil item"
        agent.is_autonomous_active = True

        mock_resp = MagicMock()
        mock_resp.choices = [
            MagicMock(message=MagicMock(content="Saya rasa sudah selesai. [goal_reached: Item berhasil diambil]"))
        ]
        mock_router.chat.completions.create.return_value = mock_resp

        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        res = agent.step_tick(manual_frame=frame)

        self.assertEqual(res["status"], "goal_rejected")
        self.assertFalse(res["goal_reached"])
        self.assertIn("evidence", res["reason"].lower())
        # Pastikan gatekeeper sama sekali tidak mengeksekusi aksi apapun
        mock_ctrl.press_key.assert_not_called()
        mock_ctrl.click_at.assert_not_called()

    # 5. GATEKEEPER MENOLAK KLAIM DENGAN AKSI SERENTAK
    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_gatekeeper_rejects_concurrent_action(self, mock_router):
        """Memastikan gatekeeper menolak goal_reached jika disertai tag aksi pada balasan yang sama."""
        mock_ctrl = MagicMock()
        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.current_goal = "Selesaikan quest"
        agent.is_autonomous_active = True

        mock_resp = MagicMock()
        mock_resp.choices = [
            MagicMock(message=MagicMock(
                content="[evidence: NPC tersenyum] [goal_reached: Selesai] [action: walk(direction='forward', duration=0.2)]"
            ))
        ]
        mock_router.chat.completions.create.return_value = mock_resp

        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        res = agent.step_tick(manual_frame=frame)

        self.assertEqual(res["status"], "goal_rejected")
        self.assertFalse(res["goal_reached"])
        mock_ctrl.key_down.assert_not_called()

    # 6. GATEKEEPER MENOLAK KLAIM SETELAH AKSI GAGAL TANPA OBSERVASI BARU
    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_gatekeeper_rejects_after_failed_action(self, mock_router):
        """Memastikan gatekeeper menolak goal_reached jika aksi sebelumnya gagal tanpa ada pengamatan baru."""
        mock_ctrl = MagicMock()
        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.current_goal = "Lompat ke platform"
        agent.is_autonomous_active = True
        agent._last_action_failed = True  # Status aksi gagal tersimpan

        mock_resp = MagicMock()
        mock_resp.choices = [
            MagicMock(message=MagicMock(
                content="[evidence: Berada di platform] [goal_reached: Tiba di platform]"
            ))
        ]
        mock_router.chat.completions.create.return_value = mock_resp

        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        res = agent.step_tick(manual_frame=frame)

        self.assertEqual(res["status"], "goal_rejected")
        self.assertFalse(res["goal_reached"])
        self.assertIn("gagal", res["reason"].lower())

    # 7. GATEKEEPER MENERIMA KLAIM DENGAN EVIDENCE VALID
    @patch("modules.game_controller.cognitive_agent.router_client")
    def test_gatekeeper_accepts_valid_evidence(self, mock_router):
        """Memastikan gatekeeper menerima goal_reached bila disertai evidence yang jelas tanpa aksi sampingan."""
        mock_ctrl = MagicMock()
        agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )
        agent.learning_store = self.store
        agent.current_goal = "Bicara dengan NPC"
        agent.is_autonomous_active = True

        mock_resp = MagicMock()
        mock_resp.choices = [
            MagicMock(message=MagicMock(
                content="Dialog telah selesai dan karakter kembali di overworld. [evidence: Dialog subtitle hilang dan party HUD terlihat] [goal_reached: Percakapan dengan NPC selesai]"
            ))
        ]
        mock_router.chat.completions.create.return_value = mock_resp

        frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        res = agent.step_tick(manual_frame=frame)

        self.assertEqual(res["status"], "success")
        self.assertTrue(res["goal_reached"])
        self.assertEqual(res["evidence"], "Dialog subtitle hilang dan party HUD terlihat")
        self.assertIsNone(agent.current_goal)
        self.assertFalse(agent.is_autonomous_active)

    # 8. VALIDASI PARAMETERIZED SPATIAL TOOLS
    def test_parameterized_spatial_tools_validation(self):
        """Memastikan SpatialGroundingEngine menolak eksekusi tool jika parameter kurang atau di luar batas."""
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)

        # 1. OCR tanpa parameter region
        res_ocr = self.spatial.run_tool("ocr", frame, {})
        self.assertFalse(res_ocr["ok"])
        self.assertIn("Parameter wajib belum diisi", res_ocr["error"])

        # 2. match_icon tanpa threshold
        res_icon = self.spatial.run_tool("match_icon", frame, {"template_path": "a.png", "region": [0, 0, 100, 100], "max_matches": 5})
        self.assertFalse(res_icon["ok"])
        self.assertIn("threshold", res_icon["error"])

        # 3. frame_delta berhasil
        prev = np.zeros((720, 1280, 3), dtype=np.uint8)
        res_delta = self.spatial.run_tool("frame_delta", frame, previous_frame=prev)
        self.assertTrue(res_delta["ok"])
        self.assertEqual(res_delta["delta"], 0.0)

    # 9. VALIDASI VISUAL DEBUGGER LIFECYCLE
    def test_debug_viewer_lifecycle(self):
        """Verifikasi siklus hidup start, update, clear, dan stop pada DebugViewer."""
        viewer = DebugViewer(enabled=True)
        self.assertFalse(viewer.is_active())

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        viewer.update(frame, nodes=[], state="VLM", last_action="walk()", delta_score=0.1)
        self.assertTrue(viewer.is_active())

        viewer.clear()
        with viewer._lock:
            self.assertIsNone(viewer._latest_data)

        viewer.stop()
        self.assertFalse(viewer.is_active())

    # 10. VALIDASI PERSISTENSI GAME KNOWLEDGE
    def test_learning_store_persists_knowledge(self):
        """Verifikasi penyimpanan dan pengambilan pengetahuan tanpa seed otomatis."""
        fact_topic = "teleport_waypoint_mechanics"
        fact_content = "Waypoint harus dibuka dengan menekan tombol F saat berada di dekatnya."
        self.store.save_knowledge(fact_topic, fact_content)

        retrieved = self.store.retrieve_knowledge("teleport waypoint mechanics")
        self.assertTrue(len(retrieved) > 0)
        self.assertTrue(any("tombol F" in k["content"] for k in retrieved))

    # 11. VALIDASI MULTI-MONITOR OFFSET VIRTUAL CONTROLLER
    def test_virtual_controller_multi_monitor_offset(self):
        """Verifikasi perhitungan offset koordinat multi-monitor pada VirtualController."""
        ctrl = VirtualController(dry_run=True)
        ctrl.set_window_offset(1920, 100)
        self.assertEqual(ctrl.window_offset_x, 1920)
        self.assertEqual(ctrl.window_offset_y, 100)


if __name__ == "__main__":
    unittest.main()
