"""Rangkaian Unit Test Komprehensif untuk Mooie Game Controller (Genshin Impact).
Menguji:
1. Virtual Controller & Emergency Release
2. Screen Capture ROI & Window Bounds
3. Safety Guard & Emergency Killswitch
4. Genshin Vision HUD Perception (HSV Burst, Skill, HP Bar)
5. Combat Engine LLM Plan Replay & Validation
6. Game Agent Orchestration & Vocal Sync
7. Custom Team Builder LLM Validation
8. Cognitive VLA Agent Pure Atomic Dispatch & Party Composition Tool
"""

import time
import unittest
from unittest.mock import MagicMock, patch
import cv2
import numpy as np

from modules.game_controller.virtual_controller import VirtualController
from modules.game_controller.screen_capture import ScreenCapture
from modules.game_controller.safety_guard import SafetyGuard
from modules.game_controller.genshin_vision import GenshinVisionDetector
from modules.game_controller.genshin_combat import GenshinCombatEngine
from modules.game_controller.custom_team import CustomTeamBuilder, TeamComposition
from modules.game_controller.cognitive_agent import CognitiveAutonomousAgent
from modules.game_controller.game_agent import GenshinGameAgent


class TestGameController(unittest.TestCase):
    """Rangkaian pengujian terpadu subsistem automasi game."""

    def test_01_virtual_controller_safe_init_and_keys(self):
        """Memastikan Virtual Controller terinisialisasi dalam mode aman dan melacak tombol aktif."""
        ctrl = VirtualController(mode="keyboard", dry_run=True)
        self.assertEqual(ctrl.mode, "keyboard")
        self.assertEqual(len(ctrl.active_keys), 0)

        # Uji pelacakan tombol & rilis darurat
        ctrl.active_keys.add("w")
        ctrl.active_keys.add("shift")
        ctrl.active_mouse_buttons.add("left")
        self.assertEqual(len(ctrl.active_keys), 2)

        ctrl.emergency_release_all()
        self.assertEqual(len(ctrl.active_keys), 0)
        self.assertEqual(len(ctrl.active_mouse_buttons), 0)

    def test_02_safety_guard_killswitch(self):
        """Memastikan Emergency Killswitch memutus aksi seketika."""
        ctrl = VirtualController(mode="keyboard", dry_run=True)
        sc = ScreenCapture()
        stopped_callback_fired = []

        guard = SafetyGuard(
            controller=ctrl,
            screen_cap=sc,
            on_emergency_stop=lambda: stopped_callback_fired.append(True)
        )

        self.assertFalse(guard.is_stopped)
        self.assertTrue(guard.is_safe_to_act(strict_window_check=False))

        # Picu Emergency Stop
        guard.trigger_emergency_stop()
        self.assertTrue(guard.is_stopped)
        self.assertFalse(guard.is_safe_to_act(strict_window_check=False))
        deadline = time.time() + 2.0
        while not stopped_callback_fired and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(len(stopped_callback_fired), 1)

        # Uji reset
        guard.reset()
        self.assertFalse(guard.is_stopped)
        self.assertTrue(guard.is_safe_to_act(strict_window_check=False))

    def test_03_genshin_vision_burst_and_skill_detection(self):
        """Menguji persepsi visual kesiapan Elemental Burst (Q) dan Skill (E)."""
        detector = GenshinVisionDetector()

        bright_burst = np.zeros((1080, 1920, 3), dtype=np.uint8)
        rx, ry, rw, rh = detector.ROI_BURST_Q
        x1, y1 = int(rx * 1920), int(ry * 1080)
        x2, y2 = int((rx + rw) * 1920), int((ry + rh) * 1080)
        bright_burst[y1:y2, x1:x2] = [230, 220, 255]
        self.assertTrue(detector.is_burst_ready(bright_burst))

        dark_burst = np.zeros((1080, 1920, 3), dtype=np.uint8)
        dark_burst[y1:y2, x1:x2] = [30, 30, 30]
        self.assertFalse(detector.is_burst_ready(dark_burst))

        sx, sy, sw, sh = detector.ROI_SKILL_E
        sx1, sy1 = int(sx * 1920), int(sy * 1080)
        sx2, sy2 = int((sx + sw) * 1920), int((sy + sh) * 1080)

        skill_ready_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        skill_ready_frame[sy1:sy2, sx1:sx2] = [180, 180, 180]
        self.assertTrue(detector.is_skill_ready(skill_ready_frame))

        skill_cd_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        skill_cd_frame[sy1:sy2, sx1:sx2] = [40, 40, 40]
        self.assertFalse(detector.is_skill_ready(skill_cd_frame))

    def test_04_genshin_vision_hp_percentage(self):
        """Menguji akurasi pembacaan bar HP (Sehat vs Kritis)."""
        detector = GenshinVisionDetector()

        full_hp_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        hx, hy, hw, hh = detector.ROI_HP_BAR
        hx1, hy1 = int(hx * 1920), int(hy * 1080)
        hx2, hy2 = int((hx + hw) * 1920), int((hy + hh) * 1080)

        full_hp_frame[hy1:hy2, hx1:hx2] = [50, 220, 50]
        pct_full = detector.get_hp_percentage(full_hp_frame)
        self.assertGreaterEqual(pct_full, 0.85)

        crit_hp_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
        w_crit = int((hx2 - hx1) * 0.20)
        crit_hp_frame[hy1:hy2, hx1:hx1 + w_crit] = [30, 30, 230]
        pct_crit = detector.get_hp_percentage(crit_hp_frame)
        self.assertLessEqual(pct_crit, 0.35)

        hud_state = detector.scan_full_hud_state(crit_hp_frame)
        self.assertTrue(hud_state["is_critical_hp"])

    def test_05_combat_engine_plan_replay(self):
        """Memastikan GenshinCombatEngine memutar ulang rencana LLM apa adanya."""
        executed = []

        class MockController:
            def press_key(self, key, duration):
                executed.append(("press_key", key, duration))
            def click_at(self, x, y, button, duration):
                executed.append(("click_xy", x, y, button, duration))

        mock_ctrl = MockController()
        combat = GenshinCombatEngine(controller=mock_ctrl)
        plan = [
            {"action": "press_key", "args": {"key": "e", "duration": 0.05}},
            {"action": "click_xy", "args": {"x": 500, "y": 400, "button": "left", "duration": 0.04}},
            {"action": "press_key", "args": {"key": "q", "duration": 0.05}},
        ]
        ok, msg = combat.set_plan(plan)
        self.assertTrue(ok)
        self.assertEqual(len(combat.plan), 3)

        ok_exec, exec_msg = combat.execute_plan(
            duration=5.0, frame=np.zeros((720, 1280, 3), dtype=np.uint8)
        )
        self.assertTrue(ok_exec)
        self.assertEqual(len(executed), 3)
        self.assertEqual(executed[0], ("press_key", "e", 0.05))
        self.assertEqual(executed[1], ("click_xy", 500, 400, "left", 0.04))
        self.assertEqual(executed[2], ("press_key", "q", 0.05))
        self.assertEqual(combat.execution_count, 1)

    def test_06_combat_engine_plan_duration_cutoff(self):
        """Memastikan eksekusi rencana combat berhenti jika batas durasi tercapai."""
        executed = []

        class MockController:
            def press_key(self, key, duration):
                executed.append(key)
                time.sleep(0.06)

        combat = GenshinCombatEngine(controller=MockController())
        plan = [
            {"action": "press_key", "args": {"key": "1", "duration": 0.05}},
            {"action": "press_key", "args": {"key": "2", "duration": 0.05}},
            {"action": "press_key", "args": {"key": "3", "duration": 0.05}},
        ]
        combat.set_plan(plan)
        # Batas durasi sangat singkat sehingga langkah ke-3 terpotong
        ok, msg = combat.execute_plan(duration=0.04)
        self.assertTrue(ok)
        self.assertLess(len(executed), 3)

    def test_07_game_agent_vocal_and_persona_compliance(self):
        """Memastikan Game Agent memicu callback vokal dengan emosi terstandarisasi tanpa hehe/bestie."""
        spoken_dialogues = []

        def voice_cb(text, motion):
            spoken_dialogues.append((text, motion))

        agent = GenshinGameAgent(
            controller_mode="keyboard",
            voice_callback=voice_cb
        )

        agent.combat.emit_event("burst", "Elemental Burst Ready")
        self.assertEqual(len(spoken_dialogues), 1)
        text, motion = spoken_dialogues[0]
        self.assertEqual(motion, "excited")
        self.assertIn("[happy]", text)
        self.assertNotIn("hehe", text.lower())
        self.assertNotIn("bestie", text.lower())

        agent._on_emergency_triggered()
        self.assertEqual(len(spoken_dialogues), 2)
        em_text, em_motion = spoken_dialogues[1]
        self.assertEqual(em_motion, "surprised")
        self.assertIn("Darurat", em_text)

    def test_08_combat_engine_rejection_of_unallowed_actions(self):
        """Memastikan rencana combat menolak aksi di luar whitelist atau argumen tidak lengkap."""
        combat = GenshinCombatEngine(controller=MagicMock())
        # Rencana kosong ditolak
        ok, msg = combat.set_plan([])
        self.assertFalse(ok)

        # Aksi terlarang / rekursif ditolak
        ok2, msg2 = combat.set_plan([{"action": "engage_combat", "args": {"duration": 1.0}}])
        self.assertFalse(ok2)

        # Missing args ditolak
        ok3, msg3 = combat.set_plan([{"action": "press_key"}])
        self.assertFalse(ok3)

    def test_09_custom_team_builder_validation(self):
        """Memastikan CustomTeamBuilder memvalidasi struktur tim dari LLM tanpa inferensi peran."""
        valid_payload = {
            "team_name": "Electro Charged",
            "characters": ["Raiden", "Yelan", "Furina", "Jean"],
            "roles": ["main_dps", "sub_dps", "buffer", "healer"],
        }
        team, err = CustomTeamBuilder.validate_llm_json(valid_payload)
        self.assertIsNone(err)
        self.assertIsNotNone(team)
        self.assertEqual(team.team_name, "Electro Charged")
        self.assertEqual(len(team.characters), 4)

        # Kurang dari 4 karakter ditolak
        invalid_payload = {
            "team_name": "Incomplete",
            "characters": ["Raiden", "Yelan"],
            "roles": ["main_dps", "sub_dps"],
        }
        team_inv, err_inv = CustomTeamBuilder.validate_llm_json(invalid_payload)
        self.assertIsNone(team_inv)
        self.assertIn("empat", err_inv.lower())

    def test_10_game_agent_delegation_to_cognitive(self):
        """Memastikan navigasi dan teleportasi dialihkan ke Cognitive VLA Agent tanpa loop tersembunyi."""
        agent = GenshinGameAgent(controller_mode="keyboard")
        agent.set_cognitive_goal = MagicMock()

        agent.navigate_towards_bearing(120.0, "teleport_waypoint")
        agent.set_cognitive_goal.assert_called_with(
            "Berada di dekat teleport_waypoint yang terlihat pada arah sudut +120.0 derajat dari posisi awal"
        )

        agent.execute_map_teleport("Fontaine")
        agent.set_cognitive_goal.assert_called_with("Berada di region atau lokasi Fontaine")

    def test_11_cognitive_agent_pure_atomic_dispatch(self):
        """Memastikan CognitiveAutonomousAgent mengeksekusi aksi atomik dari VLM apa adanya."""
        mock_ctrl = MagicMock()
        sc = ScreenCapture()
        detector = GenshinVisionDetector()
        combat = GenshinCombatEngine(controller=mock_ctrl, vision_detector=detector)
        safety = SafetyGuard(controller=mock_ctrl, screen_cap=sc)
        cog_agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=sc,
            combat_engine=combat,
            safety_guard=safety,
        )
        cog_agent.current_goal = "Maju mendekati gerbang"
        dummy_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

        vlm_reply = "Maju ke depan. [action: walk(direction='forward', duration=0.25)]"
        cog_agent.query_vlm_vision = lambda prompt, frame, extra_images=None: vlm_reply

        res = cog_agent.step_tick(manual_frame=dummy_frame)
        self.assertEqual(res["status"], "stepped")
        self.assertEqual(res["action"], "walk")
        self.assertEqual(res["args"]["duration"], 0.25)
        mock_ctrl.key_down.assert_called_with("w")
        mock_ctrl.key_up.assert_called_with("w")

    def test_12_cognitive_party_composition_tool(self):
        """Memastikan tool compose_party memvalidasi JSON tim LLM dan menyimpannya di combat engine."""
        mock_ctrl = MagicMock()
        combat = GenshinCombatEngine(controller=mock_ctrl)
        cog_agent = CognitiveAutonomousAgent(
            controller=mock_ctrl,
            screen_cap=ScreenCapture(),
            combat_engine=combat,
            safety_guard=SafetyGuard(controller=mock_ctrl, screen_cap=ScreenCapture()),
        )
        party_payload = {
            "team_name": "Overload Spark",
            "characters": ["Chevreuse", "Fischl", "Bennett", "Yoimiya"],
            "roles": ["buffer", "sub_dps", "healer", "main_dps"],
        }
        team = cog_agent.compose_party(party_payload)
        self.assertIsNotNone(team)
        self.assertEqual(team.team_name, "Overload Spark")
        self.assertEqual(combat.team, team)


if __name__ == "__main__":
    unittest.main()
