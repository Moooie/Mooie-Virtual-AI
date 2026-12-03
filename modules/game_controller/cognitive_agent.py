"""LLM-Driven Autonomous VLA Agent.

Setiap denyut mengirim tangkapan layar ke VLM. Tidak ada detektor otomatis,
cabang niat, nilai keputusan bawaan, atau loop refleks di jalur ini.
Semua aksi dan parameternya berasal dari balasan LLM.
"""

import ast
import base64
import json
import logging
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np

from modules.config import router_client, VLM_MODEL, VLM_MAX_TOKENS
from .virtual_controller import VirtualController
from .screen_capture import ScreenCapture
from .custom_team import CustomTeamBuilder
from .genshin_combat import GenshinCombatEngine
from .safety_guard import SafetyGuard
from .learning_store import LearningStore
from .spatial_grounding import SpatialGroundingEngine
from .actions.atomic import execute_atomic_action
from .debug_viewer import get_debug_viewer

logger = logging.getLogger("CognitiveAgent")

TAG_KINDS = {"action", "observe", "tool", "goal_reached", "evidence"}
COMBAT_PLAN_PATTERN = re.compile(
    r"\[combat_plan\](.*?)\[/combat_plan\]", re.IGNORECASE | re.DOTALL
)

# Batas tampilan riwayat, bukan parameter keputusan aksi.
TICK_HISTORY_LIMIT = 12
TICK_NOTE_LIMIT = 160
SUCCESSFUL_ACTION_LIMIT = 8


class CognitiveAutonomousAgent:
    """Agen VLA yang seluruh keputusan taktisnya berasal dari LLM."""

    def __init__(
        self,
        controller: VirtualController,
        screen_cap: ScreenCapture,
        combat_engine: GenshinCombatEngine,
        safety_guard: SafetyGuard,
        voice_callback: Optional[Callable[[str, str], None]] = None,
    ):
        self.controller = controller
        self.screen_cap = screen_cap
        self.combat = combat_engine
        self.safety = safety_guard
        self.voice_callback = voice_callback

        self.learning_store = LearningStore()
        self.spatial_grounding = SpatialGroundingEngine()
        self.debug_viewer = get_debug_viewer()

        # Sesi & state otonom
        self._session_id: int = 0
        self._session_lock = threading.Lock()
        self.current_goal: Optional[str] = None
        self.is_autonomous_active: bool = False
        self.last_frame: Optional[np.ndarray] = None
        self.last_action_desc: str = "Belum ada aksi."
        self.last_action_raw: str = ""
        self.last_observation: List[Dict[str, Any]] = []
        self.last_actions: List[Dict[str, Any]] = []
        self._last_action_failed: bool = False
        self._blocking_observation: bool = False
        self.last_evidence: str = ""

        # Fakta klik dan koreksi diri (bukan keputusan)
        self._last_click: Optional[Dict[str, Any]] = None
        self._action_history: List[Dict[str, Any]] = []
        self._successful_actions: List[str] = []
        self._last_atomic_action: Optional[Dict[str, Any]] = None
        self._identical_click_streak: int = 0
        self._tick_index: int = 0
        self._tick_history: List[Dict[str, Any]] = []
        # Saran dari pengalaman sebelumnya; hanya petunjuk, bukan instruksi.
        self._goal_hints: List[Dict[str, Any]] = []
        self.capture_rect: Optional[Dict[str, int]] = None
        self.coordinate_space: str = "belum diketahui"

        # Gambar pengamatan yang menunggu dikirim pada denyut berikutnya
        self._pending_frame: Optional[np.ndarray] = None
        self._pending_images: List[np.ndarray] = []

        self._worker_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    # -------------------------------------------------------------
    # UTILITAS
    # -------------------------------------------------------------
    def emit_thought(self, speech_text: str, motion_tag: str = "talk"):
        if self.voice_callback:
            try:
                self.voice_callback(speech_text, motion_tag)
            except Exception as e:
                logger.error("[CognitiveAgent] Error saat memanggil voice callback: %s", e)

    def _frame_to_base64(self, frame: np.ndarray, quality: int = 85) -> str:
        encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), quality]
        success, buffer = cv2.imencode(".jpg", frame, encode_params)
        if not success:
            raise RuntimeError("Gagal meng-encode frame ke JPEG.")
        return base64.b64encode(buffer).decode("utf-8")

    def query_vlm_vision(
        self,
        prompt: str,
        frame: np.ndarray,
        extra_images: Optional[List[np.ndarray]] = None,
    ) -> str:
        """Mengirim prompt dan gambar layar ke model vision yang ditentukan konfigurasi."""
        images = [frame] + [img for img in (extra_images or []) if img is not None]
        content: List[Dict[str, Any]] = [{"type": "text", "text": prompt}]
        for image in images:
            image_b64 = self._frame_to_base64(image)
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                }
            )
        try:
            response = router_client.chat.completions.create(
                model=VLM_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Kamu adalah otak Vision-Language-Action yang mengamati tangkapan layar "
                            "dan memilih aksi berdasarkan gambar. Ikuti format tag yang diminta."
                        ),
                    },
                    {"role": "user", "content": content},
                ],
                max_tokens=VLM_MAX_TOKENS,
                temperature=0.2,
            )
            choice = response.choices[0]
            reply = choice.message.content or ""
            if not reply.strip():
                logger.warning(
                    "[CognitiveAgent] VLM kosong | model=%s finish=%s reasoning=%sch max_tokens=%d",
                    VLM_MODEL,
                    choice.finish_reason,
                    len(getattr(choice.message, "reasoning_content", "") or ""),
                    VLM_MAX_TOKENS,
                )
            return reply.strip()
        except Exception as e:
            logger.error("[CognitiveAgent] Gagal menghubungi VLM: %s", e)
            return ""

    # -------------------------------------------------------------
    # PROMPT
    # -------------------------------------------------------------
    def build_observation(self, frame: np.ndarray) -> str:
        """Menyusun fakta pengamatan tanpa instruksi nilai atau urutan aksi."""
        height, width = frame.shape[:2]
        lines = [
            f"Tujuan aktif: {self.current_goal or 'tidak ada'}",
            "Kriteria selesai: gambar saat ini menunjukkan keadaan akhir yang diminta tujuan, bukan sekadar langkah yang sudah dijalankan.",
            f"Ukuran gambar: {width} x {height} piksel",
            f"Ruang koordinat: {self.coordinate_space}",
            f"Aksi terakhir: {self.last_action_desc}",
        ]
        if self._successful_actions:
            lines.append("Aksi berhasil terakhir: " + " | ".join(self._successful_actions))
        if self._goal_hints:
            lines.append("Pengalaman sebelumnya (saran, bukan instruksi; gambar saat ini lebih utama):")
            for hint in self._goal_hints:
                lines.append(
                    f"- {hint.get('rule', '')} (keyakinan {float(hint.get('confidence', 0.0)):.2f})"
                )
        if self.capture_rect:
            lines.append(f"Rect tangkapan: {json.dumps(self.capture_rect, ensure_ascii=False)}")
        if self._last_click:
            lines.append(f"Klik terakhir: {json.dumps(self._last_click, ensure_ascii=False)}")
        if self._identical_click_streak:
            lines.append(f"Klik identik berturut-turut: {self._identical_click_streak}")
        if self._tick_history:
            lines.append(
                "Riwayat tick (fakta, bukan instruksi; gambar saat ini lebih utama. "
                "Koordinat lama jangan dipakai ulang tanpa memeriksa gambar saat ini):"
            )
            lines.extend(self._format_tick(entry) for entry in self._tick_history)
        elif self._action_history:
            lines.append(
                "Riwayat aksi terakhir: "
                + json.dumps(self._action_history[-5:], ensure_ascii=False)
            )
        if self._last_action_failed:
            lines.append("Status aksi terakhir: gagal. Lakukan pengamatan atau aksi baru sebelum menyelesaikan tujuan.")
        if self._blocking_observation:
            lines.append("Status pengamatan: ada keadaan yang menghalangi penyelesaian tujuan.")
        if self.last_observation:
            lines.append("Hasil pengamatan terakhir:")
            lines.append(json.dumps(self.last_observation, ensure_ascii=False, indent=2))
        return "\n".join(lines)

    @staticmethod
    def _format_tick(entry: Dict[str, Any]) -> str:
        """Memformat satu riwayat tick menjadi satu baris fakta yang ringkas."""
        parts = [f"t{entry.get('tick', '?')} [{entry.get('status', '?')}]"]
        action_text = ", ".join(
            f"{item.get('name')}({json.dumps(item.get('args') or {}, ensure_ascii=False)})="
            f"{'ok' if item.get('ok') else 'gagal'}"
            for item in entry.get("actions") or []
        )
        if action_text:
            parts.append(action_text)
        observation_text = ", ".join(
            f"{item.get('tool')}={'ok' if item.get('ok') else 'gagal'}"
            + (f" ({item['detail']})" if item.get("detail") else "")
            for item in entry.get("observations") or []
        )
        if observation_text:
            parts.append(observation_text)
        if entry.get("goal_reached"):
            parts.append("goal_reached")
        if entry.get("note"):
            parts.append(f'catatan: "{entry["note"]}"')
        if entry.get("reason"):
            parts.append(f'alasan: "{entry["reason"]}"')
        if entry.get("evidence"):
            parts.append(f'bukti: "{entry["evidence"]}"')
        return " | ".join(parts)

    def _action_sequence_text(self, limit: int = 6) -> str:
        """Nama aksi sukses terakhir tanpa argumen, untuk disimpan sebagai pengalaman."""
        names = []
        for entry in self._successful_actions[-limit:]:
            names.append(entry.split("(", 1)[0])
        return " -> ".join(names)

    @staticmethod
    def build_instruction() -> str:
        """Instruksi tanpa angka, sudut, durasi, arah, ambang, atau urutan langkah baku."""
        return (
            "INSTRUKSI VLA\n"
            "Amati gambar layar yang dilampirkan. Tentukan sendiri aksi yang paling tepat untuk tujuan aktif.\n"
            "Balas dengan satu kalimat alasan singkat, lalu tag yang kamu pilih.\n\n"
            "CEK SELESAI DULU\n"
            "- Tujuan aktif adalah keadaan akhir, bukan urutan langkah. Sebelum memilih aksi, nilai apakah gambar saat ini sudah memenuhi tujuan.\n"
            "- Jika sudah, tulis [evidence: <bukti yang terlihat>] lalu [goal_reached: <alasan>] pada balasan yang sama, tanpa aksi atau pengamatan lain.\n"
            "- Jangan mengulang langkah yang sudah berhasil hanya untuk memverifikasi. Gunakan riwayat tick dan gambar saat ini sebagai bukti.\n"
            "- Jika aksi terakhir memicu transisi (mis. Teleport, dialog, cutscene, loading), layar hitam/loading adalah bagian dari transisi, bukan kegagalan. Tunggu sampai keadaan baru muncul, lalu nilai apakah tujuan sudah tercapai.\n"
            "- Setelah transisi selesai, jangan membuka ulang menu yang sama hanya untuk memverifikasi. Gunakan tampilan dunia, nama region pada layar loading, teks tips khas region, atau label pada peta sebagai bukti.\n"
            "- Jika peta sudah terbuka di region tujuan dan menunjukkan posisi pemain, itu bukti posisi; jangan memilih waypoint atau menekan Teleport lagi.\n"
            "- Jika tujuan menyebut arah, jarak, atau titik tertentu, bukti dapat berupa posisi karakter, objek, atau label arah yang terlihat pada gambar.\n"
            "- Koordinat di riwayat tick adalah koordinat frame lama. Jangan memakainya ulang tanpa memeriksa gambar saat ini.\n\n"
            "ATURAN\n"
            "- Tulis sendiri semua nilai parameter aksi berdasarkan gambar.\n"
            "- Jangan memakai nilai bawaan. Parameter yang tidak kamu tulis akan ditolak.\n"
            "- Tulis nilai teks dengan tanda kutip, misalnya button='left', atau satu kata tanpa spasi.\n"
            "- Tulis koordinat sebagai piksel absolut pada gambar yang dilampirkan. Nilai di luar gambar ditolak.\n"
            "- Untuk ikon kecil di peta, lakukan crop dengan scale lebih dulu, lalu click_xy memakai label koordinat yang tergambar pada hasil crop.\n"
            "- Kamu boleh menulis beberapa tag aksi berurutan dalam satu balasan.\n"
            "- Kamu boleh meminta pengamatan tambahan. Hasilnya dikirim pada denyut berikutnya.\n"
            "- Setelah mengklik target antarmuka, verifikasi dengan pengamatan baru sebelum menyimpulkan berhasil. Jika klik memicu transisi layar, transisi itu sendiri adalah pengamatan; tunggu hingga keadaan baru muncul. Jangan membuka ulang menu yang sama hanya untuk verifikasi.\n"
            "- Jangan mengulang klik dengan koordinat, tombol, dan durasi yang sama tanpa pengamatan atau aksi lain di antaranya.\n"
            "- Jangan mengulang aksi yang sudah berhasil hanya untuk memverifikasi; jika butuh verifikasi, gunakan pengamatan pada gambar saat ini.\n\n"
            "AKSI ATOMIK\n"
            "- walk(direction=<arah>, duration=<detik>)\n"
            "- rotate_camera(dx=<piksel>, dy=<piksel>)\n"
            "- press_key(key=<tombol>, duration=<detik>)\n"
            "- click_xy(x=<piksel>, y=<piksel>, button=<tombol>, duration=<detik>)\n"
            "- drag_screen(dx=<piksel>, dy=<piksel>)\n"
            "- drag_map(dx=<piksel>, dy=<piksel>, steps=<jumlah>)\n"
            "- zoom_map(direction=<in atau out>, steps=<jumlah>)\n"
            "- wait(duration=<detik>)\n"
            "- engage_combat(duration=<detik>)\n"
            "Tulis aksi dengan bentuk [action: nama_aksi(parameter=nilai)].\n\n"
            "PENGAMATAN OPSIONAL\n"
            "Tool persepsi yang tersedia: ocr, detect_objects, match_icon, color_palette, color_mask_stats, "
            "minimap_palette, minimap_hazards, minimap_corridor, minimap_road, minimap_odometry, frame_delta, "
            "grid, crop, anchor_point, point_offset, region_delta.\n"
            "Tulis parameter secara eksplisit. Contoh bentuk: [observe: ocr(region=[x_awal, y_awal, x_akhir, y_akhir])].\n"
            "crop(region=[x_awal, y_awal, x_akhir, y_akhir], scale=<angka>, grid_spacing=<angka>, mark_last_click=<true atau false>)\n"
            "grid(spacing=<angka>, label_every=<angka>, mark_last_click=<true atau false>)\n"
            "grid dan crop mengembalikan gambar untuk denyut berikutnya. crop menunggu paling banyak satu gambar.\n\n"
            "MEMORI\n"
            "- [tool: recall(query=<teks>)] untuk membaca catatan yang relevan.\n"
            "- [tool: remember(context=<teks>, rule=<teks>, confidence=<angka>)] untuk menyimpan pelajaran.\n"
            "- [tool: save_calibration(name=<teks>, ratios=[<rasio_x>, <rasio_y>], screen_width=<piksel>, "
            "screen_height=<piksel>, window_width=<piksel>, window_height=<piksel>, evidence=<teks>, "
            "confidence=<angka>)] hanya setelah kamu punya bukti bahwa nilai itu bekerja.\n"
            "- [tool: load_calibration(name=<teks>, screen_width=<piksel>, screen_height=<piksel>, "
            "window_width=<piksel>, window_height=<piksel>)] memuat kalibrasi beserta sidik jari kecocokan.\n"
            "- Kalibrasi tidak pernah dimuat otomatis. Panggil hanya bila kamu membutuhkannya.\n"
            "- Pakai kalibrasi hanya untuk antarmuka yang sama dan sidik jari yang cocok. Objek dunia selalu diamati ulang.\n"
            "- [tool: compose_party(team_name=<teks>, characters=<nama_dipisah_koma>, roles=<peran_dipisah_koma>)] "
            "untuk menyerahkan komposisi tim yang kamu tentukan sendiri.\n\n"
            "KOMBAT\n"
            "Untuk bertarung, tulis rencana mu dalam blok berikut, lalu panggil engage_combat:\n"
            "[combat_plan]\n"
            '{"steps": [{"action": <nama_aksi>, "args": {<parameter>: <nilai>}}]}\n'
            "[/combat_plan]\n"
            "Rencana diputar ulang apa adanya. Kamu menentukan setiap langkah dan nilainya.\n\n"
            "SELESAI\n"
            "Klaim selesai hanya jika gambar saat ini benar-benar menunjukkan keadaan akhir tujuan.\n"
            "Tulis [evidence: <bukti yang terlihat>] lalu [goal_reached: <alasan>] pada balasan yang sama, "
            "tanpa aksi atau pengamatan lain. Jangan menunda klaim jika bukti sudah cukup.\n"
        )

    # -------------------------------------------------------------
    # PARSER TAG
    # -------------------------------------------------------------
    @staticmethod
    def _parse_args(args_text: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        text = (args_text or "").strip()
        if not text:
            return {}, None
        try:
            tree = ast.parse(f"_call({text})", mode="eval")
        except SyntaxError as e:
            return None, f"Argumen tag tidak valid: {e.msg}."
        call = tree.body
        if not isinstance(call, ast.Call):
            return None, "Argumen tag harus berbentuk pemanggilan bernama."
        if call.args:
            return None, "Gunakan argumen bernama pada tag aksi."
        values: Dict[str, Any] = {}
        for keyword in call.keywords:
            if keyword.arg is None:
                return None, "Argumen tag tidak boleh memakai unpacking."
            try:
                values[keyword.arg] = ast.literal_eval(keyword.value)
            except (ValueError, SyntaxError):
                # Model sering menulis teks tanpa tanda kutip (button=left)
                # dan boolean gaya JSON (mark_last_click=true).
                if isinstance(keyword.value, ast.Name):
                    name = keyword.value.id
                    lowered = name.lower()
                    if lowered == "true":
                        values[keyword.arg] = True
                    elif lowered == "false":
                        values[keyword.arg] = False
                    elif lowered in {"none", "null"}:
                        values[keyword.arg] = None
                    else:
                        values[keyword.arg] = name
                    continue
                return None, (
                    f"Nilai '{keyword.arg}' harus berupa literal; "
                    "tulis teks dengan tanda kutip atau satu kata tanpa spasi."
                )
        return values, None

    @staticmethod
    def _find_tag_end(text: str, start: int) -> int:
        """Mencari penutup tag dengan menghormati kurung bersarang dan tanda kutip."""
        depth = 0
        quote = ""
        for index in range(start, len(text)):
            char = text[index]
            if quote:
                if char == quote:
                    quote = ""
                continue
            if char in {"'", '"'}:
                quote = char
            elif char == "[":
                depth += 1
            elif char == "]":
                depth -= 1
                if depth == 0:
                    return index
        return -1

    @classmethod
    def _parse_tags(cls, reply: str) -> Tuple[List[Dict[str, Any]], List[str]]:
        """Membaca tag dengan pemindai kurung sederhana dan parser literal ast."""
        cleaned = COMBAT_PLAN_PATTERN.sub("", reply or "")
        tags: List[Dict[str, Any]] = []
        errors: List[str] = []
        index = 0
        while index < len(cleaned):
            start = cleaned.find("[", index)
            if start < 0:
                break
            end = cls._find_tag_end(cleaned, start)
            if end < 0:
                break
            inner = cleaned[start + 1 : end].strip()
            kind, separator, rest = inner.partition(":")
            kind = kind.strip().lower()
            if separator and kind in TAG_KINDS:
                rest = rest.strip()
                name = ""
                args_text = ""
                if kind in {"action", "observe", "tool"}:
                    if "(" in rest:
                        name = rest[: rest.find("(")].strip()
                        close = rest.rfind(")")
                        if close < rest.find("("):
                            errors.append(f"Tag '{kind}' tidak memiliki penutup argumen.")
                            index = end + 1
                            continue
                        args_text = rest[rest.find("(") + 1 : close]
                    else:
                        name = rest
                    if not name:
                        errors.append(f"Tag '{kind}' tidak memiliki nama.")
                        index = end + 1
                        continue
                    args, error = cls._parse_args(args_text)
                    if error:
                        errors.append(error)
                        index = end + 1
                        continue
                    tags.append({"kind": kind, "name": name.lower(), "args": args, "raw": inner})
                else:
                    tags.append({"kind": kind, "name": "", "args": {}, "value": rest, "raw": inner})
            index = end + 1
        return tags, errors

    @staticmethod
    def _extract_combat_plan(reply: str) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
        match = COMBAT_PLAN_PATTERN.search(reply or "")
        if not match:
            return None, None
        raw = match.group(1).strip()
        try:
            data = json.loads(raw)
        except (TypeError, ValueError) as e:
            return None, f"JSON rencana combat tidak valid: {e}."
        steps = data.get("steps") if isinstance(data, dict) else data
        if not isinstance(steps, list):
            return None, "Rencana combat wajib berisi daftar langkah pada field 'steps'."
        return steps, None

    @staticmethod
    def _require_text(args: Dict[str, Any], name: str) -> Tuple[Optional[str], Optional[str]]:
        value = args.get(name)
        if not isinstance(value, str) or not value.strip():
            return None, f"Parameter '{name}' wajib berupa teks yang tidak kosong."
        return value.strip(), None

    @staticmethod
    def _require_number(args: Dict[str, Any], name: str) -> Tuple[Optional[float], Optional[str]]:
        value = args.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None, f"Parameter '{name}' wajib berupa angka."
        return float(value), None

    @staticmethod
    def _click_identity(args: Dict[str, Any]) -> Optional[Tuple[int, int, str, float]]:
        """Identitas klik untuk pengaman duplikat: koordinat, tombol, dan durasi."""
        try:
            return (
                int(args.get("x")),
                int(args.get("y")),
                str(args.get("button", "")).strip().lower(),
                round(float(args.get("duration")), 6),
            )
        except (TypeError, ValueError):
            return None

    @classmethod
    def _require_ratios(cls, args: Dict[str, Any]) -> Tuple[Optional[List[float]], Optional[str]]:
        ratios = args.get("ratios")
        if not isinstance(ratios, (list, tuple)) or len(ratios) != 2:
            return None, "Parameter 'ratios' wajib berisi dua angka rasio."
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in ratios):
            return None, "Parameter 'ratios' wajib berisi angka."
        values = [float(ratios[0]), float(ratios[1])]
        if not all(0.0 <= v < 1.0 for v in values):
            return None, "Nilai rasio wajib dari nol sampai kurang dari satu."
        return values, None

    def _calibration_tool(self, tool: str, args: Dict[str, Any]) -> Dict[str, Any]:
        name, error = self._require_text(args, "name")
        if error:
            return {"ok": False, "tool": tool, "error": error}

        sizes = {}
        for field in ("screen_width", "screen_height", "window_width", "window_height"):
            value, error = self._require_number(args, field)
            if error:
                return {"ok": False, "tool": tool, "error": error}
            if value <= 0:
                return {"ok": False, "tool": tool, "error": f"Parameter '{field}' harus lebih besar dari nol."}
            sizes[field] = int(round(value))

        current = {
            "screen": [sizes["screen_width"], sizes["screen_height"]],
            "window": [sizes["window_width"], sizes["window_height"]],
        }

        if tool == "save_calibration":
            ratios, error = self._require_ratios(args)
            if error:
                return {"ok": False, "tool": tool, "error": error}
            evidence, error = self._require_text(args, "evidence")
            if error:
                return {"ok": False, "tool": tool, "error": error}
            confidence, error = self._require_number(args, "confidence")
            if error:
                return {"ok": False, "tool": tool, "error": error}
            if not (0.0 <= confidence <= 1.0):
                return {"ok": False, "tool": tool, "error": "Parameter 'confidence' harus berada pada rentang nol sampai satu."}

            payload = {
                "name": name,
                "ratios": ratios,
                "screen": current["screen"],
                "window": current["window"],
                "confidence": confidence,
                "evidence": evidence,
                "saved_at": time.time(),
            }
            self.learning_store.save_knowledge(
                f"calibration:{name}", json.dumps(payload, ensure_ascii=False)
            )
            return {"ok": True, "tool": tool, "saved": True, "calibration": payload}

        stored_entry = self.learning_store.get_knowledge(f"calibration:{name}")
        if not stored_entry:
            return {"ok": True, "tool": tool, "found": False, "name": name}
        try:
            payload = json.loads(stored_entry["content"])
        except (TypeError, ValueError):
            return {"ok": False, "tool": tool, "error": "Isi kalibrasi tersimpan tidak dapat dibaca."}

        stored_screen = payload.get("screen") or [0, 0]
        stored_window = payload.get("window") or [0, 0]
        saved_at = float(payload.get("saved_at") or 0.0)
        return {
            "ok": True,
            "tool": tool,
            "found": True,
            "name": name,
            "ratios": payload.get("ratios"),
            "stored": {
                "screen": stored_screen,
                "window": stored_window,
                "confidence": payload.get("confidence"),
                "age_seconds": round(max(0.0, time.time() - saved_at), 1) if saved_at else None,
                "evidence": payload.get("evidence"),
            },
            "current": current,
            "screen_match": list(stored_screen) == current["screen"],
            "window_match": list(stored_window) == current["window"],
        }

    # -------------------------------------------------------------
    # TOOL / PENGAMATAN
    # -------------------------------------------------------------
    def _execute_tool(self, name: str, args: Dict[str, Any], frame: np.ndarray) -> Dict[str, Any]:
        tool = name.lower().strip()
        if tool == "recall":
            query, error = self._require_text(args, "query")
            if error:
                return {"ok": False, "tool": tool, "error": error}
            return {
                "ok": True,
                "tool": tool,
                "rules": self.learning_store.retrieve_rules(query, limit=3),
                "knowledge": self.learning_store.retrieve_knowledge(query, limit=3),
            }

        if tool == "remember":
            context, error = self._require_text(args, "context")
            if error:
                return {"ok": False, "tool": tool, "error": error}
            rule, error = self._require_text(args, "rule")
            if error:
                return {"ok": False, "tool": tool, "error": error}
            confidence = args.get("confidence")
            if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
                return {"ok": False, "tool": tool, "error": "Parameter 'confidence' wajib berupa angka."}
            if not (0.0 <= float(confidence) <= 1.0):
                return {"ok": False, "tool": tool, "error": "Parameter 'confidence' harus berada pada rentang nol sampai satu."}
            self.learning_store.save_learned_rule(context, rule, float(confidence))
            return {"ok": True, "tool": tool, "saved": True}

        if tool in {"save_calibration", "load_calibration"}:
            return self._calibration_tool(tool, args)

        if tool == "compose_party":
            team_name, error = self._require_text(args, "team_name")
            if error:
                return {"ok": False, "tool": tool, "error": error}
            characters_text, error = self._require_text(args, "characters")
            if error:
                return {"ok": False, "tool": tool, "error": error}
            roles_text, error = self._require_text(args, "roles")
            if error:
                return {"ok": False, "tool": tool, "error": error}
            payload = {
                "team_name": team_name,
                "characters": [part.strip() for part in characters_text.split(",") if part.strip()],
                "roles": [part.strip() for part in roles_text.split(",") if part.strip()],
            }
            team, error = CustomTeamBuilder.validate_llm_json(payload)
            if error:
                return {"ok": False, "tool": tool, "error": error}
            if hasattr(self.combat, "set_team"):
                self.combat.set_team(team)
            return {
                "ok": True,
                "tool": tool,
                "team": {
                    "team_name": team.team_name,
                    "characters": list(team.characters),
                    "roles": list(team.roles),
                },
            }

        return self.spatial_grounding.run_tool(
            tool,
            frame,
            args,
            previous_frame=self.last_frame,
            last_click=self._last_click,
        )

    def _queue_observation_image(self, result: Dict[str, Any]) -> None:
        """Menyimpan gambar pengamatan untuk dikirim pada denyut berikutnya."""
        image = result.pop("image", None)
        if image is None:
            return
        if result.get("image_role") == "frame":
            self._pending_frame = image
        else:
            # Hanya satu crop yang menunggu agar beban token tetap terkendali.
            self._pending_images = [image]
        result["image_pending"] = True

    def _record_observation(self, call: Dict[str, Any], frame: np.ndarray) -> Dict[str, Any]:
        result = self._execute_tool(call["name"], call.get("args", {}), frame)
        if isinstance(result, dict):
            self._queue_observation_image(result)
        entry = {"tool": call["name"], "args": call.get("args", {}), "result": result}
        self.last_observation.append(entry)
        # Pengamatan memutus rangkaian klik identik.
        self._last_atomic_action = None
        self._identical_click_streak = 0
        if isinstance(result, dict) and result.get("blocking") is True:
            self._blocking_observation = True
        elif isinstance(result, dict) and result.get("ok"):
            self._blocking_observation = False
            self._last_action_failed = False
        else:
            self._last_action_failed = True
        return entry

    # -------------------------------------------------------------
    # GATEKEEPER
    # -------------------------------------------------------------
    def _gatekeeper(
        self,
        reason: str,
        evidence: str,
        action_tags: List[Dict[str, Any]],
        tool_tags: List[Dict[str, Any]],
    ) -> Tuple[bool, str]:
        """Memvalidasi klaim selesai. Tidak pernah memilih atau menjalankan aksi."""
        if action_tags or tool_tags:
            return False, "Klaim selesai tidak boleh disertai aksi atau pengamatan lain."
        if not evidence.strip():
            return False, "Klaim selesai membutuhkan [evidence: ...] dari gambar saat ini."
        if self._blocking_observation:
            return False, "Pengamatan terakhir menunjukkan keadaan yang menghalangi penyelesaian."
        if self._last_action_failed:
            return False, "Aksi terakhir gagal; lakukan aksi atau pengamatan baru yang berhasil sebelum menyelesaikan tujuan."
        if not reason.strip():
            return False, "Alasan goal_reached wajib diisi."
        return True, ""

    # -------------------------------------------------------------
    # SIKLUS OTONOM
    # -------------------------------------------------------------
    def _reset_goal_state(self):
        self.last_frame = None
        self.last_action_desc = "Belum ada aksi."
        self.last_action_raw = ""
        self.last_observation = []
        self.last_actions = []
        self._last_action_failed = False
        self._blocking_observation = False
        self.last_evidence = ""
        self._last_click = None
        self._action_history = []
        self._successful_actions = []
        self._last_atomic_action = None
        self._identical_click_streak = 0
        self.capture_rect = None
        self.coordinate_space = "belum diketahui"
        self._pending_frame = None
        self._pending_images = []
        self._goal_hints = []

    def set_goal(self, goal_text: str):
        with self._session_lock:
            self._session_id += 1
            my_session = self._session_id
            self._stop_event.set()
            self.controller.emergency_release_all()

            self._stop_event = threading.Event()
            my_stop_event = self._stop_event
            self.current_goal = goal_text.strip()
            self.is_autonomous_active = True
            self._reset_goal_state()
            self._tick_index = 0
            self._tick_history = []
            self._hint_penalized_for_goal = False
            try:
                if hasattr(self.learning_store, "apply_confidence_decay"):
                    self.learning_store.apply_confidence_decay()
            except Exception:
                pass
            try:
                self._goal_hints = self.learning_store.retrieve_rules(
                    self.current_goal or "", limit=2
                )
            except Exception:
                self._goal_hints = []

        self.debug_viewer.start()
        logger.info("[CognitiveAgent] Tujuan baru (Session #%d): '%s'", my_session, self.current_goal)
        self.emit_thought(
            f"[motion: confident] [excited] Siap! Tujuanku sekarang: '{self.current_goal}'.",
            "confident",
        )

        self._worker_thread = threading.Thread(
            target=self._autonomous_worker,
            args=(my_session, my_stop_event),
            daemon=True,
        )
        self._worker_thread.start()

    def cancel_goal(self, silent: bool = False):
        with self._session_lock:
            old_goal = self.current_goal
            self._session_id += 1
            self.current_goal = None
            self.is_autonomous_active = False
            self._stop_event.set()
            self._reset_goal_state()
            self._tick_index = 0
            self._tick_history = []

        self.controller.emergency_release_all()
        self.debug_viewer.stop()

        if old_goal:
            logger.info("[CognitiveAgent] Tujuan dibatalkan (sebelumnya: '%s').", old_goal)
            if not silent:
                self.emit_thought(
                    "[motion: relieved] [soft tone] Tujuan mandiri sudah dibatalkan.",
                    "relieved",
                )

    def _feedback_goal_hints(self, success: bool, reward: float = 0.04, penalty: float = 0.15):
        """Memberikan umpan balik positif/negatif ke aturan hint yang aktif di LearningStore."""
        hints = getattr(self, "_goal_hints", None) or []
        if not hints or not hasattr(self.learning_store, "record_rule_outcome"):
            return
        for hint in hints:
            if not isinstance(hint, dict):
                continue
            try:
                self.learning_store.record_rule_outcome(
                    rule_id=hint.get("id"),
                    ui_or_world_context=str(hint.get("context") or ""),
                    causal_rule=str(hint.get("rule") or ""),
                    success=success,
                    reward=reward,
                    penalty=penalty,
                )
            except Exception as e:
                logger.debug("[CognitiveAgent] Feedback hint dilewati: %s", e)

    def _autonomous_worker(self, my_session: int, my_stop_event: threading.Event):
        logger.info("[CognitiveAgent] Worker otonom aktif (Session #%d).", my_session)
        last_unfocused_log_time = 0.0
        try:
            while (
                self.is_autonomous_active
                and self.current_goal
                and self._session_id == my_session
                and not self.safety.is_stopped
                and not my_stop_event.is_set()
            ):
                if hasattr(self.screen_cap, "focus_game_window"):
                    self.screen_cap.focus_game_window()

                if not self.safety.is_safe_to_act(strict_window_check=True):
                    now = time.time()
                    if now - last_unfocused_log_time >= 3.0:
                        last_unfocused_log_time = now
                        logger.warning("[CognitiveAgent] Menunggu jendela game aktif.")
                    time.sleep(0.5)
                    continue

                try:
                    result = self.step_tick(session_id=my_session, stop_event=my_stop_event)
                    if (
                        result.get("goal_reached", False)
                        or result.get("status") == "cancelled"
                        or not self.current_goal
                        or self._session_id != my_session
                        or my_stop_event.is_set()
                    ):
                        break
                    if result.get("status") == "failed":
                        logger.warning("[CognitiveAgent] Tick gagal: %s", result.get("reason", "Tidak diketahui"))
                except Exception as e:
                    logger.error("[CognitiveAgent] Error pada tick: %s", e)

                time.sleep(0.75)
        finally:
            with self._session_lock:
                if self._session_id == my_session:
                    self.is_autonomous_active = False
                    self.debug_viewer.stop()
                    logger.info("[CognitiveAgent] Worker selesai (Session #%d).", my_session)

    def step_tick(
        self,
        manual_frame: Optional[np.ndarray] = None,
        session_id: Optional[int] = None,
        stop_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        """Satu denyut VLM dengan riwayat tick untuk dibaca pada denyut berikutnya."""
        result = self._step_tick_impl(
            manual_frame=manual_frame,
            session_id=session_id,
            stop_event=stop_event,
        )
        if result.get("status") not in {"idle", "cancelled"}:
            if session_id is not None and session_id != self._session_id:
                return result
            self._tick_index += 1
            self._record_tick(self._tick_index, result)
        return result

    def _record_tick(self, tick: int, result: Dict[str, Any]) -> None:
        """Mencatat satu denyut sebagai fakta ringkas, bukan sebagai instruksi."""
        reply = str(result.get("reply") or "").strip()
        note = reply.split("[", 1)[0].strip()
        if len(note) > TICK_NOTE_LIMIT:
            note = note[: TICK_NOTE_LIMIT - 3].rstrip() + "..."

        actions = []
        for item in result.get("actions") or []:
            if not isinstance(item, dict):
                continue
            actions.append(
                {
                    "name": item.get("action") or "?",
                    "args": item.get("args") or {},
                    "ok": bool(item.get("success")),
                }
            )

        observations = []
        for item in result.get("observations") or []:
            if not isinstance(item, dict):
                continue
            detail = item.get("result") if isinstance(item.get("result"), dict) else {}
            detail_text = ""
            if isinstance(detail, dict):
                for key in ("text", "error", "reason"):
                    if detail.get(key):
                        detail_text = str(detail[key])
                        break
            if len(detail_text) > 80:
                detail_text = detail_text[:77].rstrip() + "..."
            observations.append(
                {
                    "tool": item.get("tool") or "?",
                    "ok": bool(detail.get("ok")) if isinstance(detail, dict) else False,
                    "detail": detail_text,
                }
            )

        reason = str(result.get("reason") or "").strip()
        if len(reason) > TICK_NOTE_LIMIT:
            reason = reason[: TICK_NOTE_LIMIT - 3].rstrip() + "..."
        evidence = str(result.get("evidence") or "").strip()
        if len(evidence) > TICK_NOTE_LIMIT:
            evidence = evidence[: TICK_NOTE_LIMIT - 3].rstrip() + "..."

        self._tick_history.append(
            {
                "tick": tick,
                "status": result.get("status") or "?",
                "note": note,
                "reason": reason,
                "evidence": evidence,
                "actions": actions,
                "observations": observations,
                "goal_reached": bool(result.get("goal_reached")),
            }
        )
        if len(self._tick_history) > TICK_HISTORY_LIMIT:
            self._tick_history = self._tick_history[-TICK_HISTORY_LIMIT:]

    def _step_tick_impl(
        self,
        manual_frame: Optional[np.ndarray] = None,
        session_id: Optional[int] = None,
        stop_event: Optional[threading.Event] = None,
    ) -> Dict[str, Any]:
        """Satu denyut VLM: kirim gambar, baca keputusan LLM, eksekusi apa adanya."""
        if not self.current_goal:
            return {"status": "idle", "reason": "Tidak ada tujuan aktif."}
        if (session_id is not None and session_id != self._session_id) or (
            stop_event is not None and stop_event.is_set()
        ):
            return {"status": "cancelled", "reason": "Sesi telah digantikan atau dihentikan."}

        if manual_frame is not None:
            frame = manual_frame
        else:
            frame = self.screen_cap.capture_full_game()
        if frame is None or frame.size == 0:
            return {"status": "failed", "reason": "Frame layar tidak dapat ditangkap."}

        # Offset klik harus memakai rect tangkapan yang sama dengan gambar ini.
        capture_rect = getattr(self.screen_cap, "last_capture_rect", None)
        if manual_frame is None and isinstance(capture_rect, dict):
            self.capture_rect = capture_rect
            self.coordinate_space = getattr(self.screen_cap, "last_capture_space", "tidak diketahui")
        elif hasattr(self.screen_cap, "find_game_window"):
            window_rect = self.screen_cap.find_game_window()
            if isinstance(window_rect, dict):
                self.capture_rect = window_rect
                self.coordinate_space = "jendela game"
        if self.capture_rect and hasattr(self.controller, "set_window_offset"):
            self.controller.set_window_offset(
                self.capture_rect["left"],
                self.capture_rect["top"],
                self.capture_rect.get("width", 0),
                self.capture_rect.get("height", 0),
            )

        # Gambar pengamatan menunggu hanya berlaku untuk satu denyut.
        pending_frame = self._pending_frame
        pending_images = self._pending_images
        self._pending_frame = None
        self._pending_images = []
        base_image = frame
        if pending_frame is not None and pending_frame.shape == frame.shape:
            base_image = pending_frame

        prompt = f"{self.build_observation(frame)}\n\n{self.build_instruction()}"
        reply = self.query_vlm_vision(prompt, base_image, extra_images=pending_images)
        if not reply:
            self._last_action_failed = True
            self.last_action_desc = "LLM tidak memberikan balasan."
            return {"status": "failed", "reason": "LLM tidak memberikan balasan."}

        if (session_id is not None and session_id != self._session_id) or (
            stop_event is not None and stop_event.is_set()
        ):
            return {"status": "cancelled", "reason": "Sesi dibatalkan saat menunggu LLM."}

        logger.info("[CognitiveAgent] Balasan VLA: %s", reply)

        plan, plan_error = self._extract_combat_plan(reply)
        if plan_error:
            self._last_action_failed = True
            self.last_action_desc = plan_error
            return {"status": "invalid_plan", "goal_reached": False, "reason": plan_error, "reply": reply}

        plan_message = ""
        if plan is not None:
            ok, message = self.combat.set_plan(plan)
            if not ok:
                self._last_action_failed = True
                self.last_action_desc = message
                return {"status": "invalid_plan", "goal_reached": False, "reason": message, "reply": reply}
            plan_message = message

        tags, parse_errors = self._parse_tags(reply)
        if parse_errors:
            for error in parse_errors:
                logger.warning("[CognitiveAgent] Tag diabaikan: %s", error)
                print(f"[CognitiveAgent] Tag diabaikan: {error}")
        if parse_errors and not tags:
            self._last_action_failed = True
            self.last_action_desc = " ".join(parse_errors)
            return {
                "status": "invalid_tag",
                "goal_reached": False,
                "reason": " ".join(parse_errors),
                "reply": reply,
            }

        action_tags = [tag for tag in tags if tag["kind"] == "action"]
        observation_tags = [tag for tag in tags if tag["kind"] in {"observe", "tool"}]
        goal_tags = [tag for tag in tags if tag["kind"] == "goal_reached"]
        evidence_tags = [tag for tag in tags if tag["kind"] == "evidence"]

        if goal_tags:
            reason = str(goal_tags[0].get("value", "")).strip()
            evidence = str(evidence_tags[0].get("value", "")).strip() if evidence_tags else ""
            accepted, rejection = self._gatekeeper(reason, evidence, action_tags, observation_tags)
            if not accepted:
                self.last_action_desc = f"goal_rejected: {rejection}"
                self.last_action_raw = goal_tags[0].get("raw", "")
                self._feedback_goal_hints(success=False, penalty=0.15)
                self.debug_viewer.update(
                    frame,
                    [],
                    "VLM",
                    self.last_action_desc,
                    self.spatial_grounding.compute_visual_delta(self.last_frame, frame),
                )
                logger.warning("[CognitiveAgent] Gatekeeper menolak goal_reached: %s", rejection)
                return {
                    "status": "goal_rejected",
                    "goal_reached": False,
                    "reason": rejection,
                    "reply": reply,
                }

            self.last_evidence = evidence
            self.emit_thought(
                f"[motion: excited] [happy] Tujuanku selesai: {reason}",
                "excited",
            )
            self._feedback_goal_hints(success=True, reward=0.04)
            self.learning_store.save_learned_rule(
                ui_or_world_context=self.current_goal or "umum",
                causal_rule=(
                    f"Urutan aksi sukses: {self._action_sequence_text()}. Bukti: {evidence}"
                    if self._action_sequence_text()
                    else f"Tujuan selesai dengan bukti: {evidence}"
                ),
                confidence_score=0.9,
            )
            self.debug_viewer.update(
                frame,
                [],
                "VLM",
                f"GOAL REACHED: {reason}",
                self.spatial_grounding.compute_visual_delta(self.last_frame, frame),
            )
            with self._session_lock:
                if session_id is None or session_id == self._session_id:
                    self.current_goal = None
                    self.is_autonomous_active = False
                    self._reset_goal_state()
            return {
                "status": "success",
                "goal_reached": True,
                "reason": reason,
                "evidence": evidence,
                "reply": reply,
            }

        if observation_tags:
            self.last_observation = []
            results = []
            for call in observation_tags:
                results.append(self._record_observation(call, frame))
            self.last_frame = frame
            self.last_action_desc = "Pengamatan: " + ", ".join(
                entry["tool"] for entry in results
            )
            self.last_action_raw = "; ".join(entry["tool"] for entry in results)
            self.debug_viewer.update(
                frame,
                [],
                "VLM",
                self.last_action_desc,
                self.spatial_grounding.compute_visual_delta(self.last_frame, frame),
            )
            return {
                "status": "observed",
                "goal_reached": False,
                "observations": results,
                "reply": reply,
            }

        if not action_tags:
            if plan_message:
                self.last_action_desc = plan_message
                return {
                    "status": "plan_stored",
                    "goal_reached": False,
                    "reason": plan_message,
                    "reply": reply,
                }
            return {"status": "no_action", "goal_reached": False, "reply": reply}

        executed: List[Dict[str, Any]] = []
        action_descriptions: List[str] = []
        for call in action_tags:
            action_name = call["name"]
            args = call.get("args", {})
            identity = self._click_identity(args) if action_name == "click_xy" else None

            # Pengaman sempit: hanya menolak klik identik yang berurutan tanpa jeda observasi.
            if (
                identity is not None
                and self._last_atomic_action is not None
                and self._last_atomic_action.get("action") == "click_xy"
                and self._last_atomic_action.get("identity") == identity
            ):
                ok, message = False, (
                    "Klik identik diulang tanpa pengamatan atau aksi lain. "
                    "Lakukan pengamatan baru atau ubah koordinat."
                )
            else:
                ok, message = execute_atomic_action(
                    action_name,
                    args,
                    self.controller,
                    combat_engine=self.combat,
                    frame=frame,
                )
            executed.append(
                {
                    "action": action_name,
                    "args": args,
                    "desc": message,
                    "success": ok,
                }
            )
            self._action_history.append(
                {"action": action_name, "args": args, "success": ok}
            )
            self._action_history = self._action_history[-10:]
            action_descriptions.append(message)

            if action_name == "click_xy" and identity is not None:
                previous = self._last_atomic_action
                if (
                    previous is not None
                    and previous.get("action") == "click_xy"
                    and previous.get("identity") == identity
                ):
                    self._identical_click_streak += 1
                else:
                    self._identical_click_streak = 1
                if ok:
                    self._last_click = {
                        "x": args.get("x"),
                        "y": args.get("y"),
                        "button": args.get("button"),
                        "success": True,
                    }
            else:
                self._identical_click_streak = 0
            self._last_atomic_action = {"action": action_name, "identity": identity}

            if ok:
                self._last_action_failed = False
                self._successful_actions.append(
                    f"{action_name}({json.dumps(args, ensure_ascii=False)})"
                )
                self._successful_actions = self._successful_actions[-SUCCESSFUL_ACTION_LIMIT:]
            else:
                self._last_action_failed = True
                if self._identical_click_streak >= 2 and not getattr(self, "_hint_penalized_for_goal", False):
                    self._hint_penalized_for_goal = True
                    self._feedback_goal_hints(success=False, penalty=0.10)
                logger.warning("[CognitiveAgent] Aksi '%s' gagal: %s", action_name, message)
                break

        combined_desc = " -> ".join(action_descriptions)
        raw_repr = "; ".join(f"{item['action']}({item['args']})" for item in executed)
        self.last_frame = frame
        self.last_action_desc = combined_desc
        self.last_action_raw = raw_repr
        self.last_actions = executed
        self.debug_viewer.update(
            frame,
            [],
            "VLM",
            combined_desc,
            self.spatial_grounding.compute_visual_delta(self.last_frame, frame),
        )

        return {
            "status": "stepped",
            "goal_reached": False,
            "action": executed[0]["action"],
            "args": executed[0]["args"],
            "actions": executed,
            "desc": combined_desc,
            "parse_errors": parse_errors,
            "reply": reply,
        }

    # -------------------------------------------------------------
    # TOOL TIM
    # -------------------------------------------------------------
    def compose_party(self, payload: Any) -> Optional[Any]:
        """Memvalidasi komposisi tim dari LLM tanpa menekan tombol apa pun."""
        team, error = CustomTeamBuilder.validate_llm_json(payload)
        if error:
            logger.warning("[CognitiveAgent] Komposisi tim ditolak: %s", error)
            return None
        if hasattr(self.combat, "set_team"):
            self.combat.set_team(team)
        return team
