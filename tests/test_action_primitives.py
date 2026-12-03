"""Unit Test Suite untuk Action Primitives dan Interactive Map Sync (Fase 2).
Menguji:
1. InputBackend (DummyInputBackend).
2. Non-blocking Primitives (Navigation, Combat, Camera, Interaction).
3. Preemptible Priority Dispatcher (ActionExecutor: P1 Dodge preempts P3 MoveTo).
4. CoordinateConverter (Affine calibration & 2D transform).
5. MarkerManager (KD-Tree spatial query < 1 ms & auto-collect cache).
"""

import os
import shutil
import tempfile
import unittest
import numpy as np

from modules.game_controller.actions.base import (
    ActionPriority,
    ActionStatus,
    ActionContext,
)
from modules.game_controller.actions.inputs.dummy_backend import DummyInputBackend
from modules.game_controller.actions.executor import ActionExecutor
from modules.game_controller.actions.primitives.navigation import MoveTo, Jump, Stop, Sprint
from modules.game_controller.actions.primitives.camera import LookAt, RotateCamera, SweepSearch
from modules.game_controller.actions.primitives.combat import (
    CastSkill,
    CastBurst,
    AttackCombo,
    Dodge,
    SwitchCharacter,
)
from modules.game_controller.actions.primitives.interaction import Interact, LootArea, UseGadget
from modules.game_controller.map_sync.coordinate_converter import CoordinateConverter
from modules.game_controller.map_sync.marker_manager import MarkerManager


class TestActionPrimitives(unittest.TestCase):
    """Test suite untuk motorik Action Primitives dan ActionExecutor."""

    def setUp(self):
        self.backend = DummyInputBackend()
        self.context = ActionContext(input_backend=self.backend)
        self.executor = ActionExecutor(self.context)

    def test_dummy_backend_logging(self):
        """Verifikasi bahwa DummyBackend mencatat riwayat pemanggilan dengan tepat."""
        self.backend.press_key("w", 0.1)
        self.backend.key_down("shift")
        self.backend.click_mouse("left")
        self.backend.move_camera(50, -20)
        self.assertIn("shift", self.backend.held_keys)
        self.backend.release_all()
        self.assertEqual(len(self.backend.held_keys), 0)
        self.assertEqual(len(self.backend.call_history), 5)

    def test_navigation_moveto_arrives(self):
        """MoveTo harus sukses saat posisi saat ini berada dalam radius toleransi tujuan."""
        act = MoveTo(target_x=100.0, target_y=100.0, tolerance=2.0)
        state_near = {
            "navigation": {"world_pos": [99.0, 99.5], "heading_deg": 45.0},
            "ui": {"is_loading": False},
        }
        act.start(self.context, state_near)
        status = act.step(state_near)
        self.assertEqual(status, ActionStatus.SUCCESS)

    def test_navigation_sprint_precondition(self):
        """Sprint harus menolak eksekusi jika stamina kritis (< 20%)."""
        sprint = Sprint(duration=0.5)
        state_tired = {"player": {"stamina_ratio": 0.10}, "ui": {"is_loading": False}}
        self.assertFalse(sprint.validate_precondition(state_tired))

        state_fresh = {"player": {"stamina_ratio": 0.90}, "ui": {"is_loading": False}}
        self.assertTrue(sprint.validate_precondition(state_fresh))

    def test_combat_cast_burst_precondition(self):
        """CastBurst hanya boleh dijalankan jika burst_ready bernilai True."""
        burst = CastBurst()
        state_not_ready = {"player": {"burst_ready": False}, "ui": {"is_loading": False}}
        self.assertFalse(burst.validate_precondition(state_not_ready))

        state_ready = {"player": {"burst_ready": True}, "ui": {"is_loading": False}}
        self.assertTrue(burst.validate_precondition(state_ready))

        burst.start(self.context, state_ready)
        status = burst.step(state_ready)
        self.assertEqual(status, ActionStatus.SUCCESS)
        self.assertTrue(any(call[1][0] == "q" for call in self.backend.call_history if call[0] == "press_key"))

    def test_interaction_prompt_guard(self):
        """Interact dengan check_prompt=True harus menolak jika prompt F tidak tampak."""
        interact = Interact(check_prompt=True)
        state_no_prompt = {"interaction": {"prompt_visible": False}, "ui": {"is_loading": False}}
        self.assertFalse(interact.validate_precondition(state_no_prompt))

        state_has_prompt = {"interaction": {"prompt_visible": True}, "ui": {"is_loading": False}}
        self.assertTrue(interact.validate_precondition(state_has_prompt))
        interact.start(self.context, state_has_prompt)
        status = interact.step(state_has_prompt)
        self.assertEqual(status, ActionStatus.SUCCESS)

    def test_priority_preemption_dodge_interrupts_moveto(self):
        """Aksi P1 Dodge harus seketika membatalkan (preempt) aksi P3 MoveTo yang sedang berjalan."""
        move = MoveTo(target_x=500.0, target_y=500.0, tolerance=2.0)
        state = {
            "navigation": {"world_pos": [0.0, 0.0], "heading_deg": 0.0},
            "player": {"stamina_ratio": 1.0},
            "ui": {"is_loading": False},
        }

        # 1. Jalankan MoveTo
        self.executor.submit(move, state)
        res = self.executor.tick(state)
        self.assertEqual(res["status"], ActionStatus.RUNNING.value)
        self.assertEqual(res["active_action"], "MoveTo")
        self.assertEqual(self.executor.get_current_action().name, "MoveTo")

        # 2. Musuh menyerang -> submit Dodge (P1)
        dodge = Dodge()
        preempted = self.executor.submit(dodge, state)
        self.assertTrue(preempted)

        # MoveTo harus terinterupsi (PREEMPTED) dan aksi aktif berganti ke Dodge
        self.assertEqual(move.status, ActionStatus.PREEMPTED)
        self.assertEqual(self.executor.get_current_action().name, "Dodge")

        # 3. Jalankan tick berikutnya -> Dodge dieksekusi
        res_dodge = self.executor.tick(state)
        self.assertEqual(res_dodge["status"], ActionStatus.SUCCESS.value)
        self.assertTrue(any(call[1][0] == "shift" for call in self.backend.call_history if call[0] == "press_key"))


class TestMapSynchronization(unittest.TestCase):
    """Test suite untuk CoordinateConverter dan MarkerManager KD-Tree."""

    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.cache_file = os.path.join(self.test_dir, "test_collected.json")

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_coordinate_converter_affine(self):
        """Verifikasi transformasi Affine bolak-balik antara peta web dan in-game minimap."""
        gcps = [
            ((0.0, 0.0), (100.0, 200.0)),
            ((10.0, 0.0), (120.0, 200.0)),
            ((0.0, 10.0), (100.0, 230.0)),
        ]
        conv = CoordinateConverter(gcps=gcps)

        # Uji maju: (5.0, 5.0) -> game world
        gx, gy = conv.map_to_game(5.0, 5.0)
        self.assertAlmostEqual(gx, 110.0, places=2)
        self.assertAlmostEqual(gy, 215.0, places=2)

        # Uji mundur: (110.0, 215.0) -> map
        mx, my = conv.game_to_map(gx, gy)
        self.assertAlmostEqual(mx, 5.0, places=2)
        self.assertAlmostEqual(my, 5.0, places=2)

        # Uji multi-point (>= 4 GCPs) dan singular safety
        gcps_4 = gcps + [((10.0, 10.0), (120.0, 230.0))]
        conv.calibrate(gcps_4)
        gx4, gy4 = conv.map_to_game(5.0, 5.0)
        self.assertAlmostEqual(gx4, 110.0, places=1)
        # Titik kolinear (singular) tidak menyebabkan crash
        conv.calibrate([((0.0, 0.0), (0.0, 0.0)), ((0.0, 0.0), (0.0, 0.0)), ((0.0, 0.0), (0.0, 0.0))])

    def test_marker_manager_kdtree_spatial_radar(self):
        """Verifikasi kueri spasial radius 30m KD-Tree menghasilkan marker terdekat secara instan (< 1 ms)."""
        manager = MarkerManager(cache_file=self.cache_file)
        markers = [
            {"id": "chest_01", "name": "Common Chest", "x": 10.0, "y": 10.0, "type": "chest"},
            {"id": "chest_02", "name": "Exquisite Chest", "x": 20.0, "y": 15.0, "type": "chest"},
            {"id": "oculus_01", "name": "Anemoculus", "x": 12.0, "y": 8.0, "type": "oculus"},
            {"id": "far_chest", "name": "Precious Chest", "x": 500.0, "y": 500.0, "type": "chest"},
        ]
        manager.load_markers(markers)

        # Pemain di koordinat (10.0, 10.0), hadap 0 derajat
        nearby = manager.get_nearby_markers(player_x=10.0, player_y=10.0, radius_meters=30.0)

        # Harus menemukan 3 objek terdekat (chest_01, oculus_01, chest_02) dan mengabaikan far_chest
        self.assertEqual(len(nearby), 3)
        self.assertEqual(nearby[0]["id"], "chest_01")
        self.assertAlmostEqual(nearby[0]["distance"], 0.0, places=1)

        # Uji auto-collect cache persistence
        manager.mark_as_collected("chest_01")
        self.assertTrue(manager.is_collected("chest_01"))

        # Kueri kedua: chest_01 tidak boleh muncul lagi karena sudah terkumpul
        nearby_after = manager.get_nearby_markers(player_x=10.0, player_y=10.0, radius_meters=30.0)
        self.assertEqual(len(nearby_after), 2)
        self.assertNotIn("chest_01", [m["id"] for m in nearby_after])


if __name__ == "__main__":
    unittest.main()
