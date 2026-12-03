"""Virtual Controller Layer untuk Game Automation.
Mendukung dua mode pengontrol:
1. Mode Keyboard & Mouse (pydirectinput scan-codes) - Standar bawaan Genshin Impact PC (sub-millisecond).
2. Mode Gamepad (vgamepad / ViGEmBus Xbox 360) - Emulasi controller stik jika driver terpasang.
"""

import ctypes
from ctypes import wintypes
import time
import logging
from typing import Optional, Set, Any

try:
    import pydirectinput
    pydirectinput.PAUSE = 0.01
except ImportError:
    pydirectinput = None

try:
    import vgamepad as vg
except Exception:
    vg = None

logger = logging.getLogger("VirtualController")

# Normalisasi alias nama tombol agar tidak ditolak oleh pydirectinput
KEY_ALIAS_MAP = {
    "esc": "escape",
    "return": "enter",
    " space ": "space",
    "lshift": "shiftleft",
    "rshift": "shiftright",
    "lalt": "altleft",
    "lctrl": "ctrlleft",
}


class VirtualController:
    """Pengontrol perangkat keras virtual untuk automasi game berlatensi rendah (< 1 ms)."""

    def __init__(self, mode: str = "keyboard", dry_run: bool = False):
        self.mode = mode.lower()
        self.dry_run = dry_run
        self.active_keys: Set[str] = set()
        self.active_mouse_buttons: Set[str] = set()
        self.gamepad: Optional[Any] = None
        self.window_offset_x: int = 0
        self.window_offset_y: int = 0
        self.window_width: int = 1920
        self.window_height: int = 1080

        if self.mode == "gamepad":
            if vg is not None:
                try:
                    self.gamepad = vg.VX360Gamepad()
                    logger.info("[VirtualController] Inisialisasi Virtual Xbox 360 Controller berhasil.")
                except Exception as e:
                    logger.warning(
                        "[VirtualController] ViGEmBus tidak ditemukan (%s). Otomatis beralih ke mode Keyboard.",
                        e,
                    )
                    self.mode = "keyboard"
            else:
                logger.warning("[VirtualController] Library vgamepad belum terpasang. Beralih ke Keyboard.")
                self.mode = "keyboard"

        if self.mode == "keyboard" and pydirectinput is None:
            raise RuntimeError("Pustaka pydirectinput wajib terpasang untuk mode keyboard.")

    @staticmethod
    def _normalize_key(key: str) -> str:
        k = key.lower().strip()
        return KEY_ALIAS_MAP.get(k, k)

    def key_down(self, key: str):
        """Menekan tombol keyboard tanpa melepasnya."""
        k = self._normalize_key(key)
        self.active_keys.add(k)
        if self.dry_run:
            return

        if self.mode == "keyboard":
            pydirectinput.keyDown(k)
        elif self.gamepad:
            self._gamepad_press_mapped(k, down=True)

    def key_up(self, key: str):
        """Melepas tombol keyboard."""
        k = self._normalize_key(key)
        self.active_keys.discard(k)
        if self.dry_run:
            return

        if self.mode == "keyboard":
            pydirectinput.keyUp(k)
        elif self.gamepad:
            self._gamepad_press_mapped(k, down=False)

    def press_key(self, key: str, duration: float):
        """Menekan dan melepas tombol dengan durasi dari pemanggil."""
        self.key_down(key)
        time.sleep(duration)
        self.key_up(key)

    def mouse_down(self, button: str):
        """Menekan tombol mouse tanpa melepas."""
        b = button.lower()
        self.active_mouse_buttons.add(b)
        if self.dry_run:
            return

        if b == "left":
            pydirectinput.mouseDown(button=pydirectinput.LEFT)
        elif b == "right":
            pydirectinput.mouseDown(button=pydirectinput.RIGHT)
        elif b == "middle":
            pydirectinput.mouseDown(button=pydirectinput.MIDDLE)

    def mouse_up(self, button: str):
        """Melepas tombol mouse."""
        b = button.lower()
        self.active_mouse_buttons.discard(b)
        if self.dry_run:
            return

        if b == "left":
            pydirectinput.mouseUp(button=pydirectinput.LEFT)
        elif b == "right":
            pydirectinput.mouseUp(button=pydirectinput.RIGHT)
        elif b == "middle":
            pydirectinput.mouseUp(button=pydirectinput.MIDDLE)

    def set_window_offset(self, offset_x: int, offset_y: int, width: int = 0, height: int = 0):
        """Menyetel offset koordinat render game relatif terhadap desktop virtual multi-monitor."""
        self.window_offset_x = int(offset_x)
        self.window_offset_y = int(offset_y)
        if width > 100:
            self.window_width = int(width)
        if height > 100:
            self.window_height = int(height)

    def ensure_focus(self):
        """Memastikan jendela game Genshin Impact aktif di depan sebelum eksekusi aksi."""
        if self.dry_run:
            return
        try:
            user32 = ctypes.windll.user32
            found_hwnd = None
            for title in ["Genshin Impact", "原神", "YuanShen"]:
                hwnd = user32.FindWindowW(None, title)
                if hwnd:
                    found_hwnd = hwnd
                    break
            if found_hwnd and user32.GetForegroundWindow() != found_hwnd:
                user32.ShowWindow(found_hwnd, 9)
                user32.SetForegroundWindow(found_hwnd)
                time.sleep(0.04)
        except Exception:
            pass

    def click_mouse(self, button: str, duration: float):
        """Klik mouse sederhana."""
        if self.dry_run:
            return
        self.ensure_focus()
        self.mouse_down(button)
        time.sleep(duration)
        self.mouse_up(button)

    def click_at(self, x: int, y: int, button: str, duration: float):
        """Memindahkan kursor ke koordinat global multi-monitor dan mengklik tombol mouse."""
        if self.dry_run:
            return
        self.ensure_focus()
        global_x = int(x + self.window_offset_x)
        global_y = int(y + self.window_offset_y)
        try:
            ctypes.windll.user32.SetCursorPos(global_x, global_y)
        except Exception:
            if pydirectinput:
                pydirectinput.moveTo(global_x, global_y)
        self.click_mouse(button=button, duration=duration)

    def drag_map_canvas(self, dx: int, dy: int, steps: int):
        """Menyeret kanvas peta 2D secara halus (interpolated steps + anti-inertia hold)."""
        if self.dry_run or (dx == 0 and dy == 0):
            return
        self.ensure_focus()
        center_x = self.window_offset_x + (self.window_width // 2)
        center_y = self.window_offset_y + (self.window_height // 2)

        try:
            ctypes.windll.user32.SetCursorPos(int(center_x), int(center_y))
            time.sleep(0.05)
            self.mouse_down("left")
            time.sleep(0.03)

            step_x = float(dx) / steps
            step_y = float(dy) / steps
            cur_x, cur_y = float(center_x), float(center_y)
            for _ in range(steps):
                cur_x += step_x
                cur_y += step_y
                ctypes.windll.user32.SetCursorPos(int(round(cur_x)), int(round(cur_y)))
                time.sleep(0.012)

            # Tahan diam sejenak sebelum melepas klik kiri agar peta tidak terlempar (anti-inertia fling)
            time.sleep(0.08)
            self.mouse_up("left")
            time.sleep(0.04)
        except Exception as e:
            logger.debug("[VirtualController] drag_map_canvas error: %s", e)
            self.mouse_up("left")

    def scroll_wheel(self, direction: str, steps: int):
        """Memutar scroll wheel mouse di tengah jendela peta untuk Zoom In / Zoom Out."""
        if self.dry_run:
            return
        self.ensure_focus()
        center_x = self.window_offset_x + (self.window_width // 2)
        center_y = self.window_offset_y + (self.window_height // 2)
        ctypes.windll.user32.SetCursorPos(int(center_x), int(center_y))
        time.sleep(0.04)

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [
                ("dx", wintypes.LONG),
                ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
            ]

        class _INPUT_UNION(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]

        wheel_delta = 120 if direction.lower() == "in" else -120
        extra = wintypes.ULONG(0)
        for _ in range(int(steps)):
            inp = INPUT(
                type=0,
                u=_INPUT_UNION(
                    mi=MOUSEINPUT(
                        dx=0,
                        dy=0,
                        mouseData=wheel_delta,
                        dwFlags=0x0800,  # MOUSEEVENTF_WHEEL
                        time=0,
                        dwExtraInfo=ctypes.pointer(extra),
                    )
                ),
            )
            ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))
            time.sleep(0.05)

    def _send_mouse_move_relative(self, dx: int, dy: int = 0):
        """Mengirim pergeseran kursor mouse relatif murni via Windows SendInput MOUSEEVENTF_MOVE."""
        if self.dry_run or (dx == 0 and dy == 0):
            return
        try:
            class MOUSEINPUT(ctypes.Structure):
                _fields_ = [
                    ("dx", wintypes.LONG),
                    ("dy", wintypes.LONG),
                    ("mouseData", wintypes.DWORD),
                    ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
                ]

            class _INPUT_UNION(ctypes.Union):
                _fields_ = [("mi", MOUSEINPUT)]

            class INPUT(ctypes.Structure):
                _fields_ = [
                    ("type", wintypes.DWORD),
                    ("u", _INPUT_UNION),
                ]

            extra = wintypes.ULONG(0)
            inp = INPUT(
                type=0,
                u=_INPUT_UNION(
                    mi=MOUSEINPUT(
                        dx=int(dx),
                        dy=int(dy),
                        mouseData=0,
                        dwFlags=0x0001,  # MOUSEEVENTF_MOVE
                        time=0,
                        dwExtraInfo=ctypes.pointer(extra),
                    )
                ),
            )
            ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))
        except Exception:
            if pydirectinput:
                pydirectinput.moveRel(dx, dy, relative=True)

    def move_camera(self, dx: int, dy: int):
        """Menggerakkan kamera 3D secara relatif."""
        if self.dry_run:
            return
        self._send_mouse_move_relative(dx, dy)

    def emergency_release_all(self):
        """Failsafe Darurat: Melepaskan SEMUA tombol keyboard dan mouse yang tertahan."""
        if self.mode == "keyboard":
            for k in list(self.active_keys):
                try:
                    pydirectinput.keyUp(k)
                except Exception:
                    pass
            self.active_keys.clear()

            for b in list(self.active_mouse_buttons):
                try:
                    self.mouse_up(b)
                except Exception:
                    pass
            self.active_mouse_buttons.clear()

            for k in ["w", "a", "s", "d", "e", "q", "shift", "altleft", "space"]:
                try:
                    pydirectinput.keyUp(k)
                except Exception:
                    pass
        elif self.gamepad:
            try:
                self.gamepad.reset()
                self.gamepad.update()
            except Exception:
                pass
        logger.info("[VirtualController] Emergency release executed. Semua tombol aman dilepas.")

    def _gamepad_press_mapped(self, key: str, down: bool):
        """Pemetaan tombol keyboard ke Xbox 360 Gamepad (jika aktif)."""
        if not self.gamepad or vg is None:
            return
        mapping = {
            "e": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
            "q": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
            "space": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
            "1": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
            "2": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
            "3": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
            "4": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
        }
        btn = mapping.get(key.lower())
        if btn:
            if down:
                self.gamepad.press_button(button=btn)
            else:
                self.gamepad.release_button(button=btn)
            self.gamepad.update()