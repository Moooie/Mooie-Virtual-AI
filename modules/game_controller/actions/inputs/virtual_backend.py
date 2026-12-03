"""Virtual Controller Input Backend.
Membungkus modul VirtualController (Keyboard SendInput / ViGEmBus vgamepad) ke antarmuka InputBackend.
"""

from typing import Any
from .backend import InputBackend


class VirtualControllerBackend(InputBackend):
    """Implementasi InputBackend menggunakan VirtualController Mooie."""

    def __init__(self, virtual_controller: Any):
        self.vc = virtual_controller

    def press_key(self, key: str, duration: float = 0.05):
        if self.vc:
            self.vc.press_key(key, duration=duration)

    def key_down(self, key: str):
        if self.vc:
            self.vc.key_down(key)

    def key_up(self, key: str):
        if self.vc:
            self.vc.key_up(key)

    def click_mouse(self, button: str = "left", duration: float = 0.05):
        if self.vc:
            self.vc.click_mouse(button=button, duration=duration)

    def click_at(self, x: int, y: int, button: str = "left", duration: float = 0.05):
        if self.vc:
            self.vc.click_at(x=x, y=y, button=button, duration=duration)

    def move_camera(self, dx: int, dy: int):
        if self.vc:
            self.vc.move_camera(dx=dx, dy=dy)

    def release_all(self):
        if self.vc:
            self.vc.emergency_release_all()
