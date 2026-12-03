"""Combat Plan Executor untuk Genshin Impact.

Tidak ada preset rotasi, daftar kombo, atau keputusan HUD bawaan di modul ini.
LLM menyusun rencana combat sebagai rangkaian aksi atomik, lalu memanggil
``engage_combat`` untuk memutar ulang rencana tersebut apa adanya.
"""

import logging
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from .actions.atomic import execute_atomic_action

logger = logging.getLogger("GenshinCombat")

# Aksi atomik yang boleh muncul di dalam rencana combat.
# ``engage_combat`` dilarang agar rencana tidak memanggil dirinya sendiri.
COMBAT_STEP_ACTIONS = {
    "walk",
    "rotate_camera",
    "press_key",
    "click_xy",
    "drag_screen",
    "drag_map",
    "zoom_map",
    "wait",
}


class GenshinCombatEngine:
    """Pemutar rencana combat yang ditulis oleh LLM."""

    def __init__(
        self,
        controller: Any,
        vision_detector: Any = None,
        on_combat_event: Optional[Callable[[str, str], None]] = None,
    ):
        self.controller = controller
        self.vision = vision_detector
        self.on_combat_event = on_combat_event

        self.plan: List[Dict[str, Any]] = []
        self.team: Optional[Any] = None
        self.is_in_combat = False
        self.execution_count = 0

    def emit_event(self, event_name: str, message: str):
        """Memancarkan event pertarungan untuk respon vokal/animasi Mooie."""
        if self.on_combat_event:
            try:
                self.on_combat_event(event_name, message)
            except Exception as e:
                logger.error("[GenshinCombat] Error pada combat event listener: %s", e)

    def set_team(self, team: Any):
        """Menyimpan komposisi tim yang divalidasi dari LLM (tanpa inferensi peran)."""
        self.team = team

    def set_plan(self, plan: Any) -> Tuple[bool, str]:
        """Menerima rencana combat LLM dan memvalidasi strukturnya.

        Setiap langkah wajib berupa objek dengan ``action`` dan ``args``.
        Tidak ada langkah yang ditambahkan, diubah, atau diurutkan ulang.
        """
        if not isinstance(plan, list) or not plan:
            return False, "Rencana combat harus berupa daftar langkah yang tidak kosong."

        validated: List[Dict[str, Any]] = []
        for index, step in enumerate(plan):
            if not isinstance(step, dict):
                return False, f"Langkah combat ke-{index + 1} harus berupa objek."
            action_name = str(step.get("action", "")).lower().strip()
            if action_name not in COMBAT_STEP_ACTIONS:
                return False, f"Aksi '{action_name}' tidak diizinkan di dalam rencana combat."
            args = step.get("args")
            if not isinstance(args, dict):
                return False, f"Langkah combat ke-{index + 1} wajib memiliki objek 'args'."
            validated.append({"action": action_name, "args": dict(args)})

        self.plan = validated
        logger.info("[GenshinCombat] Rencana combat LLM diterima (%d langkah).", len(validated))
        return True, f"Rencana combat berisi {len(validated)} langkah diterima."

    def clear_plan(self):
        """Menghapus rencana combat yang tersimpan."""
        self.plan = []

    def execute_plan(self, duration: float, frame: Any = None) -> Tuple[bool, str]:
        """Memutar rencana combat LLM secara berurutan dalam batas waktu ``duration``."""
        if not self.plan:
            return False, "Rencana combat dari LLM belum tersedia."
        if duration is None or float(duration) <= 0:
            return False, "Durasi combat wajib berupa angka positif."

        self.is_in_combat = True
        started = time.monotonic()
        executed = 0
        skipped = 0

        for step in self.plan:
            if time.monotonic() - started >= float(duration):
                skipped = len(self.plan) - executed
                break

            action_name = step["action"]
            args = step["args"]
            ok, message = execute_atomic_action(
                action_name,
                args,
                self.controller,
                combat_engine=None,
                frame=frame,
            )
            if not ok:
                logger.warning("[GenshinCombat] Langkah '%s' gagal: %s", action_name, message)
                return False, f"Rencana combat gagal pada langkah '{action_name}': {message}"

            executed += 1
            if action_name == "press_key" and str(args.get("key", "")) == "q":
                self.emit_event("burst", "Mooie melepaskan Elemental Burst sesuai rencana LLM.")

        self.execution_count += 1
        self.emit_event(
            "rotation_complete",
            f"Rencana combat LLM selesai ({executed} langkah dieksekusi).",
        )
        if skipped:
            return True, (
                f"Rencana combat dieksekusi sebagian: {executed} langkah selesai, "
                f"{skipped} langkah tidak dijalankan karena batas durasi tercapai."
            )
        return True, f"Rencana combat selesai: {executed} langkah dieksekusi."
