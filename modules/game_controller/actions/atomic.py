"""Atomic Action Primitives (Pure Input Wrappers).

Setiap fungsi hanya meneruskan parameter yang ditulis LLM ke controller.
Tidak ada nilai bawaan, tidak ada perubahan nilai, dan tidak ada loop
pengambilan keputusan di lapisan ini.
"""

import logging
import time
from typing import Any, Dict, Optional, Tuple

from ..virtual_controller import VirtualController

logger = logging.getLogger("AtomicActions")


# Batas keselamatan input. Nilai di luar batas ditolak, bukan diubah.
SAFETY_LIMITS = {
    "duration": (0.001, 60.0),
    "dx": (-10000, 10000),
    "dy": (-10000, 10000),
    "x": (0, 100000),
    "y": (0, 100000),
    "steps": (1, 100),
}

DIRECTION_KEYS = {
    "forward": ["w"],
    "backward": ["s"],
    "left": ["a"],
    "right": ["d"],
    "forward_left": ["w", "a"],
    "forward_right": ["w", "d"],
    "backward_left": ["s", "a"],
    "backward_right": ["s", "d"],
}

ALLOWED_KEYS = {
    "w", "a", "s", "d", "f", "space", "m", "x", "e", "q", "z", "l",
    "escape", "esc", "shift", "1", "2", "3", "4", "enter", "tab",
    "c", "v", "b", "r", "t", "y", "u", "i", "o", "p", "g", "h", "j", "k",
}

ALLOWED_BUTTONS = {"left", "right", "middle"}


def _missing(name: str) -> Tuple[None, str]:
    return None, f"Parameter '{name}' wajib diisi."


def _number(args: Dict[str, Any], name: str) -> Tuple[Optional[float], Optional[str]]:
    if name not in args or args[name] is None or args[name] == "":
        return None, f"Parameter '{name}' wajib diisi."
    try:
        value = float(args[name])
    except (TypeError, ValueError):
        return None, f"Parameter '{name}' harus berupa angka."
    if not (SAFETY_LIMITS[name][0] <= value <= SAFETY_LIMITS[name][1]):
        return None, (
            f"Nilai '{name}'={args[name]} di luar batas keselamatan "
            f"({SAFETY_LIMITS[name][0]}..{SAFETY_LIMITS[name][1]})."
        )
    return value, None


def _integer(args: Dict[str, Any], name: str) -> Tuple[Optional[int], Optional[str]]:
    if name not in args or args[name] is None or args[name] == "":
        return None, f"Parameter '{name}' wajib diisi."
    try:
        value = int(args[name])
    except (TypeError, ValueError):
        return None, f"Parameter '{name}' harus berupa bilangan bulat."
    low, high = SAFETY_LIMITS[name]
    if not (low <= value <= high):
        return None, (
            f"Nilai '{name}'={args[name]} di luar batas keselamatan ({low}..{high})."
        )
    return value, None


def _text(args: Dict[str, Any], name: str) -> Tuple[Optional[str], Optional[str]]:
    if name not in args or args[name] is None or str(args[name]).strip() == "":
        return None, f"Parameter '{name}' wajib diisi."
    return str(args[name]).strip(), None


def execute_atomic_action(
    action_name: str,
    args: Dict[str, Any],
    controller: VirtualController,
    combat_engine: Any = None,
    frame: Any = None,
) -> Tuple[bool, str]:
    """Mengeksekusi persis satu aksi atomik yang ditulis LLM."""
    act = str(action_name or "").lower().strip()
    if not isinstance(args, dict):
        return False, "Argumen aksi harus berupa objek parameter."

    if hasattr(controller, "ensure_focus") and act in {
        "walk", "press_key", "click_xy", "drag_screen", "drag_map",
        "rotate_camera", "zoom_map", "engage_combat",
    }:
        controller.ensure_focus()

    if act == "walk":
        direction, err = _text(args, "direction")
        if err:
            return False, err
        duration, err = _number(args, "duration")
        if err:
            return False, err
        direction = direction.lower()
        if direction not in DIRECTION_KEYS:
            return False, (
                f"Arah '{direction}' tidak dikenal. Gunakan salah satu: "
                f"{', '.join(sorted(DIRECTION_KEYS))}."
            )

        keys = DIRECTION_KEYS[direction]
        try:
            for key in keys:
                controller.key_down(key)
            time.sleep(duration)
        finally:
            for key in keys:
                controller.key_up(key)
        logger.info("[AtomicAction] walk(direction='%s', duration=%.3f)", direction, duration)
        return True, f"Berjalan arah '{direction}' selama {duration:.3f} detik"

    if act == "rotate_camera":
        dx, err = _integer(args, "dx")
        if err:
            return False, err
        dy, err = _integer(args, "dy")
        if err:
            return False, err
        controller.move_camera(dx=dx, dy=dy)
        logger.info("[AtomicAction] rotate_camera(dx=%d, dy=%d)", dx, dy)
        return True, f"Memutar kamera dengan dx={dx}, dy={dy}"

    if act == "press_key":
        key, err = _text(args, "key")
        if err:
            return False, err
        duration, err = _number(args, "duration")
        if err:
            return False, err
        key = key.lower()
        if key not in ALLOWED_KEYS:
            return False, f"Tombol '{key}' tidak diizinkan atau tidak dikenal."
        controller.press_key(key, duration=duration)
        logger.info("[AtomicAction] press_key('%s', duration=%.3f)", key, duration)
        return True, f"Menekan tombol '{key}' selama {duration:.3f} detik"

    if act == "click_xy":
        x, err = _integer(args, "x")
        if err:
            return False, err
        y, err = _integer(args, "y")
        if err:
            return False, err
        button, err = _text(args, "button")
        if err:
            return False, err
        duration, err = _number(args, "duration")
        if err:
            return False, err
        button = button.lower()
        if button not in ALLOWED_BUTTONS:
            return False, f"Tombol mouse '{button}' tidak dikenal."
        if frame is None or getattr(frame, "size", 0) == 0:
            return False, "Frame layar tidak tersedia untuk memvalidasi koordinat klik."
        frame_height, frame_width = frame.shape[:2]
        if not (0 <= x < frame_width and 0 <= y < frame_height):
            return False, (
                f"Koordinat ({x}, {y}) berada di luar frame {frame_width}x{frame_height}. "
                "Gunakan piksel absolut pada gambar yang dilampirkan."
            )
        controller.click_at(x=x, y=y, button=button, duration=duration)
        logger.info("[AtomicAction] click_xy(x=%d, y=%d, button='%s', duration=%.3f)", x, y, button, duration)
        return True, f"Mengklik koordinat ({x}, {y}) dengan tombol '{button}'"

    if act == "drag_screen":
        dx, err = _integer(args, "dx")
        if err:
            return False, err
        dy, err = _integer(args, "dy")
        if err:
            return False, err
        controller.move_camera(dx=dx, dy=dy)
        logger.info("[AtomicAction] drag_screen(dx=%d, dy=%d)", dx, dy)
        return True, f"Menggeser layar dengan dx={dx}, dy={dy}"

    if act == "drag_map":
        dx, err = _integer(args, "dx")
        if err:
            return False, err
        dy, err = _integer(args, "dy")
        if err:
            return False, err
        steps, err = _integer(args, "steps")
        if err:
            return False, err
        if not hasattr(controller, "drag_map_canvas"):
            return False, "Controller tidak memiliki drag_map_canvas."
        controller.drag_map_canvas(dx=dx, dy=dy, steps=steps)
        logger.info("[AtomicAction] drag_map(dx=%d, dy=%d, steps=%d)", dx, dy, steps)
        return True, f"Menyeret peta dengan dx={dx}, dy={dy}, steps={steps}"

    if act == "zoom_map":
        direction, err = _text(args, "direction")
        if err:
            return False, err
        steps, err = _integer(args, "steps")
        if err:
            return False, err
        direction = direction.lower()
        if direction not in {"in", "out"}:
            return False, "Arah zoom harus 'in' atau 'out'."
        if not hasattr(controller, "scroll_wheel"):
            return False, "Controller tidak memiliki scroll_wheel."
        controller.scroll_wheel(direction=direction, steps=steps)
        logger.info("[AtomicAction] zoom_map(direction='%s', steps=%d)", direction, steps)
        return True, f"Melakukan zoom '{direction}' sebanyak {steps} step"

    if act == "wait":
        duration, err = _number(args, "duration")
        if err:
            return False, err
        time.sleep(duration)
        logger.info("[AtomicAction] wait(duration=%.3f)", duration)
        return True, f"Menunggu selama {duration:.3f} detik"

    if act == "engage_combat":
        duration, err = _number(args, "duration")
        if err:
            return False, err
        if combat_engine is None or not hasattr(combat_engine, "execute_plan"):
            return False, "Rencana combat dari LLM belum tersedia."
        ok, message = combat_engine.execute_plan(duration=duration, frame=frame)
        logger.info("[AtomicAction] engage_combat(duration=%.3f) -> %s", duration, message)
        return ok, message

    logger.warning("[AtomicAction] Aksi tidak dikenali: %s", act)
    return False, f"Aksi tidak dikenali: {act}"
