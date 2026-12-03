"""Killswitch Darurat Otomasi Browser (Fitur No. 5).
Menyediakan pemutusan instan via hotkey OS Ctrl+Alt+X dan event callback.
"""
import logging
import threading
from typing import Callable, List, Optional
import keyboard

logger = logging.getLogger("BrowserKillSwitch")


class BrowserKillSwitch:
    """Manajer penghenti darurat instan untuk automasi browser."""

    def __init__(self, hotkey: str = "ctrl+alt+x"):
        self.hotkey = hotkey.lower()
        self._is_aborted = threading.Event()
        self._callbacks: List[Callable[[], None]] = []
        self._listener_active = False
        self._lock = threading.Lock()
        self._setup_hotkey()

    def _setup_hotkey(self):
        try:
            keyboard.add_hotkey(self.hotkey, self.trigger_abort, suppress=False)
            self._listener_active = True
            logger.info("[BrowserKillSwitch] Hotkey darurat aktif di [%s].", self.hotkey)
        except Exception as e:
            logger.warning("[BrowserKillSwitch] Gagal mendaftarkan keyboard hook: %s", e)

    def register_callback(self, cb: Callable[[], None]):
        with self._lock:
            if cb not in self._callbacks:
                self._callbacks.append(cb)

    def unregister_callback(self, cb: Callable[[], None]):
        with self._lock:
            if cb in self._callbacks:
                self._callbacks.remove(cb)

    def trigger_abort(self):
        """Memutus seluruh aktivitas browser seketika."""
        self._is_aborted.set()
        logger.warning("[BrowserKillSwitch] !!! BROWSER EMERGENCY ABORT TERCETUS !!!")
        with self._lock:
            cbs = list(self._callbacks)
        for cb in cbs:
            try:
                cb()
            except Exception as e:
                logger.error("[BrowserKillSwitch] Error dalam callback abort: %s", e)

    def reset(self):
        """Mereset status abort kembali normal."""
        self._is_aborted.clear()

    @property
    def is_aborted(self) -> bool:
        return self._is_aborted.is_set()


# Singleton instance global
_global_killswitch: Optional[BrowserKillSwitch] = None
_ks_lock = threading.Lock()


def get_browser_killswitch(hotkey: str = "ctrl+alt+x") -> BrowserKillSwitch:
    global _global_killswitch
    if _global_killswitch is None:
        with _ks_lock:
            if _global_killswitch is None:
                _global_killswitch = BrowserKillSwitch(hotkey=hotkey)
    return _global_killswitch
