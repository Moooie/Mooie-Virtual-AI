"""Interaction Action Primitives (Event-Driven Object Handling).
Mengelola pembukaan peti, pengambilan oculus/item drop, dan penggunaan gadget.
"""

import time
from typing import Any, Dict
from ..base import BaseAction, ActionPriority, ActionStatus


class Interact(BaseAction):
    """Aksi menekan tombol F untuk berinteraksi dengan objek terdekat."""

    def __init__(self, check_prompt: bool = True):
        super().__init__(name="Interact", priority=ActionPriority.P3_NAVIGATION, timeout=0.8)
        self.check_prompt = check_prompt
        self.executed = False

    def validate_precondition(self, state: Dict[str, Any]) -> bool:
        if not super().validate_precondition(state):
            return False
        if self.check_prompt:
            return state.get("interaction", {}).get("prompt_visible", False)
        return True

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if not self.executed and self.context:
            self.context.input_backend.press_key("f", duration=0.05)
            self.executed = True
            return ActionStatus.SUCCESS
        return ActionStatus.SUCCESS if self.executed else ActionStatus.FAILED


class LootArea(BaseAction):
    """Aksi memutar kamera sambil menekan F berulang kali untuk memungut seluruh item drop."""

    def __init__(self, sweeps: int = 4, interval: float = 0.15):
        super().__init__(name="LootArea", priority=ActionPriority.P3_NAVIGATION, timeout=sweeps * interval * 2 + 1.0)
        self.sweeps = sweeps
        self.interval = interval
        self.current_sweep = 0
        self.phase = 0  # 0: press f, 1: rotate
        self.last_action_time = 0.0

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if self.is_timed_out():
            return ActionStatus.FAILED

        now = time.time()
        if (now - self.last_action_time) >= self.interval:
            if self.context:
                if self.phase == 0:
                    self.context.input_backend.press_key("f", duration=0.04)
                    self.phase = 1
                else:
                    self.context.input_backend.move_camera(dx=160, dy=0)
                    self.phase = 0
                    self.current_sweep += 1

            self.last_action_time = now

            if self.current_sweep >= self.sweeps:
                return ActionStatus.SUCCESS

        return ActionStatus.RUNNING


class UseGadget(BaseAction):
    """Aksi mengaktifkan Gadget praktis (Treasure Compass, Resonance Stone, dll) via tombol Z."""

    def __init__(self):
        super().__init__(name="UseGadget", priority=ActionPriority.P3_NAVIGATION, timeout=0.8)
        self.executed = False

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if not self.executed and self.context:
            self.context.input_backend.press_key("z", duration=0.06)
            self.executed = True
            return ActionStatus.SUCCESS
        return ActionStatus.SUCCESS if self.executed else ActionStatus.FAILED
