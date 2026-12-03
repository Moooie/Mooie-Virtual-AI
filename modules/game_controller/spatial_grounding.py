"""Parameterized Perception Tools.

Semua ambang warna, region, geometri minimap, dan nilai keputusan lain
datang dari pemanggil (LLM). Tidak ada detektor otomatis, konstanta UI,
atau heuristik keputusan yang berjalan sendiri di modul ini.
"""

import logging
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from .yolo_detector import ONNXDetector

logger = logging.getLogger("SpatialGrounding")

try:
    from rapidocr_onnxruntime import RapidOCR

    _ocr_instance = RapidOCR()
except Exception as e:  # pragma: no cover - depends on optional runtime
    logger.warning("[SpatialGrounding] RapidOCR tidak tersedia: %s", e)
    _ocr_instance = None


def _is_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float))


class SpatialGroundingEngine:
    """Kumpulan tool persepsi opsional yang seluruh parameternya eksplisit."""

    TOOL_REQUIRED_PARAMS: Dict[str, Tuple[str, ...]] = {
        "ocr": ("region",),
        "detect_objects": ("region", "confidence"),
        "match_icon": ("template_path", "region", "max_matches", "threshold"),
        "color_palette": ("region", "clusters", "sample_step"),
        "color_mask_stats": ("region", "hue_range", "sat_min", "val_min", "min_pixels"),
        "minimap_palette": ("minimap", "clusters", "sample_step"),
        "grid": ("spacing", "label_every", "mark_last_click"),
        "crop": ("region", "scale", "grid_spacing", "mark_last_click"),
        "anchor_point": ("ratios",),
        "point_offset": ("from_x", "from_y", "to_x", "to_y"),
        "region_delta": ("region", "pixel_threshold"),
        "minimap_hazards": (
            "minimap",
            "hue_range",
            "sat_min",
            "val_min",
            "probe_offset_ratio",
            "probe_radius_ratio",
            "min_pixels",
        ),
        "minimap_corridor": (
            "minimap",
            "hue_range",
            "sat_min",
            "val_min",
            "center_radius_ratio",
            "min_pixels",
        ),
        "minimap_road": (
            "minimap",
            "hue_range",
            "sat_min",
            "val_min",
            "min_pixels",
        ),
        "minimap_odometry": ("minimap", "crop_ratio"),
        "frame_delta": (),
    }

    def __init__(self, yolo_model_path: Optional[str] = None):
        self.ocr = _ocr_instance
        self.yolo = ONNXDetector(yolo_model_path)

    # -------------------------------------------------------------
    # VALIDASI PARAMETER
    # -------------------------------------------------------------
    @classmethod
    def list_tools(cls) -> List[str]:
        return sorted(cls.TOOL_REQUIRED_PARAMS)

    @classmethod
    def _check_required(cls, params: Dict[str, Any]) -> Optional[str]:
        missing = [
            name
            for name in cls.TOOL_REQUIRED_PARAMS.get(params.get("_tool", ""), ())
            if name not in params or params[name] is None or params[name] == ""
        ]
        if missing:
            return f"Parameter wajib belum diisi: {', '.join(missing)}."
        return None

    @staticmethod
    def _number(params: Dict[str, Any], name: str) -> float:
        value = params.get(name)
        if not _is_number(value):
            raise ValueError(f"Parameter '{name}' harus berupa angka.")
        return float(value)

    @staticmethod
    def _integer(params: Dict[str, Any], name: str) -> int:
        value = params.get(name)
        if isinstance(value, bool) or not isinstance(value, int):
            if isinstance(value, float) and value.is_integer():
                return int(value)
            raise ValueError(f"Parameter '{name}' harus berupa bilangan bulat.")
        return int(value)

    @staticmethod
    def _frame_bounds(frame: np.ndarray) -> Tuple[int, int]:
        if frame is None or frame.size == 0:
            raise ValueError("Frame layar tidak tersedia.")
        return frame.shape[1], frame.shape[0]

    @classmethod
    def _region(cls, frame: np.ndarray, region: Any) -> Tuple[int, int, int, int]:
        if not isinstance(region, (list, tuple)) or len(region) != 4:
            raise ValueError("Parameter 'region' harus berisi empat nilai [x1, y1, x2, y2].")
        if not all(_is_number(v) for v in region):
            raise ValueError("Parameter 'region' harus berisi angka.")
        x1, y1, x2, y2 = (int(round(float(v))) for v in region)
        width, height = cls._frame_bounds(frame)
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError(
                f"Region ({x1}, {y1}, {x2}, {y2}) berada di luar batas frame "
                f"{width}x{height}."
            )
        return x1, y1, x2, y2

    @classmethod
    def _minimap(
        cls, frame: np.ndarray, minimap: Any
    ) -> Tuple[int, int, int]:
        if not isinstance(minimap, (list, tuple)) or len(minimap) != 3:
            raise ValueError("Parameter 'minimap' harus berisi [cx, cy, radius].")
        if not all(_is_number(v) for v in minimap):
            raise ValueError("Parameter 'minimap' harus berisi angka.")
        cx, cy, radius = (int(round(float(v))) for v in minimap)
        width, height = cls._frame_bounds(frame)
        if radius <= 0:
            raise ValueError("Radius minimap harus lebih besar dari nol.")
        if not (radius <= cx <= width - radius and radius <= cy <= height - radius):
            raise ValueError("Area minimap berada di luar batas frame.")
        return cx, cy, radius

    @staticmethod
    def _hue_range(params: Dict[str, Any]) -> Tuple[int, int]:
        hue = params.get("hue_range")
        if not isinstance(hue, (list, tuple)) or len(hue) != 2:
            raise ValueError("Parameter 'hue_range' harus berisi dua nilai hue.")
        h1, h2 = int(hue[0]), int(hue[1])
        if not (0 <= h1 <= 179 and 0 <= h2 <= 179):
            raise ValueError("Nilai hue harus berada pada rentang nol sampai seratus tujuh puluh sembilan.")
        return h1, h2

    @staticmethod
    def _color_limits(params: Dict[str, Any]) -> Tuple[int, int]:
        sat_min = int(params.get("sat_min"))
        val_min = int(params.get("val_min"))
        if not (0 <= sat_min <= 255 and 0 <= val_min <= 255):
            raise ValueError("Nilai sat_min dan val_min harus berada pada rentang nol sampai dua ratus lima puluh lima.")
        return sat_min, val_min

    @classmethod
    def _color_mask(
        cls,
        image_bgr: np.ndarray,
        hue_range: Tuple[int, int],
        sat_min: int,
        val_min: int,
    ) -> np.ndarray:
        hsv = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2HSV)
        h1, h2 = hue_range
        lower = np.array([h1, sat_min, val_min], dtype=np.uint8)
        upper = np.array([h2, 255, 255], dtype=np.uint8)
        if h1 <= h2:
            return cv2.inRange(hsv, lower, upper)
        lower_wrap = np.array([0, sat_min, val_min], dtype=np.uint8)
        upper_wrap = np.array([h2, 255, 255], dtype=np.uint8)
        lower_hi = np.array([h1, sat_min, val_min], dtype=np.uint8)
        upper_hi = np.array([179, 255, 255], dtype=np.uint8)
        return cv2.bitwise_or(
            cv2.inRange(hsv, lower_wrap, upper_wrap),
            cv2.inRange(hsv, lower_hi, upper_hi),
        )

    @staticmethod
    def _boolean(params: Dict[str, Any], name: str) -> bool:
        value = params.get(name)
        if not isinstance(value, bool):
            raise ValueError(f"Parameter '{name}' harus berupa boolean.")
        return value

    @classmethod
    def _sample_pixels(
        cls, image_bgr: np.ndarray, mask: np.ndarray, sample_step: int
    ) -> np.ndarray:
        if sample_step < 1:
            raise ValueError("Parameter 'sample_step' harus lebih besar dari nol.")
        sampled = image_bgr[::sample_step, ::sample_step]
        sampled_mask = mask[::sample_step, ::sample_step]
        return sampled[sampled_mask > 0]

    @classmethod
    def _palette(
        cls, pixels: np.ndarray, clusters: int, sample_step: int
    ) -> Dict[str, Any]:
        if clusters < 1:
            raise ValueError("Parameter 'clusters' harus lebih besar dari nol.")
        if pixels.shape[0] < clusters:
            raise ValueError(
                "Jumlah piksel contoh lebih sedikit daripada nilai 'clusters'."
            )
        data = pixels.astype(np.float32)
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 10, 1.0)
        _, labels, centers = cv2.kmeans(
            data, clusters, None, criteria, 1, cv2.KMEANS_PP_CENTERS
        )
        labels = labels.flatten()
        total = int(labels.size)
        palette: List[Dict[str, Any]] = []
        for index in range(clusters):
            members = data[labels == index]
            if members.shape[0] == 0:
                continue
            center = np.clip(centers[index], 0, 255).astype(np.uint8)
            hsv = cv2.cvtColor(center.reshape(1, 1, 3), cv2.COLOR_BGR2HSV)[0, 0]
            palette.append(
                {
                    "bgr": [int(v) for v in center],
                    "hsv": [int(v) for v in hsv],
                    "coverage": round(members.shape[0] / total, 4),
                    "std": round(float(np.mean(np.std(members, axis=0))), 2),
                }
            )
        palette.sort(key=lambda item: item["coverage"], reverse=True)

        hsv_all = cv2.cvtColor(
            pixels.reshape(-1, 1, 3).astype(np.uint8), cv2.COLOR_BGR2HSV
        ).reshape(-1, 3)
        median = np.median(hsv_all, axis=0)
        return {
            "palette": palette,
            "median_hsv": [int(round(float(v))) for v in median],
            "min_max_hsv": [
                [int(v) for v in hsv_all.min(axis=0)],
                [int(v) for v in hsv_all.max(axis=0)],
            ],
            "pixel_count": total,
            "sample_step": sample_step,
        }

    @staticmethod
    def _draw_grid(
        image: np.ndarray,
        spacing: int,
        label_every: int,
        scale: float,
        offset_x: int,
        offset_y: int,
    ) -> None:
        height, width = image.shape[:2]
        color = (0, 255, 0)
        for x in range(0, width, spacing):
            cv2.line(image, (x, 0), (x, height), color, 1)
            if label_every > 0 and (x // spacing) % label_every == 0:
                label = str(offset_x + int(round(x / scale)))
                cv2.putText(
                    image, label, (x + 2, 13), cv2.FONT_HERSHEY_SIMPLEX,
                    0.35, color, 1, cv2.LINE_AA,
                )
        for y in range(0, height, spacing):
            cv2.line(image, (0, y), (width, y), color, 1)
            if label_every > 0 and (y // spacing) % label_every == 0:
                label = str(offset_y + int(round(y / scale)))
                cv2.putText(
                    image, label, (2, y + 13), cv2.FONT_HERSHEY_SIMPLEX,
                    0.35, color, 1, cv2.LINE_AA,
                )

    @staticmethod
    def _draw_click(
        image: np.ndarray,
        last_click: Dict[str, Any],
        scale: float,
        offset_x: int,
        offset_y: int,
    ) -> bool:
        try:
            px = int(round((float(last_click["x"]) - offset_x) * scale))
            py = int(round((float(last_click["y"]) - offset_y) * scale))
        except (KeyError, TypeError, ValueError):
            return False
        height, width = image.shape[:2]
        if not (0 <= px < width and 0 <= py < height):
            return False
        cv2.drawMarker(image, (px, py), (0, 0, 255), cv2.MARKER_CROSS, 24, 2)
        return True

    # -------------------------------------------------------------
    # TOOL IMPLEMENTATIONS
    # -------------------------------------------------------------
    def _tool_ocr(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        if self.ocr is None:
            return {"ok": False, "error": "OCR tidak tersedia di lingkungan ini."}
        x1, y1, x2, y2 = self._region(frame, params["region"])
        roi = frame[y1:y2, x1:x2]
        data, _ = self.ocr(roi)
        texts = []
        for item in data or []:
            try:
                box, text, confidence = item[0], str(item[1]), float(item[2])
            except (TypeError, ValueError, IndexError):
                continue
            xs = [int(point[0]) + x1 for point in box]
            ys = [int(point[1]) + y1 for point in box]
            texts.append(
                {
                    "text": text,
                    "confidence": round(confidence, 4),
                    "box": [min(xs), min(ys), max(xs), max(ys)],
                }
            )
        return {"ok": True, "texts": texts}

    def _tool_detect_objects(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        x1, y1, x2, y2 = self._region(frame, params["region"])
        confidence = self._number(params, "confidence")
        if not (0.0 <= confidence <= 1.0):
            raise ValueError("Parameter 'confidence' harus berada pada rentang nol sampai satu.")
        roi = frame[y1:y2, x1:x2]
        detections = self.yolo.detect(roi, conf_threshold=confidence)
        results = []
        for det in detections:
            bx1, by1, bx2, by2 = det["box"]
            results.append(
                {
                    "label": det["label"],
                    "score": det["score"],
                    "box": [bx1 + x1, by1 + y1, bx2 + x1, by2 + y1],
                    "cx": det["cx"] + x1,
                    "cy": det["cy"] + y1,
                }
            )
        return {"ok": True, "objects": results}

    def _tool_match_icon(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        from .icon_matcher import MultiScaleIconMatcher

        template_path = str(params["template_path"])
        x1, y1, x2, y2 = self._region(frame, params["region"])
        max_matches = self._integer(params, "max_matches")
        threshold = self._number(params, "threshold")
        if max_matches <= 0:
            raise ValueError("Parameter 'max_matches' harus lebih besar dari nol.")
        if not (0.0 <= threshold <= 1.0):
            raise ValueError("Parameter 'threshold' harus berada pada rentang nol sampai satu.")

        matcher = MultiScaleIconMatcher(template_path=template_path, threshold=threshold)
        matches = matcher.match(frame, search_region=(x1, y1, x2, y2), max_matches=max_matches)
        return {"ok": True, "matches": matches}

    def _tool_color_palette(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        x1, y1, x2, y2 = self._region(frame, params["region"])
        clusters = self._integer(params, "clusters")
        sample_step = self._integer(params, "sample_step")
        roi = frame[y1:y2, x1:x2]
        mask = np.full(roi.shape[:2], 255, dtype=np.uint8)
        pixels = self._sample_pixels(roi, mask, sample_step)
        if pixels.shape[0] == 0:
            raise ValueError("Tidak ada piksel yang dapat dicuplik di region tersebut.")
        result = self._palette(pixels, clusters, sample_step)
        result["ok"] = True
        result["region"] = [x1, y1, x2, y2]
        return result

    def _tool_minimap_palette(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        cx, cy, radius = self._minimap(frame, params["minimap"])
        clusters = self._integer(params, "clusters")
        sample_step = self._integer(params, "sample_step")
        mask = np.zeros(frame.shape[:2], dtype=np.uint8)
        cv2.circle(mask, (cx, cy), radius, 255, -1)
        pixels = self._sample_pixels(frame, mask, sample_step)
        if pixels.shape[0] == 0:
            raise ValueError("Tidak ada piksel yang dapat dicuplik di area minimap.")
        result = self._palette(pixels, clusters, sample_step)
        result["ok"] = True
        result["minimap"] = [cx, cy, radius]
        return result

    def _tool_color_mask_stats(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        x1, y1, x2, y2 = self._region(frame, params["region"])
        hue_range = self._hue_range(params)
        sat_min, val_min = self._color_limits(params)
        min_pixels = self._integer(params, "min_pixels")
        if min_pixels <= 0:
            raise ValueError("Parameter 'min_pixels' harus lebih besar dari nol.")

        roi = frame[y1:y2, x1:x2]
        mask = self._color_mask(roi, hue_range, sat_min, val_min)
        total = int(mask.size)
        count = int(np.count_nonzero(mask))
        _, _, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)

        blobs: List[Dict[str, Any]] = []
        for index in range(1, stats.shape[0]):
            area = int(stats[index, cv2.CC_STAT_AREA])
            if area < min_pixels:
                continue
            bx = int(stats[index, cv2.CC_STAT_LEFT])
            by = int(stats[index, cv2.CC_STAT_TOP])
            bw = int(stats[index, cv2.CC_STAT_WIDTH])
            bh = int(stats[index, cv2.CC_STAT_HEIGHT])
            blobs.append(
                {
                    "bbox": [bx + x1, by + y1, bx + bw + x1, by + bh + y1],
                    "centroid": [
                        int(round(float(centroids[index][0]) + x1)),
                        int(round(float(centroids[index][1]) + y1)),
                    ],
                    "area": area,
                }
            )
        blobs.sort(key=lambda item: item["area"], reverse=True)

        overall = None
        if count > 0:
            ys, xs = np.nonzero(mask)
            overall = [
                int(round(float(xs.mean()) + x1)),
                int(round(float(ys.mean()) + y1)),
            ]

        return {
            "ok": True,
            "region": [x1, y1, x2, y2],
            "coverage": round(count / total, 4) if total else 0.0,
            "pixels": count,
            "blob_count": len(blobs),
            "largest_blob": blobs[0] if blobs else None,
            "blobs": blobs,
            "overall_centroid": overall,
        }

    def _tool_grid(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        spacing = self._integer(params, "spacing")
        label_every = self._integer(params, "label_every")
        mark_last_click = self._boolean(params, "mark_last_click")
        if spacing <= 0:
            raise ValueError("Parameter 'spacing' harus lebih besar dari nol.")
        if label_every < 0:
            raise ValueError("Parameter 'label_every' tidak boleh negatif.")

        annotated = frame.copy()
        self._draw_grid(annotated, spacing, label_every, 1.0, 0, 0)
        marked = False
        last_click = params.get("_last_click")
        if mark_last_click and isinstance(last_click, dict):
            marked = self._draw_click(annotated, last_click, 1.0, 0, 0)
        return {
            "ok": True,
            "image": annotated,
            "image_role": "frame",
            "spacing": spacing,
            "label_every": label_every,
            "crosshair": marked,
        }

    def _tool_crop(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        x1, y1, x2, y2 = self._region(frame, params["region"])
        scale = self._number(params, "scale")
        grid_spacing = self._integer(params, "grid_spacing")
        mark_last_click = self._boolean(params, "mark_last_click")
        if scale <= 0:
            raise ValueError("Parameter 'scale' harus lebih besar dari nol.")
        if grid_spacing <= 0:
            raise ValueError("Parameter 'grid_spacing' harus lebih besar dari nol.")

        roi = frame[y1:y2, x1:x2]
        out = cv2.resize(
            roi, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST
        )
        self._draw_grid(
            out, max(1, int(round(grid_spacing * scale))), 1, scale, x1, y1
        )
        marked = False
        last_click = params.get("_last_click")
        if mark_last_click and isinstance(last_click, dict):
            marked = self._draw_click(out, last_click, scale, x1, y1)
        return {
            "ok": True,
            "image": out,
            "image_role": "crop",
            "region": [x1, y1, x2, y2],
            "offset": [x1, y1],
            "scale": scale,
            "grid_spacing": grid_spacing,
            "size": [int(out.shape[1]), int(out.shape[0])],
            "crosshair": marked,
        }

    def _tool_anchor_point(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        ratios = params["ratios"]
        if not isinstance(ratios, (list, tuple)) or len(ratios) != 2:
            raise ValueError("Parameter 'ratios' harus berisi dua angka rasio.")
        if not all(_is_number(v) for v in ratios):
            raise ValueError("Parameter 'ratios' harus berisi angka.")
        rx, ry = float(ratios[0]), float(ratios[1])
        if not (0.0 <= rx < 1.0 and 0.0 <= ry < 1.0):
            raise ValueError("Nilai rasio harus dari nol sampai kurang dari satu.")
        width, height = self._frame_bounds(frame)
        return {
            "ok": True,
            "point": [int(round(rx * width)), int(round(ry * height))],
            "ratios": [rx, ry],
            "frame": [width, height],
        }

    def _tool_point_offset(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        from_x = self._number(params, "from_x")
        from_y = self._number(params, "from_y")
        to_x = self._number(params, "to_x")
        to_y = self._number(params, "to_y")
        return {
            "ok": True,
            "delta": [round(to_x - from_x, 2), round(to_y - from_y, 2)],
            "target": [int(round(to_x)), int(round(to_y))],
            "distance": round(math.hypot(to_x - from_x, to_y - from_y), 2),
        }

    def _tool_region_delta(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        previous = params.get("_previous_frame")
        if previous is None or previous.size == 0:
            return {"ok": False, "error": "Frame sebelumnya belum tersedia untuk region_delta."}
        x1, y1, x2, y2 = self._region(frame, params["region"])
        threshold = self._integer(params, "pixel_threshold")
        if threshold < 0:
            raise ValueError("Parameter 'pixel_threshold' tidak boleh negatif.")

        region_a = previous[y1:y2, x1:x2]
        region_b = frame[y1:y2, x1:x2]
        if region_a.shape != region_b.shape:
            return {"ok": False, "error": "Ukuran region pada frame sebelumnya berbeda."}

        diff = cv2.absdiff(region_a, region_b)
        gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
        total = int(gray.size)
        changed = int(np.count_nonzero(gray > threshold))
        return {
            "ok": True,
            "region": [x1, y1, x2, y2],
            "delta": round(float(np.mean(gray)) / 255.0, 4) if total else 0.0,
            "changed_ratio": round(changed / total, 4) if total else 0.0,
            "changed_pixels": changed,
            "mean_absdiff": round(float(np.mean(gray)), 2) if total else 0.0,
            "max_absdiff": int(gray.max()) if total else 0,
            "pixel_threshold": threshold,
        }

    def _tool_minimap_hazards(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        cx, cy, radius = self._minimap(frame, params["minimap"])
        hue_range = self._hue_range(params)
        sat_min, val_min = self._color_limits(params)
        offset_ratio = self._number(params, "probe_offset_ratio")
        probe_ratio = self._number(params, "probe_radius_ratio")
        min_pixels = self._integer(params, "min_pixels")
        if offset_ratio <= 0 or probe_ratio <= 0 or min_pixels <= 0:
            raise ValueError("Parameter probe dan min_pixels harus lebih besar dari nol.")

        x1, y1 = cx - radius, cy - radius
        roi = frame[y1 : cy + radius, x1 : cx + radius]
        mask = self._color_mask(roi, hue_range, sat_min, val_min)

        offset = int(round(radius * offset_ratio))
        probe_radius = max(1, int(round(radius * probe_ratio)))
        probes = [
            ("front", 0.0),
            ("left", -90.0),
            ("right", 90.0),
            ("back", 180.0),
        ]
        hazards: List[Dict[str, Any]] = []
        for direction, angle_deg in probes:
            radians = math.radians(angle_deg)
            px = int(round(cx + offset * math.sin(radians)))
            py = int(round(cy - offset * math.cos(radians)))
            local_x = px - x1
            local_y = py - y1
            sx1, sy1 = max(0, local_x - probe_radius), max(0, local_y - probe_radius)
            sx2 = min(mask.shape[1], local_x + probe_radius + 1)
            sy2 = min(mask.shape[0], local_y + probe_radius + 1)
            if sx2 <= sx1 or sy2 <= sy1:
                continue
            pixels = int(np.count_nonzero(mask[sy1:sy2, sx1:sx2]))
            if pixels >= min_pixels:
                hazards.append(
                    {
                        "type": f"water_{direction}",
                        "direction": direction,
                        "angle_deg": angle_deg,
                        "pixels": pixels,
                        "x": px,
                        "y": py,
                    }
                )

        center_pixels = int(np.count_nonzero(mask[radius - probe_radius : radius + probe_radius + 1,
                                                  radius - probe_radius : radius + probe_radius + 1]))
        if center_pixels >= min_pixels:
            hazards.append(
                {
                    "type": "in_water",
                    "direction": "center",
                    "angle_deg": 0.0,
                    "pixels": center_pixels,
                    "x": cx,
                    "y": cy,
                }
            )
        return {"ok": True, "hazards": hazards}

    def _tool_minimap_corridor(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        cx, cy, radius = self._minimap(frame, params["minimap"])
        hue_range = self._hue_range(params)
        sat_min, val_min = self._color_limits(params)
        center_ratio = self._number(params, "center_radius_ratio")
        min_pixels = self._integer(params, "min_pixels")
        if center_ratio <= 0 or min_pixels <= 0:
            raise ValueError("Parameter center_radius_ratio dan min_pixels harus lebih besar dari nol.")

        x1, y1 = cx - radius, cy - radius
        roi = frame[y1 : cy + radius, x1 : cx + radius]
        mask = self._color_mask(roi, hue_range, sat_min, val_min)

        center_radius = max(1, int(round(radius * center_ratio)))
        center_pixels = int(
            np.count_nonzero(
                mask[
                    radius - center_radius : radius + center_radius + 1,
                    radius - center_radius : radius + center_radius + 1,
                ]
            )
        )
        if center_pixels >= min_pixels:
            return {
                "ok": True,
                "is_on_corridor": True,
                "recovery_sector": "center",
                "center_pixels": center_pixels,
            }

        ys, xs = np.nonzero(mask)
        if len(xs) == 0:
            return {"ok": True, "is_on_corridor": False, "recovery_sector": None, "center_pixels": 0}

        global_xs = xs + x1
        global_ys = ys + y1
        distances = (global_xs - cx) ** 2 + (global_ys - cy) ** 2
        nearest = int(np.argmin(distances))
        nearest_x = int(global_xs[nearest])
        nearest_y = int(global_ys[nearest])
        sector = "left" if nearest_x < cx else "right"
        return {
            "ok": True,
            "is_on_corridor": False,
            "recovery_sector": sector,
            "nearest_road_point": [nearest_x, nearest_y],
            "center_pixels": center_pixels,
        }

    def _tool_minimap_road(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        cx, cy, radius = self._minimap(frame, params["minimap"])
        hue_range = self._hue_range(params)
        sat_min, val_min = self._color_limits(params)
        min_pixels = self._integer(params, "min_pixels")
        if min_pixels <= 0:
            raise ValueError("Parameter 'min_pixels' harus lebih besar dari nol.")

        x1, y1 = cx - radius, cy - radius
        roi = frame[y1 : cy + radius, x1 : cx + radius]
        mask = self._color_mask(roi, hue_range, sat_min, val_min)
        ys, xs = np.nonzero(mask)
        if len(xs) < min_pixels:
            return {"ok": True, "road": None}

        local = np.column_stack((xs.astype(np.float32), ys.astype(np.float32)))
        vx, vy, _, _ = cv2.fitLine(local, cv2.DIST_L2, 0, 0.01, 0.01).flatten()
        vx, vy = float(vx), float(vy)
        # Arahkan sumbu jalan ke depan (komponen layar ke atas) tanpa membalik garis.
        if vy > 0:
            vx, vy = -vx, -vy
        heading_deg = math.degrees(math.atan2(vx, -vy))

        mean_x = float(np.mean(xs)) - radius
        mean_y = float(np.mean(ys)) - radius
        offset_deg = math.degrees(math.atan2(mean_x, -mean_y))

        return {
            "ok": True,
            "road": {
                "heading_deg": round(heading_deg, 2),
                "offset_deg": round(offset_deg, 2),
                "pixels": int(len(xs)),
                "center": [cx, cy],
                "radius": radius,
            },
        }

    def _tool_minimap_odometry(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        previous = params.get("_previous_frame")
        if previous is None or previous.size == 0:
            return {"ok": False, "error": "Frame sebelumnya belum tersedia untuk odometri."}
        cx, cy, radius = self._minimap(frame, params["minimap"])
        crop_ratio = self._number(params, "crop_ratio")
        if not (0.0 < crop_ratio <= 1.0):
            raise ValueError("Parameter 'crop_ratio' harus lebih besar dari nol dan tidak melebihi satu.")

        crop_radius = max(1, int(round(radius * crop_ratio)))
        y1, y2 = cy - crop_radius, cy + crop_radius
        x1, x2 = cx - crop_radius, cx + crop_radius
        crop_a = previous[y1:y2, x1:x2]
        crop_b = frame[y1:y2, x1:x2]
        if crop_a.size == 0 or crop_b.size == 0:
            return {"ok": False, "error": "Area minimap tidak dapat dipotong dari frame."}

        gray_a = cv2.cvtColor(crop_a, cv2.COLOR_BGR2GRAY).astype(np.float32)
        gray_b = cv2.cvtColor(crop_b, cv2.COLOR_BGR2GRAY).astype(np.float32)
        (shift_x, shift_y), response = cv2.phaseCorrelate(gray_a, gray_b)
        return {
            "ok": True,
            "shift_px": [round(float(shift_x), 4), round(float(shift_y), 4)],
            "magnitude_px": round(math.hypot(float(shift_x), float(shift_y)), 4),
            "response": round(float(response), 4),
        }

    def _tool_frame_delta(self, frame: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        previous = params.get("_previous_frame")
        if previous is None or previous.size == 0:
            return {"ok": False, "error": "Frame sebelumnya belum tersedia untuk frame_delta."}
        return {"ok": True, "delta": self.compute_visual_delta(previous, frame)}

    # -------------------------------------------------------------
    # DISPATCHER
    # -------------------------------------------------------------
    def run_tool(
        self,
        name: str,
        frame: np.ndarray,
        params: Optional[Dict[str, Any]] = None,
        previous_frame: Optional[np.ndarray] = None,
        last_click: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Menjalankan tool persepsi berdasarkan nama dan parameter eksplisit."""
        tool = str(name or "").lower().strip()
        if tool not in self.TOOL_REQUIRED_PARAMS:
            return {"ok": False, "tool": tool, "error": f"Tool persepsi '{tool}' tidak dikenal."}

        values = dict(params or {})
        values["_tool"] = tool
        if previous_frame is not None:
            values["_previous_frame"] = previous_frame
        if last_click is not None:
            values["_last_click"] = last_click

        missing = self._check_required(values)
        if missing:
            return {"ok": False, "tool": tool, "error": missing}

        try:
            if tool == "ocr":
                result = self._tool_ocr(frame, values)
            elif tool == "detect_objects":
                result = self._tool_detect_objects(frame, values)
            elif tool == "match_icon":
                result = self._tool_match_icon(frame, values)
            elif tool == "color_palette":
                result = self._tool_color_palette(frame, values)
            elif tool == "color_mask_stats":
                result = self._tool_color_mask_stats(frame, values)
            elif tool == "minimap_palette":
                result = self._tool_minimap_palette(frame, values)
            elif tool == "grid":
                result = self._tool_grid(frame, values)
            elif tool == "crop":
                result = self._tool_crop(frame, values)
            elif tool == "anchor_point":
                result = self._tool_anchor_point(frame, values)
            elif tool == "point_offset":
                result = self._tool_point_offset(frame, values)
            elif tool == "region_delta":
                result = self._tool_region_delta(frame, values)
            elif tool == "minimap_hazards":
                result = self._tool_minimap_hazards(frame, values)
            elif tool == "minimap_corridor":
                result = self._tool_minimap_corridor(frame, values)
            elif tool == "minimap_road":
                result = self._tool_minimap_road(frame, values)
            elif tool == "minimap_odometry":
                result = self._tool_minimap_odometry(frame, values)
            else:
                result = self._tool_frame_delta(frame, values)
        except (ValueError, TypeError) as e:
            return {"ok": False, "tool": tool, "error": str(e)}
        except Exception as e:
            logger.warning("[SpatialGrounding] Tool '%s' error: %s", tool, e)
            return {"ok": False, "tool": tool, "error": f"Tool gagal dijalankan: {e}"}

        result["tool"] = tool
        return result

    # -------------------------------------------------------------
    # PURE HELPERS (TANPA KEPUTUSAN)
    # -------------------------------------------------------------
    @staticmethod
    def compute_visual_delta(frame_a: Optional[np.ndarray], frame_b: Optional[np.ndarray]) -> float:
        """Menghitung rata-rata perbedaan mutlak dua frame, tanpa ambang keputusan."""
        if frame_a is None or frame_b is None:
            return 1.0
        if frame_a.size == 0 or frame_b.size == 0:
            return 1.0
        if frame_a.shape != frame_b.shape:
            return 1.0
        try:
            gray_a = cv2.cvtColor(frame_a, cv2.COLOR_BGR2GRAY) if frame_a.ndim == 3 else frame_a
            gray_b = cv2.cvtColor(frame_b, cv2.COLOR_BGR2GRAY) if frame_b.ndim == 3 else frame_b
            delta = float(np.mean(cv2.absdiff(gray_a, gray_b)) / 255.0)
            return round(min(1.0, max(0.0, delta)), 4)
        except Exception:
            return 1.0
