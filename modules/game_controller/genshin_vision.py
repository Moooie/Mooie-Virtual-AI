"""Genshin Vision Detector (Persepsi HUD Berkecepatan Milidetik).
Menganalisis status pertarungan Genshin Impact secara instan (< 3 ms):
- Bar HP karakter aktif (0.0 - 1.0) beserta status visibilitas bar HP
- Kesiapan Elemental Burst (Q) (Glow & Saturation)
- Kesiapan Elemental Skill (E) (Cooldown mask)
"""

from typing import Dict, Any, Optional, Tuple
import logging
import numpy as np

try:
    import cv2
except ImportError:
    cv2 = None

logger = logging.getLogger("GenshinVision")


class GenshinVisionDetector:
    """Detektor status pertempuran Genshin Impact berbasis OpenCV dan analisis HSV cepat."""

    ROI_BURST_Q = (0.87, 0.81, 0.08, 0.15)
    ROI_SKILL_E = (0.78, 0.82, 0.07, 0.14)
    ROI_HP_BAR = (0.41, 0.945, 0.18, 0.035)
    ROI_PARTY = (0.955, 0.22, 0.04, 0.38)

    def __init__(self):
        self.hp_green_lower = np.array([35, 70, 70], dtype=np.uint8)
        self.hp_green_upper = np.array([85, 255, 255], dtype=np.uint8)
        self.hp_red1_lower = np.array([0, 100, 100], dtype=np.uint8)
        self.hp_red1_upper = np.array([10, 255, 255], dtype=np.uint8)
        self.hp_red2_lower = np.array([170, 100, 100], dtype=np.uint8)
        self.hp_red2_upper = np.array([180, 255, 255], dtype=np.uint8)

    def extract_roi(self, frame: np.ndarray, roi_rel: Tuple[float, float, float, float]) -> np.ndarray:
        """Memotong area ROI dari frame layar penuh."""
        h, w = frame.shape[:2]
        rx, ry, rw, rh = roi_rel
        x1 = max(0, int(rx * w))
        y1 = max(0, int(ry * h))
        x2 = min(w, int((rx + rw) * w))
        y2 = min(h, int((ry + rh) * h))
        return frame[y1:y2, x1:x2]

    def is_burst_ready(self, frame: np.ndarray, custom_roi: Optional[np.ndarray] = None) -> bool:
        """Mendeteksi apakah Elemental Burst (Q) karakter aktif siap digunakan."""
        roi = custom_roi if custom_roi is not None else self.extract_roi(frame, self.ROI_BURST_Q)
        if roi is None or roi.size == 0:
            return False

        if cv2 is not None:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            v_channel = hsv[:, :, 2]
            s_channel = hsv[:, :, 1]
        else:
            v_channel = np.max(roi, axis=2)
            cmin = np.min(roi, axis=2)
            diff = v_channel.astype(float) - cmin.astype(float)
            s_channel = np.where(v_channel > 0, (diff / np.maximum(v_channel, 1)) * 255.0, 0).astype(np.uint8)

        ch, cw = roi.shape[:2]
        center_y, center_x = ch // 2, cw // 2
        rad_y, rad_x = int(ch * 0.25), int(cw * 0.25)
        core_v = v_channel[center_y - rad_y : center_y + rad_y, center_x - rad_x : center_x + rad_x]
        core_s = s_channel[center_y - rad_y : center_y + rad_y, center_x - rad_x : center_x + rad_x]

        if core_v.size == 0:
            return False

        mean_v = float(np.mean(core_v))
        mean_s = float(np.mean(core_s))
        bright_pixels = float(np.sum(core_v > 190) / core_v.size)

        return (mean_v >= 155 and mean_s >= 40) or (bright_pixels >= 0.35)

    def is_skill_ready(self, frame: np.ndarray, custom_roi: Optional[np.ndarray] = None) -> bool:
        """Mendeteksi apakah Elemental Skill (E) siap (tidak sedang cooldown)."""
        roi = custom_roi if custom_roi is not None else self.extract_roi(frame, self.ROI_SKILL_E)
        if roi is None or roi.size == 0:
            return True

        if cv2 is not None:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            v_channel = hsv[:, :, 2]
        else:
            v_channel = np.max(roi, axis=2)

        mean_v = float(np.mean(v_channel))
        return mean_v >= 105

    def get_hp_percentage(self, frame: np.ndarray, custom_roi: Optional[np.ndarray] = None) -> float:
        """Mendeteksi sisa bar HP karakter aktif dalam rentang 0.0 s.d. 1.0."""
        pct, _ = self._analyze_hp_bar(frame, custom_roi)
        return pct

    def _analyze_hp_bar(self, frame: np.ndarray, custom_roi: Optional[np.ndarray] = None) -> Tuple[float, bool]:
        """Mengembalikan (hp_percentage, is_hp_bar_visible)."""
        roi = custom_roi if custom_roi is not None else self.extract_roi(frame, self.ROI_HP_BAR)
        if roi is None or roi.size == 0:
            return 1.0, False

        if cv2 is not None:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            mask_green = cv2.inRange(hsv, self.hp_green_lower, self.hp_green_upper)
            mask_red1 = cv2.inRange(hsv, self.hp_red1_lower, self.hp_red1_upper)
            mask_red2 = cv2.inRange(hsv, self.hp_red2_lower, self.hp_red2_upper)
            mask_hp = cv2.bitwise_or(mask_green, cv2.bitwise_or(mask_red1, mask_red2))
        else:
            b = roi[:, :, 0].astype(int)
            g = roi[:, :, 1].astype(int)
            r = roi[:, :, 2].astype(int)
            mask_green = (g > 90) & (g > (r * 1.25).astype(int)) & (g > (b * 1.25).astype(int))
            mask_red = (r > 90) & (r > (g * 1.25).astype(int)) & (r > (b * 1.25).astype(int))
            mask_hp = np.where(mask_green | mask_red, 255, 0).astype(np.uint8)

        total_hp_pixels = int(np.sum(mask_hp > 0))
        if total_hp_pixels < 25:
            # Bar HP tidak terlihat (kemungkinan sedang membuka Map, Dialog, atau Loading Screen)
            return 1.0, False

        col_sums = np.sum(mask_hp > 0, axis=0)
        filled_cols = np.sum(col_sums >= (roi.shape[0] * 0.25))
        total_cols = roi.shape[1]

        if total_cols == 0:
            return 1.0, False

        pct = float(filled_cols / total_cols)
        return min(max(pct, 0.0), 1.0), True

    def scan_full_hud_state(self, frame: np.ndarray) -> Dict[str, Any]:
        """Memindai seluruh kondisi HUD pertempuran dalam satu frame tunggal tanpa kalkulasi ganda."""
        hp_pct, hp_visible = self._analyze_hp_bar(frame)
        return {
            "burst_ready": self.is_burst_ready(frame),
            "skill_ready": self.is_skill_ready(frame),
            "hp_percent": hp_pct,
            "hp_bar_visible": hp_visible,
            "is_critical_hp": hp_visible and (hp_pct < 0.35),
        }