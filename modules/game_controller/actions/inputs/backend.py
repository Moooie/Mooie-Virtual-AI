"""Abstraksi Input Backend untuk eksekusi tombol fisik/virtual."""

from abc import ABC, abstractmethod


class InputBackend(ABC):
    """Antarmuka dasar untuk injeksi input keyboard, mouse, atau gamepad."""

    @abstractmethod
    def press_key(self, key: str, duration: float = 0.05):
        pass

    @abstractmethod
    def key_down(self, key: str):
        pass

    @abstractmethod
    def key_up(self, key: str):
        pass

    @abstractmethod
    def click_mouse(self, button: str = "left", duration: float = 0.05):
        pass

    def click_at(self, x: int, y: int, button: str = "left", duration: float = 0.05):
        pass

    @abstractmethod
    def move_camera(self, dx: int, dy: int):
        pass

    @abstractmethod
    def release_all(self):
        pass
