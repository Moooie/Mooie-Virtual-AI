"""Safety Guard & Emergency Killswitch untuk Automasi Game.
Mencegah AI mengklik sembarangan di luar jendela game dan menyediakan
Emergency Killswitch global (Ctrl+Alt+Escape / Ctrl+Alt+K) yang bebas blocking.
"""

import threading
import logging
from typing import Callable, List, Optional
import keyboard

from .virtual_controller import VirtualController
from .screen_capture import ScreenCapture

logger = logging.getLogger("SafetyGuard")


class SafetyGuard:
    """Pengawal keselamatan dan tombol darurat pemutus automasi."""

    def __init__(
        self,
        controller: VirtualController,
        screen_cap: ScreenCapture,
        killswitch_hotkey: str = "ctrl+alt+k",
        on_emergency_stop: Optional[Callable[[], None]] = None,
    ):
        self.controller = controller
        self.screen_cap = screen_cap
        self.killswitch_hotkey = killswitch_hotkey
        self.on_emergency_stop = on_emergency_stop

        self._is_emergency_stopped = threading.Event()
        self._is_paused = threading.Event()
        self._registered_hotkeys: List[any] = []
        self._lock = threading.Lock()

        self.setup_killswitch()

    def setup_killswitch(self):
        """Mendaftarkan hotkey darurat di tingkat OS tanpa duplikasi hook."""
        with self._lock:
            self._remove_existing_hotkeys()
            try:
                h1 = keyboard.add_hotkey(self.killswitch_hotkey, self.trigger_emergency_stop)
                h2 = keyboard.add_hotkey("ctrl+alt+esc", self.trigger_emergency_stop)
                self._registered_hotkeys.extend([h1, h2])
                logger.info(
                    "[SafetyGuard] Emergency Killswitch aktif di hotkey [%s] dan [Ctrl+Alt+Esc].",
                    self.killswitch_hotkey,
                )
            except Exception as e:
                logger.warning("[SafetyGuard] Gagal mendaftarkan hotkey keyboard hook: %s", e)

    def _remove_existing_hotkeys(self):
        """Membersihkan hook hotkey lama jika ada."""
        for h in self._registered_hotkeys:
            try:
                keyboard.remove_hotkey(h)
            except Exception:
                pass
        self._registered_hotkeys.clear()

    def trigger_emergency_stop(self):
        """Mematikan seluruh automasi seketika (< 1 ms) dan melepas semua tombol."""
        # Jika sudah dalam kondisi emergency stop, abaikan pencetan beruntun
        if self._is_emergency_stopped.is_set():
            return

        self._is_emergency_stopped.set()
        logger.warning("[SafetyGuard] !!! EMERGENCY KILLSWITCH TERCETUS !!! Menghentikan semua kontrol.")

        # 1. Lepas semua tombol keyboard/mouse seketika di thread ini
        try:
            self.controller.emergency_release_all()
        except Exception as e:
            logger.error("[SafetyGuard] Gagal melepas tombol darurat: %s", e)

        # 2. Jalankan penutupan GUI dan callback TTS di thread terpisah agar tidak memblokir OS Keyboard Hook
        threading.Thread(target=self._async_emergency_cleanup, daemon=True).start()

    def _async_emergency_cleanup(self):
        """Pembersihan non-blocking untuk debug viewer dan callback aplikasi."""
        try:
            from .debug_viewer import get_debug_viewer
            get_debug_viewer().stop()
        except Exception:
            pass

        if self.on_emergency_stop:
            try:
                self.on_emergency_stop()
            except Exception as e:
                logger.error("[SafetyGuard] Error dalam callback emergency stop: %s", e)

    def reset(self):
        """Mereset status darurat dan pause kembali ke normal agar siap menerima perintah baru."""
        was_blocked = self._is_emergency_stopped.is_set() or self._is_paused.is_set()
        self._is_emergency_stopped.clear()
        self._is_paused.clear()
        self.controller.emergency_release_all()
        if was_blocked:
            logger.info("[SafetyGuard] Status pengawal di-reset (Unpaused & Clear). Siap beroperasi kembali.")

    def is_safe_to_act(self, strict_window_check: bool = True) -> bool:
        """Memeriksa apakah aman untuk mengirim aksi controller saat ini."""
        if self._is_emergency_stopped.is_set():
            return False

        if self._is_paused.is_set():
            return False

        if strict_window_check:
            return self.screen_cap.is_game_active_window()

        return True

    def get_block_reason(self, strict_window_check: bool = True) -> str:
        """Mengembalikan alasan spesifik mengapa aksi diblokir (untuk diagnostik log yang akurat)."""
        if self._is_emergency_stopped.is_set():
            return "EMERGENCY_STOPPED"
        if self._is_paused.is_set():
            return "PAUSED"
        if strict_window_check and not self.screen_cap.is_game_active_window():
            return "WINDOW_NOT_FOCUSED"
        return "OK"

    @property
    def is_stopped(self) -> bool:
        return self._is_emergency_stopped.is_set()

    @property
    def is_paused(self) -> bool:
        return self._is_paused.is_set()

    def pause(self):
        self._is_paused.set()
        self.controller.emergency_release_all()

    def resume(self):
        self._is_paused.clear()