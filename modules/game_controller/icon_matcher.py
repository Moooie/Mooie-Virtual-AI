"""Multi-Scale Icon Matcher untuk elemen visual game (Waypoint, Boss, Domain, Statue).
Mendukung pencocokan template multi-skala lintas resolusi (720p, 1080p, 1440p, 4K)
dengan Alpha Masking, Non-Maximum Suppression (NMS), dan verifikasi inti warna.
"""

import os
import logging
from typing import Dict, Any, List, Optional, Tuple
import cv2
import numpy as np

logger = logging.getLogger("IconMatcher")


class MultiScaleIconMatcher:
    """Matcher template ikon multi-skala berlatensi rendah dengan Alpha Mask & NMS."""

    DEFAULT_PATHS = [
        "assets/templates/waypoint.png",
        "data/templates/waypoint.png",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "templates", "waypoint.png"),
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "templates", "waypoint.png"),
    ]

    # Tinggi standar referensi ikon waypoint pada layar 1080p (sekitar 42 piksel)
    BASE_REFERENCE_HEIGHT = 42

    def __init__(
        self,
        template_path: Optional[str] = None,
        scales: Optional[List[float]] = None,
        threshold: float = 0.74,
    ):
        self.template_path = template_path or "assets/templates/waypoint.png"
        # Skala relatif terhadap BASE_REFERENCE_HEIGHT (mencakup 720p zoom-out hingga 1080p/1440p zoom-in)
        self.scales = scales or [0.50, 0.60, 0.70, 0.80, 0.90, 1.0, 1.15]
        self.threshold = threshold
        self.template: Optional[np.ndarray] = None
        self.template_mask: Optional[np.ndarray] = None
        self._load_template()

    def _load_template(self):
        """Memuat citra template beserta Alpha Mask dan menormalisasi ukurannya."""
        candidates = [self.template_path] + [p for p in self.DEFAULT_PATHS if p != self.template_path]
        resolved_path = next((p for p in candidates if p and os.path.exists(p)), None)
        if not resolved_path:
            return

        try:
            raw = cv2.imread(resolved_path, cv2.IMREAD_UNCHANGED)
            if raw is None or raw.size == 0:
                return

            # Pisahkan BGR dan Alpha Channel jika PNG transparan (4 channel)
            if len(raw.shape) == 3 and raw.shape[2] == 4:
                bgr = raw[:, :, :3]
                alpha = raw[:, :, 3]
                # Potong (crop) pinggiran transparan berlebih di sekeliling ikon
                coords = cv2.findNonZero(alpha)
                if coords is not None:
                    x, y, w, h = cv2.boundingRect(coords)
                    bgr = bgr[y : y + h, x : x + w]
                    alpha = alpha[y : y + h, x : x + w]
                _, mask = cv2.threshold(alpha, 100, 255, cv2.THRESH_BINARY)
            else:
                bgr = raw[:, :, :3] if len(raw.shape) == 3 else cv2.cvtColor(raw, cv2.COLOR_GRAY2BGR)
                mask = None

            # Normalisasi ukuran template jika gambar asli terlalu besar (misal gambar HD 256x256)
            h_t, w_t = bgr.shape[:2]
            if h_t > self.BASE_REFERENCE_HEIGHT * 1.3:
                ratio = self.BASE_REFERENCE_HEIGHT / float(h_t)
                new_w = max(12, int(round(w_t * ratio)))
                new_h = self.BASE_REFERENCE_HEIGHT
                bgr = cv2.resize(bgr, (new_w, new_h), interpolation=cv2.INTER_AREA)
                if mask is not None:
                    mask = cv2.resize(mask, (new_w, new_h), interpolation=cv2.INTER_NEAREST)

            self.template = bgr
            self.template_mask = mask
            logger.info(
                "[IconMatcher] Template '%s' siap digunakan (ukuran ternormalisasi: %dx%d, mask=%s).",
                resolved_path,
                self.template.shape[1],
                self.template.shape[0],
                self.template_mask is not None,
            )
        except Exception as e:
            logger.warning("[IconMatcher] Gagal memuat template '%s': %s", resolved_path, e)
            self.template = None
            self.template_mask = None

    @staticmethod
    def _has_cyan_core(roi_bgr: np.ndarray) -> bool:
        """Memastikan kandidat ikon benar-benar memiliki inti berlian warna cyan/biru terang khas Waypoint."""
        if roi_bgr is None or roi_bgr.size == 0:
            return False
        h, w = roi_bgr.shape[:2]
        # Ambil area tengah ikon (tempat berlian cyan berada)
        cy1, cy2 = int(h * 0.20), max(int(h * 0.20) + 1, int(h * 0.80))
        cx1, cx2 = int(w * 0.20), max(int(w * 0.20) + 1, int(w * 0.80))
        core = roi_bgr[cy1:cy2, cx1:cx2]
        if core.size == 0:
            return False

        hsv = cv2.cvtColor(core, cv2.COLOR_BGR2HSV)
        # Rentang warna cyan/biru waypoint Genshin: Hue 85..112, Sat >= 100, Val >= 165
        cyan_pixels = (
            (hsv[:, :, 0] >= 85)
            & (hsv[:, :, 0] <= 112)
            & (hsv[:, :, 1] >= 100)
            & (hsv[:, :, 2] >= 165)
        )
        return int(np.sum(cyan_pixels)) >= 2

    def match(
        self,
        frame: np.ndarray,
        search_region: Optional[Tuple[int, int, int, int]] = None,
        max_matches: int = 8,
    ) -> List[Dict[str, Any]]:
        """Mencari lokasi template pada frame di berbagai skala dengan NMS global."""
        if self.template is None or frame is None or frame.size == 0:
            return []

        h_f, w_f = frame.shape[:2]
        # Secara default hindari tepi ekstrem UI atas/bawah/kanan peta
        if search_region is None:
            search_region = (int(w_f * 0.04), int(h_f * 0.06), int(w_f * 0.90), int(h_f * 0.90))

        rx1, ry1, rx2, ry2 = search_region
        rx1, ry1 = max(0, rx1), max(0, ry1)
        rx2, ry2 = min(w_f, rx2), min(h_f, ry2)
        if rx2 <= rx1 or ry2 <= ry1:
            return []

        search_img = frame[ry1:ry2, rx1:rx2]
        off_x, off_y = rx1, ry1

        th_orig, tw_orig = self.template.shape[:2]
        gray_search = cv2.cvtColor(search_img, cv2.COLOR_BGR2GRAY)
        gray_tmpl_base = cv2.cvtColor(self.template, cv2.COLOR_BGR2GRAY)

        # Sesuaikan faktor skala dengan resolusi layar aktual terhadap 1080p
        res_factor = h_f / 1080.0
        candidate_boxes: List[List[int]] = []
        candidate_scores: List[float] = []
        candidate_scales: List[float] = []

        for base_scale in self.scales:
            eff_scale = base_scale * res_factor
            scaled_w = int(round(tw_orig * eff_scale))
            scaled_h = int(round(th_orig * eff_scale))
            if scaled_w < 10 or scaled_h < 10 or scaled_w >= search_img.shape[1] or scaled_h >= search_img.shape[0]:
                continue

            if self.template_mask is not None:
                scaled_bgr = cv2.resize(self.template, (scaled_w, scaled_h), interpolation=cv2.INTER_AREA)
                scaled_mask = cv2.resize(self.template_mask, (scaled_w, scaled_h), interpolation=cv2.INTER_NEAREST)
                res = cv2.matchTemplate(search_img, scaled_bgr, cv2.TM_CCOEFF_NORMED, mask=scaled_mask)
                res = np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0)
            else:
                scaled_gray = cv2.resize(gray_tmpl_base, (scaled_w, scaled_h), interpolation=cv2.INTER_AREA)
                res = cv2.matchTemplate(gray_search, scaled_gray, cv2.TM_CCOEFF_NORMED)

            loc_y, loc_x = np.where(res >= self.threshold)
            for pt_x, pt_y in zip(loc_x, loc_y):
                score = float(res[pt_y, pt_x])
                bx1 = int(pt_x) + off_x
                by1 = int(pt_y) + off_y
                candidate_boxes.append([bx1, by1, scaled_w, scaled_h])
                candidate_scores.append(score)
                candidate_scales.append(round(eff_scale, 2))

        if not candidate_boxes:
            return []

        # Gunakan Non-Maximum Suppression (NMS) untuk memilih puncak skor terbaik di setiap lokasi
        indices = cv2.dnn.NMSBoxes(
            bboxes=candidate_boxes,
            scores=candidate_scores,
            score_threshold=self.threshold,
            nms_threshold=0.35,
        )

        results: List[Dict[str, Any]] = []
        if len(indices) > 0:
            for idx in indices.flatten():
                bx1, by1, bw, bh = candidate_boxes[idx]
                bx2, by2 = bx1 + bw, by1 + bh
                roi_check = frame[max(0, by1) : min(h_f, by2), max(0, bx1) : min(w_f, bx2)]

                # Verifikasi inti warna cyan agar tidak tertukar dengan pin kustom/batu
                if not self._has_cyan_core(roi_check):
                    continue

                results.append({
                    "x": bx1 + bw // 2,
                    "y": by1 + bh // 2,
                    "box": [bx1, by1, bx2, by2],
                    "score": round(candidate_scores[idx], 3),
                    "scale": candidate_scales[idx],
                })
                if len(results) >= max_matches:
                    break

        return results