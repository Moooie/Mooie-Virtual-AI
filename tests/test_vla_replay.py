"""Replay offline balasan VLA dari fixture.

Menguji parser tag, gatekeeper, riwayat tick, dan bahwa `goal_reached` hanya
diterima sekali lalu tujuan dibersihkan. Tidak membutuhkan game, GPU, atau VLM.
"""
import json
import os
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

from modules.game_controller.cognitive_agent import (
    CognitiveAutonomousAgent,
    TICK_HISTORY_LIMIT,
)

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "vla_replay_teleport.json")


def _make_agent(replies):
    """Agen dengan VLM dan LearningStore dipalsukan, berurutan sesuai `replies`."""
    fake_store = MagicMock()
    fake_store.retrieve_rules.return_value = []

    with patch("modules.game_controller.cognitive_agent.LearningStore", return_value=fake_store):
        agent = CognitiveAutonomousAgent(
            controller=MagicMock(),
            screen_cap=MagicMock(),
            combat_engine=MagicMock(),
            safety_guard=MagicMock(),
        )

    queue = list(replies)
    agent.query_vlm_vision = lambda *a, **k: queue.pop(0) if queue else ""
    return agent, fake_store


class TestVlaReplay(unittest.TestCase):
    def setUp(self):
        with open(FIXTURE, encoding="utf-8") as f:
            self.fixture = json.load(f)
        self.frame = np.zeros((720, 1280, 3), dtype=np.uint8)

    def test_teleport_replay_goal_reached_once(self):
        replies = [step["reply"] for step in self.fixture["steps"]]
        agent, store = _make_agent(replies)
        agent.set_goal(self.fixture["goal"])
        self.assertEqual(agent.current_goal, self.fixture["goal"])

        results = [agent.step_tick(manual_frame=self.frame) for _ in replies]

        reached = [r for r in results if r.get("goal_reached")]
        self.assertEqual(len(reached), 1, "goal_reached harus diterima tepat sekali")
        self.assertEqual(results[-1]["status"], "success")

        # Tujuan dibersihkan setelah selesai, tick berikutnya idle.
        self.assertIsNone(agent.current_goal)
        self.assertFalse(agent.is_autonomous_active)
        self.assertEqual(agent.step_tick(manual_frame=self.frame)["status"], "idle")

        # Riwayat tick tidak boleh tumbuh tanpa batas.
        self.assertLessEqual(len(agent._tick_history), TICK_HISTORY_LIMIT)
        self.assertTrue(agent._tick_history[-1]["goal_reached"])

        # Pengalaman disimpan sekali dengan urutan aksi, bukan instruksi.
        store.save_learned_rule.assert_called_once()
        saved = store.save_learned_rule.call_args.kwargs["causal_rule"]
        self.assertIn("click_xy", saved)
        self.assertIn("wait", saved)

    def test_goal_hint_injected_as_suggestion(self):
        agent, store = _make_agent([])
        store.retrieve_rules.return_value = [
            {"context": "teleport", "rule": "Klik ikon teleport di kiri atas peta.", "confidence": 0.91}
        ]
        agent.set_goal("Teleport ke Mondstadt")
        text = agent.build_observation(self.frame)
        self.assertIn("saran, bukan instruksi", text)
        self.assertIn("Klik ikon teleport", text)

    def test_bounded_tick_history_across_many_ticks(self):
        actions = ["[action: wait(duration=0.05)]"] * (TICK_HISTORY_LIMIT + 5)
        agent, _ = _make_agent(actions)
        agent.set_goal("Menunggu")
        for _ in actions:
            agent.step_tick(manual_frame=self.frame)
        self.assertEqual(len(agent._tick_history), TICK_HISTORY_LIMIT)


if __name__ == "__main__":
    unittest.main()
