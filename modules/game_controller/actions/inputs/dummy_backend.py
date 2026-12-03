"""Dummy Mock Input Backend untuk Pengujian Mandiri Unit Test."""

from typing import List, Tuple
from .backend import InputBackend


class DummyInputBackend(InputBackend):
    """Backend tiruan yang mencatat riwayat pemanggilan tombol tanpa menyentuh hardware fisik."""

    def __init__(self):
        self.call_history: List[Tuple[str, tuple]] = []
        self.held_keys: set = set()

    def press_key(self, key: str, duration: float = 0.05):
        self.call_history.append(("press_key", (key, duration)))

    def key_down(self, key: str):
        self.held_keys.add(key)
        self.call_history.append(("key_down", (key,)))

    def key_up(self, key: str):
        self.held_keys.discard(key)
        self.call_history.append(("key_up", (key,)))

    def click_mouse(self, button: str = "left", duration: float = 0.05):
        self.call_history.append(("click_mouse", (button, duration)))

    def click_at(self, x: int, y: int, button: str = "left", duration: float = 0.05):
        self.call_history.append(("click_at", (x, y, button, duration)))

    def move_camera(self, dx: int, dy: int):
        self.call_history.append(("move_camera", (dx, dy)))

    def release_all(self):
        self.held_keys.clear()
        self.call_history.append(("release_all", ()))

    def clear(self):
        self.call_history.clear()
        self.held_keys.clear()
