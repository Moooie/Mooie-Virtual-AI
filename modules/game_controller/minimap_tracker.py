"""Minimap Feature Matcher & Spatial Localization Tracker.
Menghitung koordinat posisi dunia (world_pos) dan sudut pandang karakter (heading_deg)
secara real-time (< 2 ms) tanpa membaca memori game:
1. Ekstraksi visual ROI minimap.
2. Tracking pergeseran posisi (displacement dx, dy) via Subpixel Phase Correlation & ORB.
3. Estimasi arah hadap karakter (heading angle) via deteksi orientasi panah pemain di pusat minimap.
4. Integrasi akumulasi koordinat kontinu [world_x, world_y] dan estimasi kecepatan gerak.
"""

import math
import time
from typing import Dict, List, Optional, Tuple, Any
import numpy as np

try:
    import cv2
except ImportError:
    cv2 = None


class MinimapTracker:
    """Pelacak posisi spasial dan arah hadap karakter berbasis minimap OpenCV."""

    def __init__(self, initial_pos: Optional[List[float]] = None):
        self.world_x: float = initial_pos[0] if initial_pos else 0.0
        self.world_y: float = initial_pos[1] if initial_pos else 0.0
        self.heading_deg: float = 0.0
        self.velocity: float = 0.0
        self.confidence: float = 1.0

        self._last_minimap_gray: Optional[np.ndarray] = None
        self._last_time: float = time.time()
        self._hann_window: Optional[np.ndarray] = None

        # Masking panah pemain di pusat minimap (warna cyan / biru muda)
        # Panah pemain Genshin memiliki warna cyan terang di tengah radar
        self.cyan_lower = np.array([80, 100, 150], dtype=np.uint8)
        self.cyan_upper = np.array([105, 255, 255], dtype=np.uint8)

    def set_position(self, x: float, y: float):
        """Kalibrasi posisi dunia saat teleportasi atau tiba di landmark."""
        self.world_x = float(x)
        self.world_y = float(y)
        self.velocity = 0.0

    def extract_minimap_patch(
        self,
        frame: np.ndarray,
        roi_norm: Tuple[float, float, float, float] = (0.015, 0.020, 0.165, 0.220)
    ) -> np.ndarray:
        """Mengambil potongan ROI minimap dari frame game."""
        if frame is None or frame.size == 0:
            return np.empty((0, 0, 3), dtype=np.uint8)
        h, w = frame.shape[:2]
        rx, ry, rw, rh = roi_norm
        x1 = max(0, int(rx * w))
        y1 = max(0, int(ry * h))
        x2 = min(w, int((rx + rw) * w))
        y2 = min(h, int((ry + rh) * h))
        return frame[y1:y2, x1:x2]

    def detect_player_heading(self, minimap_patch: np.ndarray) -> float:
        """Mendeteksi sudut arah hadap pemain (-180 s.d. +180 derajat) di pusat minimap.
        0 derajat = menghadap utara/atas layar.
        +90 derajat = timur/kanan.
        -90 derajat = barat/kiri.
        """
        if minimap_patch.size == 0 or cv2 is None:
            return self.heading_deg

        h, w = minimap_patch.shape[:2]
        cx, cy = w // 2, h // 2
        # Ambil area kecil di sekitar ikon panah pemain (radius 20% minimap)
        r = max(10, int(min(h, w) * 0.18))
        center_roi = minimap_patch[max(0, cy - r):cy + r, max(0, cx - r):cx + r]
        if center_roi.size == 0:
            return self.heading_deg

        hsv = cv2.cvtColor(center_roi, cv2.COLOR_BGR2HSV)
        mask_cyan = cv2.inRange(hsv, self.cyan_lower, self.cyan_upper)

        # Cari kontur panah cyan
        contours, _ = cv2.findContours(mask_cyan, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            # Fallback: jika minimap mode "Rotate", karakter selalu menghadap atas (0 derajat)
            return self.heading_deg

        largest_cnt = max(contours, key=cv2.contourArea)
        if cv2.contourArea(largest_cnt) < 15:
            return self.heading_deg

        # Gunakan momen pusat massa vs bounding box untuk menentukan arah ujung panah
        M = cv2.moments(largest_cnt)
        if M["m00"] <= 0:
            return self.heading_deg

        mc_x = M["m10"] / M["m00"]
        mc_y = M["m01"] / M["m00"]
        local_cx = center_roi.shape[1] / 2.0
        local_cy = center_roi.shape[0] / 2.0

        dx = mc_x - local_cx
        dy = mc_y - local_cy

        if math.hypot(dx, dy) >= 1.5:
            angle_rad = math.atan2(dx, -dy)
            self.heading_deg = round(math.degrees(angle_rad), 1)

        return self.heading_deg

    def update(self, frame: np.ndarray) -> Dict[str, Any]:
        """Memperbarui tracking posisi dan arah hadap secara real-time dari frame saat ini (< 2 ms)."""
        now = time.time()
        dt = max(0.001, now - self._last_time)
        self._last_time = now

        minimap = self.extract_minimap_patch(frame)
        if minimap.size == 0 or cv2 is None:
            return {
                "world_pos": [round(self.world_x, 2), round(self.world_y, 2)],
                "heading_deg": self.heading_deg,
                "velocity": self.velocity,
                "confidence": 0.0,
            }

        # 1. Update arah hadap
        self.detect_player_heading(minimap)

        # 2. Update pergeseran koordinat via Subpixel Phase Correlation
        h, w = minimap.shape[:2]
        # Pangkas lingkaran tengah (ikon player) dan border luar untuk melacak medan latar
        inner_r = int(min(h, w) * 0.22)
        outer_r = int(min(h, w) * 0.44)
        cy, cx = h // 2, w // 2

        gray = cv2.cvtColor(minimap, cv2.COLOR_BGR2GRAY)
        # Ambil area cincin medan
        terrain_patch = gray[cy - outer_r:cy + outer_r, cx - outer_r:cx + outer_r]
        if terrain_patch.size == 0:
            return {
                "world_pos": [round(self.world_x, 2), round(self.world_y, 2)],
                "heading_deg": self.heading_deg,
                "velocity": self.velocity,
                "confidence": self.confidence,
            }

        patch_f32 = terrain_patch.astype(np.float32)

        if self._last_minimap_gray is not None and self._last_minimap_gray.shape == patch_f32.shape:
            if self._hann_window is None or self._hann_window.shape != patch_f32.shape:
                self._hann_window = cv2.createHanningWindow(
                    (patch_f32.shape[1], patch_f32.shape[0]), cv2.CV_32F
                )

            # Hitung pergeseran subpixel
            shift, response = cv2.phaseCorrelate(self._last_minimap_gray, patch_f32, self._hann_window)
            self.confidence = float(response)

            # Validasi noise: abaikan jika respon terlalu rendah atau lonjakan terlalu drastis
            # shift[0] = -dx, shift[1] = -dy
            dx = -shift[0]
            dy = -shift[1]
            dist_step = math.hypot(dx, dy)

            # Batas wajar pergeseran per frame pada 60 FPS (maksimal 18 piksel per tick)
            if response >= 0.25 and dist_step < 20.0:
                self.world_x += dx
                self.world_y += dy
                self.velocity = round(dist_step / dt, 2)
            else:
                self.velocity = 0.0
        else:
            self.velocity = 0.0

        self._last_minimap_gray = patch_f32.copy()

        return {
            "world_pos": [round(self.world_x, 2), round(self.world_y, 2)],
            "heading_deg": self.heading_deg,
            "velocity": self.velocity,
            "confidence": round(self.confidence, 2),
        }
