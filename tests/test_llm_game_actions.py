"""Unit Test Suite untuk Grounded LLM Game Action & Map Teleportation.
Menguji:
1. Regex Action Tag Parser (_execute_llm_game_action).
2. Pembersihan tag [action: ...] dari Fish Audio TTS dan balon dialog.
3. Eksekusi navigate_towards_bearing pada GenshinGameAgent.
4. Eksekusi execute_map_teleport pada GenshinGameAgent.
"""

import re
import os
import unittest
from unittest.mock import MagicMock, patch
import numpy as np

from modules.cleaner import clean_for_tts, clean_for_display
from modules.game_controller.virtual_controller import VirtualController
from modules.game_controller.game_agent import GenshinGameAgent
from game_watcher.game_watcher import (
    _execute_llm_game_action,
    _acquire_single_instance,
    handle_cli_command,
    GAME_ACTION_GUIDE,
    GAME_ACTION_NAMES,
)


class TestLLMGameActions(unittest.TestCase):
    """Pengujian integrasi Grounded LLM Action Calling."""

    def test_clean_action_tags_from_tts(self):
        """Verifikasi bahwa tag [action: ...] dihapus tuntas dari suara TTS."""
        raw_text = "[motion: happy] [delighted] Siap! Aku jalan ke teleport ya! [action: navigate(target='waypoint', bearing=85.0)]"
        tts_clean = clean_for_tts(raw_text)
        self.assertNotIn("action:", tts_clean)
        self.assertNotIn("navigate", tts_clean)
        self.assertIn("Siap", tts_clean)
        self.assertIn("jalan ke teleport", tts_clean)

    def test_clean_action_tags_from_display(self):
        """Verifikasi bahwa tag [action: ...] dihapus tuntas dari balon teks tampilan."""
        raw_text = "[motion: excited] [happy] Aku buka map dan teleportasi sekarang! [action: teleport_map(target='nearest')]"
        display_clean = clean_for_display(raw_text)
        self.assertNotIn("action:", display_clean)
        self.assertNotIn("teleport_map", display_clean)
        self.assertIn("Aku buka map", display_clean)

    @patch("game_watcher.game_watcher.genshin_agent")
    def test_execute_llm_game_action_navigate(self, mock_agent):
        """Verifikasi parsing dan dispatch aksi navigate ke GenshinGameAgent."""
        mock_agent.navigate_towards_bearing = MagicMock()
        text = "[motion: happy] Siap meluncur! [action: navigate(target='waypoint', bearing=75.5)]"

        _execute_llm_game_action(text)
        mock_agent.navigate_towards_bearing.assert_called_once_with(75.5, "waypoint")

    @patch("game_watcher.game_watcher.genshin_agent")
    def test_execute_llm_game_action_teleport_map(self, mock_agent):
        """Verifikasi parsing dan dispatch aksi teleport_map ke GenshinGameAgent."""
        mock_agent.execute_map_teleport = MagicMock()
        text = "[motion: excited] Oke aku teleport ya! [action: teleport_map(target='nearest')]"

        _execute_llm_game_action(text)
        mock_agent.execute_map_teleport.assert_called_once_with("nearest")

    def test_agent_navigate_towards_bearing(self):
        """Verifikasi method navigate_towards_bearing mendelegasikan ke Cognitive VLA Agent."""
        agent = GenshinGameAgent(controller_mode="keyboard")
        agent.set_cognitive_goal = MagicMock()

        success = agent.navigate_towards_bearing(bearing_deg=45.0, target_name="teleport", duration_sec=0.1)
        self.assertTrue(success)
        agent.set_cognitive_goal.assert_called_once_with(
            "Berada di dekat teleport yang terlihat pada arah sudut +45.0 derajat dari posisi awal"
        )

    def test_agent_execute_map_teleport(self):
        """Verifikasi method execute_map_teleport mendelegasikan ke Cognitive VLA Agent."""
        agent = GenshinGameAgent(controller_mode="keyboard")
        agent.set_cognitive_goal = MagicMock()

        success = agent.execute_map_teleport(target_name="nearest")
        self.assertTrue(success)
        agent.set_cognitive_goal.assert_called_once_with(
            "Berada di salah satu waypoint teleport terdekat"
        )

    @patch("game_watcher.game_watcher.genshin_agent")
    def test_handle_cli_command_goal(self, mock_agent):
        """Verifikasi perintah 'goal: <target>' diteruskan ke set_cognitive_goal."""
        mock_agent.set_cognitive_goal = MagicMock()
        handle_cli_command("goal: Ambil bunga mint di depan")
        mock_agent.set_cognitive_goal.assert_called_once_with("Ambil bunga mint di depan")

    @patch("game_watcher.game_watcher.signal_barge_in")
    @patch("game_watcher.game_watcher.genshin_agent")
    def test_handle_cli_command_stop(self, mock_agent, mock_barge_in):
        """Verifikasi perintah 'stop' membatalkan tujuan dan memicu barge-in."""
        mock_agent.cancel_cognitive_goal = MagicMock()
        handle_cli_command("stop")
        mock_barge_in.assert_called_once()
        mock_agent.cancel_cognitive_goal.assert_called_once()

    @patch("game_watcher.game_watcher.process_text_interaction")
    def test_handle_cli_command_chat(self, mock_process_text):
        """Verifikasi percakapan teks bebas diteruskan ke process_text_interaction."""
        handle_cli_command("Halo Mooie, apa kabar?")
        mock_process_text.assert_called_once_with("Halo Mooie, apa kabar?")


class TestRuntimeGuards(unittest.TestCase):
    """Pengujian budget token, diagnosa balasan kosong, lock tunggal, dan paritas prompt."""

    def test_token_budget_allows_reasoning_model(self):
        from modules import config

        self.assertGreater(config.LLM_MAX_TOKENS, 110)
        self.assertGreaterEqual(config.VLM_MAX_TOKENS, config.LLM_MAX_TOKENS)
        self.assertTrue(config.VLM_MODEL)
        if not os.getenv("VLM_MODEL"):
            self.assertEqual(config.VLM_MODEL, config.LLM_MODEL)

    @patch("modules.llm.save_chat_message")
    @patch("modules.llm.time.sleep")
    @patch("modules.llm.router_client")
    def test_empty_multimodal_content_does_not_raise(self, mock_client, _sleep, _save):
        from modules.llm import get_multimodal_response

        choice = MagicMock()
        choice.message.content = None
        choice.message.reasoning_content = "x" * 200
        choice.finish_reason = "length"
        mock_client.chat.completions.create.return_value.choices = [choice]

        reply = get_multimodal_response(
            "tes", image_base64="abc", session_id="test_empty_reply"
        )
        self.assertEqual(reply, "")
        self.assertEqual(mock_client.chat.completions.create.call_count, 3)

    def test_single_instance_mutex_blocks_second_acquire(self):
        name = f"Global\\MooieGameWatcherTest{os.getpid()}"
        self.assertTrue(_acquire_single_instance(name))
        self.assertFalse(_acquire_single_instance(name))

    def test_prompt_action_names_match_dispatcher(self):
        names = set(re.findall(r"\[action:\s*([a-zA-Z_]+)", GAME_ACTION_GUIDE))
        self.assertEqual(names, GAME_ACTION_NAMES)
        self.assertNotIn("interact", names)


if __name__ == "__main__":
    unittest.main()
