"""Genshin Perception Engine & State Builder (Persepsi Visual Deterministik).
Menganalisis status visual game Genshin Impact secara instan (< 3 ms) menggunakan:
1. Dynamic Normalized ROI (0.0 - 1.0) untuk skalabilitas semua resolusi layar.
2. Filtering warna HSV & kontur OpenCV (tanpa model YOLO yang lambat / overfitting).
3. Deteksi bar HP, stamina arc, burst, musuh di minimap, shield elemen, prompt [F], dan loading screen.
4. State Builder yang menghasilkan representasi JSON kondisi game real-time.
"""

import math
import time
from typing import Dict, List, Optional, Tuple, Any
import numpy as np

try:
    import cv2
except ImportError:
    cv2 = None


class GenshinPerceptionEngine:
    """Mesin persepsi visual deterministik untuk Genshin Impact."""

    # Koordinat ROI Ternormalisasi (rel_x, rel_y, rel_w, rel_h) dalam rentang 0.0 - 1.0
    ROI_MINIMAP = (0.015, 0.020, 0.165, 0.220)        # Radar minimap kiri atas
    ROI_PARTY = (0.950, 0.200, 0.045, 0.440)          # Kolom slot karakter 1-4
    ROI_ACTIVE_HP = (0.400, 0.940, 0.200, 0.035)      # Bar HP karakter aktif tengah bawah
    ROI_STAMINA = (0.460, 0.420, 0.120, 0.180)        # Area arc kuning stamina dekat karakter
    ROI_BURST_Q = (0.870, 0.810, 0.080, 0.150)        # Ikon Burst Q
    ROI_SKILL_E = (0.780, 0.820, 0.070, 0.140)        # Ikon Skill E
    ROI_INTERACT_F = (0.560, 0.440, 0.160, 0.140)     # Prompt interaksi [F] tengah kanan
    ROI_DIALOG = (0.250, 0.680, 0.500, 0.200)         # Kotak dialog NPC bawah tengah
    ROI_BOSS_HP = (0.300, 0.020, 0.400, 0.060)        # Bar HP bos elite atas tengah
    ROI_ENEMY_HP = (0.350, 0.120, 0.300, 0.300)       # Area perkiraan HP bar musuh standar

    def __init__(self):
        # Ambang batas HSV untuk HP Bar
        self.hp_green_lower = np.array([35, 70, 70], dtype=np.uint8)
        self.hp_green_upper = np.array([85, 255, 255], dtype=np.uint8)
        self.hp_red1_lower = np.array([0, 100, 100], dtype=np.uint8)
        self.hp_red1_upper = np.array([10, 255, 255], dtype=np.uint8)
        self.hp_red2_lower = np.array([170, 100, 100], dtype=np.uint8)
        self.hp_red2_upper = np.array([180, 255, 255], dtype=np.uint8)

        # Ambang batas HSV untuk Stamina Bar (Kuning/Gold)
        self.stamina_lower = np.array([18, 120, 140], dtype=np.uint8)
        self.stamina_upper = np.array([36, 255, 255], dtype=np.uint8)

        # Ambang batas HSV untuk Titik Merah Musuh di Minimap
        self.minimap_enemy_red1_lower = np.array([0, 150, 150], dtype=np.uint8)
        self.minimap_enemy_red1_upper = np.array([10, 255, 255], dtype=np.uint8)
        self.minimap_enemy_red2_lower = np.array([170, 150, 150], dtype=np.uint8)
        self.minimap_enemy_red2_upper = np.array([180, 255, 255], dtype=np.uint8)

        # Ambang batas elemen Shield
        self.shield_colors = {
            "Pyro": (np.array([0, 150, 150], dtype=np.uint8), np.array([15, 255, 255], dtype=np.uint8)),
            "Cryo": (np.array([85, 100, 160], dtype=np.uint8), np.array([105, 255, 255], dtype=np.uint8)),
            "Hydro": (np.array([105, 140, 120], dtype=np.uint8), np.array([130, 255, 255], dtype=np.uint8)),
            "Geo": (np.array([18, 140, 140], dtype=np.uint8), np.array([32, 255, 255], dtype=np.uint8)),
            "Electro": (np.array([135, 120, 120], dtype=np.uint8), np.array([160, 255, 255], dtype=np.uint8)),
        }

    def slice_roi(self, frame: np.ndarray, roi_norm: Tuple[float, float, float, float]) -> np.ndarray:
        """Memotong ROI dari frame full-screen menggunakan NumPy slicing (zero-copy)."""
        if frame is None or frame.size == 0:
            return np.empty((0, 0, 3), dtype=np.uint8)
        h, w = frame.shape[:2]
        rx, ry, rw, rh = roi_norm
        x1 = max(0, int(rx * w))
        y1 = max(0, int(ry * h))
        x2 = min(w, int((rx + rw) * w))
        y2 = min(h, int((ry + rh) * h))
        if x2 <= x1 or y2 <= y1:
            return np.empty((0, 0, 3), dtype=np.uint8)
        return frame[y1:y2, x1:x2]

    # -------------------------------------------------------------
    # 1. LOADING SCREEN & SAFETY DETECTOR
    # -------------------------------------------------------------
    def detect_loading_screen(self, frame: np.ndarray) -> bool:
        """Mendeteksi apakah layar sedang loading (hitam pekat atau putih pekat).
        Menggunakan deviasi standar piksel. Layar loading memiliki variansi mendekati 0.
        """
        if frame is None or frame.size == 0:
            return False

        # Ambil sampel downscale cepat untuk kecepatan maksimal
        sample = frame[::16, ::16]
        if cv2 is not None:
            gray = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY)
            mean, std_dev = cv2.meanStdDev(gray)
            return float(std_dev[0][0]) < 9.0
        else:
            std_val = float(np.std(sample))
            return std_val < 9.0

    # -------------------------------------------------------------
    # 2. STATUS KARAKTER & PARTY (HP, STAMINA, BURST, SKILL)
    # -------------------------------------------------------------
    def detect_active_hp(self, frame: np.ndarray) -> Dict[str, float]:
        """Mendeteksi bar HP karakter aktif dalam rentang 0.0 s.d. 1.0."""
        roi = self.slice_roi(frame, self.ROI_ACTIVE_HP)
        if roi.size == 0:
            return {"ratio": 1.0, "is_critical": False}

        if cv2 is not None:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            mask_g = cv2.inRange(hsv, self.hp_green_lower, self.hp_green_upper)
            mask_r1 = cv2.inRange(hsv, self.hp_red1_lower, self.hp_red1_upper)
            mask_r2 = cv2.inRange(hsv, self.hp_red2_lower, self.hp_red2_upper)
            mask_hp = cv2.bitwise_or(mask_g, cv2.bitwise_or(mask_r1, mask_r2))
        else:
            b, g, r = roi[:, :, 0].astype(int), roi[:, :, 1].astype(int), roi[:, :, 2].astype(int)
            mask_g = (g > 90) & (g > (r * 1.2).astype(int)) & (g > (b * 1.2).astype(int))
            mask_r = (r > 90) & (r > (g * 1.2).astype(int)) & (r > (b * 1.2).astype(int))
            mask_hp = np.where(mask_g | mask_r, 255, 0).astype(np.uint8)

        total_hp_px = int(np.sum(mask_hp > 0))
        # Jika bar HP tidak terdeteksi sama sekali (< 20 px), karakter sedang full HP (HUD disembunyikan game)
        if total_hp_px < 20:
            return {"ratio": 1.0, "is_critical": False}

        col_sums = np.sum(mask_hp > 0, axis=0)
        filled_cols = np.sum(col_sums >= max(3, int(roi.shape[0] * 0.45)))
        total_cols = max(1, roi.shape[1])
        ratio = float(min(1.0, max(0.0, filled_cols / total_cols)))

        return {
            "ratio": ratio,
            "is_critical": ratio < 0.35,
        }

    def detect_stamina_ratio(self, frame: np.ndarray) -> float:
        """Mendeteksi arc kuning stamina karakter.
        Jika tidak terdeteksi, mengembalikan 1.0 (Genshin menyembunyikan stamina bar jika 100% penuh).
        """
        roi = self.slice_roi(frame, self.ROI_STAMINA)
        if roi.size == 0:
            return 1.0

        if cv2 is not None:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            mask_stamina = cv2.inRange(hsv, self.stamina_lower, self.stamina_upper)
        else:
            b, g, r = roi[:, :, 0].astype(int), roi[:, :, 1].astype(int), roi[:, :, 2].astype(int)
            mask_stamina = ((r > 160) & (g > 140) & (b < 100)).astype(np.uint8) * 255

        stamina_px = int(np.sum(mask_stamina > 0))
        if stamina_px < 15:
            # Stamina penuh disembunyikan
            return 1.0

        # Skala estimasi proporsional: arc stamina penuh saat aktif memiliki sekitar 180-350 piksel
        ratio = min(1.0, max(0.1, stamina_px / 280.0))
        return float(ratio)

    def is_burst_ready(self, frame: np.ndarray) -> bool:
        """Mendeteksi apakah Burst Q karakter aktif siap digunakan."""
        roi = self.slice_roi(frame, self.ROI_BURST_Q)
        if roi.size == 0:
            return False

        if cv2 is not None:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            v = hsv[:, :, 2]
            s = hsv[:, :, 1]
        else:
            v = np.max(roi, axis=2)
            cmin = np.min(roi, axis=2)
            diff = v.astype(float) - cmin.astype(float)
            s = np.where(v > 0, (diff / np.maximum(v, 1)) * 255.0, 0).astype(np.uint8)

        ch, cw = roi.shape[:2]
        cy, cx = ch // 2, cw // 2
        ry, rx = int(ch * 0.25), int(cw * 0.25)
        core_v = v[max(0, cy - ry):cy + ry, max(0, cx - rx):cx + rx]
        core_s = s[max(0, cy - ry):cy + ry, max(0, cx - rx):cx + rx]

        if core_v.size == 0:
            return False

        mean_v = float(np.mean(core_v))
        mean_s = float(np.mean(core_s))
        bright_ratio = float(np.sum(core_v > 190) / core_v.size)

        return (mean_v >= 155 and mean_s >= 40) or (bright_ratio >= 0.35)

    def is_skill_ready(self, frame: np.ndarray) -> bool:
        """Mendeteksi apakah Skill E siap digunakan (tidak sedang cooldown gelap)."""
        roi = self.slice_roi(frame, self.ROI_SKILL_E)
        if roi.size == 0:
            return True

        v_channel = np.max(roi, axis=2)
        mean_v = float(np.mean(v_channel))
        return mean_v >= 105.0

    def detect_party_slots(self, frame: np.ndarray) -> List[Dict[str, Any]]:
        """Mendeteksi status 4 slot party anggota tim di sisi kanan layar."""
        roi = self.slice_roi(frame, self.ROI_PARTY)
        slots = []
        if roi.size == 0:
            for s in range(1, 5):
                slots.append({"slot": s, "hp_ratio": 1.0, "burst_ready": False})
            return slots

        h, w = roi.shape[:2]
        slot_h = h // 4

        for s in range(4):
            sub_roi = roi[s * slot_h:(s + 1) * slot_h, :]
            # Cek HP mini bar di bawah slot
            mini_hp_roi = sub_roi[int(slot_h * 0.82):, :]
            g = mini_hp_roi[:, :, 1].astype(int)
            r = mini_hp_roi[:, :, 2].astype(int)
            hp_px = int(np.sum((g > 100) | (r > 100)))
            total_px = max(1, mini_hp_roi.shape[0] * mini_hp_roi.shape[1])
            hp_ratio = 1.0 if hp_px < 5 else min(1.0, max(0.1, hp_px / (total_px * 0.45)))

            # Cek pendaran burst di sisi kiri slot
            burst_indicator_roi = sub_roi[:, :int(w * 0.4)]
            mean_bright = float(np.mean(burst_indicator_roi))
            burst_ready = mean_bright > 135.0

            slots.append({
                "slot": s + 1,
                "hp_ratio": float(hp_ratio),
                "burst_ready": burst_ready,
            })

        return slots

    # -------------------------------------------------------------
    # 3. DETEKSI MUSUH & BEARING DARI MINIMAP (OTONOM AIM)
    # -------------------------------------------------------------
    def detect_minimap_enemies(self, frame: np.ndarray) -> Dict[str, Any]:
        """Mendeteksi titik merah musuh pada radar minimap.
        Menghitung jumlah musuh, sudut hadap (bearing deg -180 s.d. +180), dan jarak relatif.
        0 derajat = tepat di depan karakter (atas minimap).
        +90 derajat = di kanan karakter.
        -90 derajat = di kiri karakter.
        """
        roi = self.slice_roi(frame, self.ROI_MINIMAP)
        if roi.size == 0:
            return {"in_combat": False, "enemy_count": 0, "nearest_enemy_bearing_deg": 0.0, "nearest_enemy_dist": 0.0}

        # Masking warna merah titik musuh di minimap
        if cv2 is not None:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            m1 = cv2.inRange(hsv, self.minimap_enemy_red1_lower, self.minimap_enemy_red1_upper)
            m2 = cv2.inRange(hsv, self.minimap_enemy_red2_lower, self.minimap_enemy_red2_upper)
            mask_red = cv2.bitwise_or(m1, m2)
        else:
            b, g, r = roi[:, :, 0].astype(int), roi[:, :, 1].astype(int), roi[:, :, 2].astype(int)
            mask_red = ((r > 165) & (g < 85) & (b < 85)).astype(np.uint8) * 255

        # Titik tengah minimap adalah posisi karakter pemain
        h, w = roi.shape[:2]
        center_x, center_y = w / 2.0, h / 2.0

        enemy_points = []
        if cv2 is not None:
            contours, _ = cv2.findContours(mask_red, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                area = cv2.contourArea(cnt)
                # Titik musuh minimap berukuran 4 - 80 piksel
                if 4 <= area <= 120:
                    M = cv2.moments(cnt)
                    if M["m00"] > 0:
                        cx = M["m10"] / M["m00"]
                        cy = M["m01"] / M["m00"]
                        enemy_points.append((cx, cy))
        else:
            coords = np.argwhere(mask_red > 0)
            if len(coords) >= 6:
                # Fallback rata-rata koordinat
                cy, cx = np.mean(coords, axis=0)
                enemy_points.append((float(cx), float(cy)))

        if not enemy_points:
            return {
                "in_combat": False,
                "enemy_count": 0,
                "nearest_enemy_bearing_deg": 0.0,
                "nearest_enemy_dist": 0.0,
            }

        # Cari musuh terdekat dari pusat karakter
        nearest_dist = float("inf")
        nearest_bearing = 0.0

        for cx, cy in enemy_points:
            dx = cx - center_x
            dy = cy - center_y
            dist = math.hypot(dx, dy)

            if dist < nearest_dist:
                nearest_dist = dist
                # Sudut standar: dx kanan (+), dy bawah (+).
                # Di Genshin, atas layar = depan karakter (dy negatif = 0 derajat).
                # angle_rad = atan2(dx, -dy) menghasilkan:
                # 0 rad (0 deg) = lurus ke depan
                # +pi/2 rad (+90 deg) = kanan
                # -pi/2 rad (-90 deg) = kiri
                angle_rad = math.atan2(dx, -dy)
                nearest_bearing = math.degrees(angle_rad)

        return {
            "in_combat": True,
            "enemy_count": len(enemy_points),
            "nearest_enemy_bearing_deg": round(nearest_bearing, 1),
            "nearest_enemy_dist": round(nearest_dist, 1),
        }

    def detect_minimap_landmarks(self, frame: np.ndarray) -> List[Dict[str, Any]]:
        """Mendeteksi pin kustom (bintang) dan ikon Waypoint teleportasi langsung dari radar minimap.
        Mengembalikan daftar penanda visual dengan tipe, bearing sudut relatif, dan jarak radar.
        """
        roi = self.slice_roi(frame, self.ROI_MINIMAP)
        if roi.size == 0:
            return []

        h, w = roi.shape[:2]
        center_x, center_y = w / 2.0, h / 2.0
        minimap_radius = min(h, w) * 0.44

        landmarks = []

        # 1. Pin Bintang / Oculus (Putih sangat terang R, G, B > 225)
        white_mask = (roi[:, :, 0] > 225) & (roi[:, :, 1] > 225) & (roi[:, :, 2] > 225)
        if cv2 is not None:
            white_uint8 = white_mask.astype(np.uint8) * 255
            contours, _ = cv2.findContours(white_uint8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if 12 <= area <= 200:
                    M = cv2.moments(cnt)
                    if M["m00"] > 0:
                        cx = M["m10"] / M["m00"]
                        cy = M["m01"] / M["m00"]
                        dx = cx - center_x
                        dy = cy - center_y
                        dist = math.hypot(dx, dy)
                        # Abaikan jika terlalu dekat pusat (panah player) atau di luar minimap
                        if 12.0 < dist <= minimap_radius:
                            bearing_deg = math.degrees(math.atan2(dx, -dy))
                            landmarks.append({
                                "type": "pin_star",
                                "name": "Minimap Pin (Star)",
                                "radar_dist": round(dist, 1),
                                "bearing_deg": round(bearing_deg, 1),
                                "rel_x": round(dx, 1),
                                "rel_y": round(dy, 1),
                            })

        # 2. Teleport Waypoint (Cyan/Light Blue orb: B > 180, G > 175, R < 160)
        b, g, r = roi[:, :, 0].astype(int), roi[:, :, 1].astype(int), roi[:, :, 2].astype(int)
        cyan_mask = (b > 180) & (g > 175) & (r < 160)
        if cv2 is not None:
            cyan_uint8 = cyan_mask.astype(np.uint8) * 255
            contours, _ = cv2.findContours(cyan_uint8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if 10 <= area <= 220:
                    M = cv2.moments(cnt)
                    if M["m00"] > 0:
                        cx = M["m10"] / M["m00"]
                        cy = M["m01"] / M["m00"]
                        dx = cx - center_x
                        dy = cy - center_y
                        dist = math.hypot(dx, dy)
                        if 12.0 < dist <= minimap_radius:
                            bearing_deg = math.degrees(math.atan2(dx, -dy))
                            landmarks.append({
                                "type": "waypoint",
                                "name": "Teleport Waypoint",
                                "radar_dist": round(dist, 1),
                                "bearing_deg": round(bearing_deg, 1),
                                "rel_x": round(dx, 1),
                                "rel_y": round(dy, 1),
                            })

        landmarks.sort(key=lambda item: item["radar_dist"])
        return landmarks

    # -------------------------------------------------------------
    # 4. DETEKSI SHIELD MUSUH & INTERAKSI
    # -------------------------------------------------------------
    def detect_enemy_shield(self, frame: np.ndarray) -> Tuple[bool, Optional[str]]:
        """Mendeteksi apakah musuh yang ditarget memiliki shield elemen (Cryo, Pyro, Hydro, Geo, Electro)."""
        roi = self.slice_roi(frame, self.ROI_ENEMY_HP)
        if roi.size == 0:
            return False, None

        if cv2 is not None:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            for element_name, (low, high) in self.shield_colors.items():
                mask = cv2.inRange(hsv, low, high)
                if int(np.sum(mask > 0)) > 60:
                    return True, element_name

        return False, None

    def detect_interact_prompt(self, frame: np.ndarray) -> Dict[str, Any]:
        """Mendeteksi apakah tombol prompt interaksi [F] muncul di layar."""
        roi = self.slice_roi(frame, self.ROI_INTERACT_F)
        if roi.size == 0:
            return {"prompt_visible": False, "key": "F", "text": ""}

        # Ikon F putih terang dengan kontras kuat
        white_px = int(np.sum((roi[:, :, 0] > 215) & (roi[:, :, 1] > 215) & (roi[:, :, 2] > 215)))
        visible = white_px >= 35

        return {
            "prompt_visible": visible,
            "key": "F",
            "text": "Interact" if visible else "",
        }

    def detect_dialog_open(self, frame: np.ndarray) -> bool:
        """Mendeteksi apakah kotak dialog NPC sedang aktif terbuka."""
        roi = self.slice_roi(frame, self.ROI_DIALOG)
        if roi.size == 0:
            return False

        # Kotak dialog Genshin adalah panel gelap transparan (rata-rata gelap < 45) dengan teks terang
        mean_val = float(np.mean(roi))
        white_px = int(np.sum((roi[:, :, 0] > 200) & (roi[:, :, 1] > 200) & (roi[:, :, 2] > 200)))
        return (mean_val < 75.0) and (white_px > 50)

    # -------------------------------------------------------------
    # 5. MASTER STATE BUILDER (STANDARISASI SKEMA JSON)
    # -------------------------------------------------------------
    def build_state(
        self,
        frame: np.ndarray,
        world_pos: Optional[List[float]] = None,
        heading_deg: Optional[float] = None,
        tracking_confidence: float = 0.0,
    ) -> Dict[str, Any]:
        """Menghasilkan representasi kondisi game lengkap dalam format State JSON standar (< 3 ms)."""
        is_loading = self.detect_loading_screen(frame)

        if is_loading:
            # Jika sedang loading screen, seluruh state dibekukan demi keamanan
            return {
                "timestamp": round(time.time(), 3),
                "ui": {"is_loading": True, "dialog_open": False, "minimap_visible": False},
                "player": {"active_slot": 1, "stamina_ratio": 1.0, "active_hp": {"ratio": 1.0, "is_critical": False}, "team": []},
                "combat": {"in_combat": False, "nearest_enemy_bearing_deg": 0.0, "enemy_count": 0, "has_shield_target": False, "shield_element": None},
                "interaction": {"prompt_visible": False, "key": "F", "text": ""},
                "landmarks": [],
                "navigation": {"world_pos": world_pos or [0.0, 0.0], "heading_deg": heading_deg or 0.0, "tracking_confidence": tracking_confidence},
            }

        hp_info = self.detect_active_hp(frame)
        stamina = self.detect_stamina_ratio(frame)
        party = self.detect_party_slots(frame)
        combat = self.detect_minimap_enemies(frame)
        landmarks = self.detect_minimap_landmarks(frame)
        has_shield, shield_elem = self.detect_enemy_shield(frame)
        interact = self.detect_interact_prompt(frame)
        dialog_open = self.detect_dialog_open(frame)

        return {
            "timestamp": round(time.time(), 3),
            "ui": {
                "is_loading": False,
                "dialog_open": dialog_open,
                "minimap_visible": True,
            },
            "player": {
                "active_slot": 1,
                "active_hp": hp_info,
                "stamina_ratio": round(stamina, 2),
                "burst_ready": self.is_burst_ready(frame),
                "skill_ready": self.is_skill_ready(frame),
                "team": party,
            },
            "combat": {
                "in_combat": combat["in_combat"],
                "nearest_enemy_bearing_deg": combat["nearest_enemy_bearing_deg"],
                "nearest_enemy_dist": combat["nearest_enemy_dist"],
                "enemy_count": combat["enemy_count"],
                "has_shield_target": has_shield,
                "shield_element": shield_elem,
            },
            "interaction": interact,
            "landmarks": landmarks,
            "navigation": {
                "world_pos": world_pos or [0.0, 0.0],
                "heading_deg": heading_deg or 0.0,
                "tracking_confidence": tracking_confidence,
            },
        }
