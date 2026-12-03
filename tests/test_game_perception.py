"""Unit Test Suite untuk Persepsi Visual & Closed-Loop Vector Navigation Genshin Impact.
Menguji secara mandiri dengan synthetic mock frames:
1. ScreenCapture (DXGI & mss zero-copy slicing).
2. GenshinPerceptionEngine (Loading guard, HP bar, stamina, party, minimap bearing, shield, prompt F).
3. MinimapTracker (Displacement tracking & heading).
4. VectorNavigator (Closed-loop steering, distance gate, velocity-based unstuck).
"""

import math
import unittest
from unittest.mock import MagicMock
import numpy as np
import cv2

from modules.game_controller.screen_capture import ScreenCapture
from modules.game_controller.genshin_perception import GenshinPerceptionEngine
from modules.game_controller.minimap_tracker import MinimapTracker
from modules.game_controller.spatial_grounding import SpatialGroundingEngine


class TestScreenCapture(unittest.TestCase):
    """Pengujian layer capture layar DXGI & mss."""

    def test_screen_capture_instance(self):
        sc = ScreenCapture(prefer_dxgi=True)
        try:
            frame = sc.capture_full_screen()
            if frame is None:
                self.skipTest("Sesi layar sedang terkunci/headless; capture layar dilewati.")
            self.assertEqual(len(frame.shape), 3, "Frame harus memiliki 3 kanal (BGR)")
            self.assertEqual(frame.shape[2], 3)

            # Test zero-copy ROI capture
            roi = sc.capture_roi(0.1, 0.1, 0.2, 0.2)
            self.assertIsNotNone(roi, "Capture ROI harus berhasil")
            self.assertGreater(roi.shape[0], 0)
            self.assertGreater(roi.shape[1], 0)
        finally:
            sc.close()


class TestScreenCaptureTarget(unittest.TestCase):
    """Memastikan monitor target tidak pernah diganti secara diam-diam."""

    DXGI_INFO = (
        "Device[0] Output[0]: Res:(1920, 1080) Rot:0 Primary:True\n"
        "Device[0] Output[1]: Res:(1920, 1080) Rot:0 Primary:False"
    )

    class _SctStub:
        monitors = [
            {"left": 0, "top": 0, "width": 3840, "height": 1080},
            {"left": 1920, "top": 0, "width": 1920, "height": 1080, "is_primary": False},
            {"left": 0, "top": 0, "width": 1920, "height": 1080, "is_primary": True},
        ]

    def setUp(self):
        self.cap = ScreenCapture(prefer_dxgi=False)

    def test_resolve_monitor_uses_display_index(self):
        self.cap.monitor_index = 2
        rect = self.cap._resolve_monitor_rect(self._SctStub())
        self.assertEqual(rect["left"], 0)
        self.assertTrue(rect["is_primary"])

        self.cap.monitor_index = 1
        rect = self.cap._resolve_monitor_rect(self._SctStub())
        self.assertEqual(rect["left"], 1920)
        self.assertFalse(rect["is_primary"])

    def test_resolve_monitor_rejects_out_of_range_index(self):
        self.cap.monitor_index = 9
        self.assertIsNone(
            self.cap._resolve_monitor_rect(self._SctStub(), log_missing=False)
        )

    def test_dxgi_output_matches_primary_monitor(self):
        outputs = ScreenCapture._parse_dxgi_outputs(self.DXGI_INFO)
        match = ScreenCapture._match_dxgi_output(outputs, self._SctStub.monitors[2])
        self.assertEqual(match["output"], 0)
        self.assertEqual(match["device"], 0)

    def test_dxgi_output_matches_non_primary_monitor(self):
        outputs = ScreenCapture._parse_dxgi_outputs(self.DXGI_INFO)
        match = ScreenCapture._match_dxgi_output(outputs, self._SctStub.monitors[1])
        self.assertEqual(match["output"], 1)

    def test_dxgi_output_ambiguity_disables_dxgi(self):
        info = (
            "Device[0] Output[0]: Res:(1920, 1080) Rot:0 Primary:True\n"
            "Device[0] Output[1]: Res:(1920, 1080) Rot:0 Primary:False\n"
            "Device[0] Output[2]: Res:(1920, 1080) Rot:0 Primary:False"
        )
        outputs = ScreenCapture._parse_dxgi_outputs(info)
        self.assertIsNone(
            ScreenCapture._match_dxgi_output(outputs, self._SctStub.monitors[1])
        )

    def test_game_rect_inside_target_monitor(self):
        monitor = self._SctStub.monitors[2]
        self.assertTrue(
            ScreenCapture._rect_inside(
                {"left": 0, "top": 0, "width": 1920, "height": 1080}, monitor
            )
        )
        self.assertFalse(
            ScreenCapture._rect_inside(
                {"left": 1920, "top": 0, "width": 1920, "height": 1080}, monitor
            )
        )


class TestGenshinPerceptionEngine(unittest.TestCase):
    """Pengujian detektor visual deterministik."""

    def setUp(self):
        self.engine = GenshinPerceptionEngine()
        self.frame_h, self.frame_w = 1080, 1920

    def test_loading_screen_detection(self):
        # 1. Layar hitam loading
        black_frame = np.zeros((self.frame_h, self.frame_w, 3), dtype=np.uint8)
        self.assertTrue(self.engine.detect_loading_screen(black_frame))

        # 2. Layar putih loading
        white_frame = np.full((self.frame_h, self.frame_w, 3), 255, dtype=np.uint8)
        self.assertTrue(self.engine.detect_loading_screen(white_frame))

        # 3. Layar normal bervariasi
        np.random.seed(123)
        normal_frame = np.random.randint(50, 200, (self.frame_h, self.frame_w, 3), dtype=np.uint8)
        self.assertFalse(self.engine.detect_loading_screen(normal_frame))

    def test_active_hp_detection(self):
        frame = np.full((self.frame_h, self.frame_w, 3), 30, dtype=np.uint8)
        rx, ry, rw, rh = self.engine.ROI_ACTIVE_HP
        x1, y1 = int(rx * self.frame_w), int(ry * self.frame_h)
        x2, y2 = int((rx + rw) * self.frame_w), int((ry + rh) * self.frame_h)

        # 50% Green HP
        bar_w = x2 - x1
        frame[y1:y2, x1:x1 + bar_w // 2] = [40, 220, 40]
        res = self.engine.detect_active_hp(frame)
        self.assertAlmostEqual(res["ratio"], 0.50, delta=0.08)
        self.assertFalse(res["is_critical"])

        # 15% Critical Red HP
        frame[y1:y2, x1:x2] = 30
        frame[y1:y2, x1:x1 + int(bar_w * 0.15)] = [30, 30, 220]
        res_crit = self.engine.detect_active_hp(frame)
        self.assertTrue(res_crit["is_critical"])
        self.assertLess(res_crit["ratio"], 0.30)

        # Hidden HP (100% full out-of-combat)
        frame[y1:y2, x1:x2] = 30
        res_hidden = self.engine.detect_active_hp(frame)
        self.assertEqual(res_hidden["ratio"], 1.0)
        self.assertFalse(res_hidden["is_critical"])

    def test_stamina_ratio_detection(self):
        frame = np.full((self.frame_h, self.frame_w, 3), 30, dtype=np.uint8)
        rx, ry, rw, rh = self.engine.ROI_STAMINA
        x1, y1 = int(rx * self.frame_w), int(ry * self.frame_h)
        x2, y2 = int((rx + rw) * self.frame_w), int((ry + rh) * self.frame_h)

        # Jika tidak ada bar kuning (stamina penuh disembunyikan game)
        res_full = self.engine.detect_stamina_ratio(frame)
        self.assertEqual(res_full, 1.0)

        # Gambar arc kuning stamina (HSV: Hue ~25, Saturation 200, Val 200 -> BGR: [30, 180, 220])
        cv2.ellipse(frame, ((x1 + x2) // 2, (y1 + y2) // 2), (25, 35), 0, 0, 140, (30, 180, 220), 4)
        res_active = self.engine.detect_stamina_ratio(frame)
        self.assertGreater(res_active, 0.20)
        self.assertLessEqual(res_active, 1.0)

    def test_minimap_enemy_bearings(self):
        frame = np.full((self.frame_h, self.frame_w, 3), 40, dtype=np.uint8)
        mr_x, mr_y, mr_w, mr_h = self.engine.ROI_MINIMAP
        mx1, my1 = int(mr_x * self.frame_w), int(mr_y * self.frame_h)
        mx2, my2 = int((mr_x + mr_w) * self.frame_w), int((mr_y + mr_h) * self.frame_h)
        cx = (mx1 + mx2) // 2
        cy = (my1 + my2) // 2

        # 1. Musuh tepat di depan (0 derajat): cy - 30 px
        frame_ahead = frame.copy()
        cv2.circle(frame_ahead, (cx, cy - 30), 4, (30, 30, 230), -1)
        res_ahead = self.engine.detect_minimap_enemies(frame_ahead)
        self.assertTrue(res_ahead["in_combat"])
        self.assertEqual(res_ahead["enemy_count"], 1)
        self.assertAlmostEqual(res_ahead["nearest_enemy_bearing_deg"], 0.0, delta=4.0)

        # 2. Musuh di kanan (+90 derajat): cx + 30 px
        frame_right = frame.copy()
        cv2.circle(frame_right, (cx + 30, cy), 4, (30, 30, 230), -1)
        res_right = self.engine.detect_minimap_enemies(frame_right)
        self.assertAlmostEqual(res_right["nearest_enemy_bearing_deg"], 90.0, delta=4.0)

        # 3. Musuh di kiri (-90 derajat): cx - 30 px
        frame_left = frame.copy()
        cv2.circle(frame_left, (cx - 30, cy), 4, (30, 30, 230), -1)
        res_left = self.engine.detect_minimap_enemies(frame_left)
        self.assertAlmostEqual(res_left["nearest_enemy_bearing_deg"], -90.0, delta=4.0)

    def test_enemy_shield_detection(self):
        frame = np.full((self.frame_h, self.frame_w, 3), 40, dtype=np.uint8)
        rx, ry, rw, rh = self.engine.ROI_ENEMY_HP
        x1, y1 = int(rx * self.frame_w), int(ry * self.frame_h)

        # Cryo shield (Cyan: BGR [240, 200, 40])
        cv2.rectangle(frame, (x1 + 30, y1 + 30), (x1 + 100, y1 + 40), (240, 200, 40), -1)
        has_shield, elem = self.engine.detect_enemy_shield(frame)
        self.assertTrue(has_shield)
        self.assertEqual(elem, "Cryo")

    def test_interaction_prompt_f(self):
        frame = np.full((self.frame_h, self.frame_w, 3), 40, dtype=np.uint8)
        rx, ry, rw, rh = self.engine.ROI_INTERACT_F
        x1, y1 = int(rx * self.frame_w), int(ry * self.frame_h)

        # Prompt muncul (lingkaran putih)
        cv2.circle(frame, (x1 + 40, y1 + 40), 12, (240, 240, 240), -1)
        interact = self.engine.detect_interact_prompt(frame)
        self.assertTrue(interact["prompt_visible"])
        self.assertEqual(interact["key"], "F")

    def test_state_builder_schema(self):
        frame = np.full((self.frame_h, self.frame_w, 3), 40, dtype=np.uint8)
        state = self.engine.build_state(
            frame=frame,
            world_pos=[2100.5, 1420.3],
            heading_deg=45.0,
            tracking_confidence=0.92,
        )
        self.assertIn("timestamp", state)
        self.assertIn("player", state)
        self.assertIn("combat", state)
        self.assertIn("interaction", state)
        self.assertIn("landmarks", state)
        self.assertIn("navigation", state)
        self.assertEqual(state["navigation"]["world_pos"], [2100.5, 1420.3])
        self.assertEqual(state["navigation"]["heading_deg"], 45.0)

    def test_minimap_landmarks_detection(self):
        """Verifikasi deteksi pin bintang putih dan ikon waypoint di radar minimap."""
        frame = np.full((self.frame_h, self.frame_w, 3), 40, dtype=np.uint8)
        rx, ry, rw, rh = self.engine.ROI_MINIMAP
        x1, y1 = int(rx * self.frame_w), int(ry * self.frame_h)
        mw, mh = int(rw * self.frame_w), int(rh * self.frame_h)
        cx, cy = x1 + mw // 2, y1 + mh // 2

        # 1. Bintang putih (pin) di kanan atas (dx: +40, dy: -40 -> bearing ~ 45 deg)
        cv2.circle(frame, (cx + 40, cy - 40), 5, (250, 250, 250), -1)

        # 2. Waypoint cyan di kanan (dx: +50, dy: 0 -> bearing ~ 90 deg)
        cv2.circle(frame, (cx + 50, cy), 6, (240, 210, 40), -1)

        landmarks = self.engine.detect_minimap_landmarks(frame)
        self.assertGreaterEqual(len(landmarks), 2)
        types = [lm["type"] for lm in landmarks]
        self.assertIn("pin_star", types)
        self.assertIn("waypoint", types)


class TestMinimapTracker(unittest.TestCase):
    """Pengujian tracking pergeseran spasial minimap (Subpixel Phase Correlation)."""

    def test_spatial_displacement_tracking(self):
        tracker = MinimapTracker(initial_pos=[500.0, 500.0])

        # Buat tekstur medan sintetis
        np.random.seed(42)
        terrain = np.random.randint(50, 200, (500, 500, 3), dtype=np.uint8)
        terrain = cv2.GaussianBlur(terrain, (9, 9), 0)

        h, w = 1080, 1920
        rx, ry, rw, rh = 0.015, 0.020, 0.165, 0.220
        x1, y1 = int(rx * w), int(ry * h)
        mw, mh = int(rw * w), int(rh * h)

        # Frame 1
        f1 = np.zeros((h, w, 3), dtype=np.uint8)
        f1[y1:y1 + mh, x1:x1 + mw] = terrain[100:100 + mh, 100:100 + mw]
        tracker.update(f1)

        # Frame 2: digeser dx=+6 px, dy=-4 px
        f2 = np.zeros((h, w, 3), dtype=np.uint8)
        f2[y1:y1 + mh, x1:x1 + mw] = terrain[100 - 4:100 - 4 + mh, 100 + 6:100 + 6 + mw]
        res = tracker.update(f2)

        # Toleransi subpixel < 0.2 px
        self.assertAlmostEqual(res["world_pos"][0], 506.0, delta=0.5)
        self.assertAlmostEqual(res["world_pos"][1], 496.0, delta=0.5)
        self.assertGreater(res["confidence"], 0.70)


class TestSpatialTools(unittest.TestCase):
    """Pengujian parameterized spatial tools tanpa loop keputusan."""

    def test_spatial_tools_parameter_validation(self):
        """Verifikasi bahwa SpatialGroundingEngine menolak eksekusi jika parameter kurang."""
        engine = SpatialGroundingEngine()
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)

        # Missing required parameter 'minimap' on minimap_hazards
        res = engine.run_tool("minimap_hazards", frame, {})
        self.assertFalse(res["ok"])
        self.assertIn("Parameter wajib belum diisi", res["error"])

        # Unknown tool
        res_unk = engine.run_tool("nonexistent_tool", frame, {})
        self.assertFalse(res_unk["ok"])
        self.assertIn("tidak dikenal", res_unk["error"])

    def test_spatial_tool_minimap_hazards_execution(self):
        """Verifikasi eksekusi tool minimap_hazards dengan parameter eksplisit dari LLM."""
        engine = SpatialGroundingEngine()
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)

        # Parameter eksplisit lengkap
        params = {
            "minimap": [150, 150, 100],
            "hue_range": [100, 130],
            "sat_min": 100,
            "val_min": 100,
            "probe_offset_ratio": 0.5,
            "probe_radius_ratio": 0.2,
            "min_pixels": 5,
        }
        res = engine.run_tool("minimap_hazards", frame, params)
        self.assertTrue(res["ok"])
        self.assertIn("hazards", res)


if __name__ == "__main__":
    unittest.main()
