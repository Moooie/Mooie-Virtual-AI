"""Camera Action Primitives (Non-Blocking Yaw/Pitch Steering).
Mengatur arah hadap pandangan karakter dan sapuan visual kamera.
"""

import math
import time
from typing import Any, Dict
from ..base import BaseAction, ActionPriority, ActionStatus


class LookAt(BaseAction):
    """Aksi memutar sudut hadap karakter ke derajat bearing tertentu."""

    def __init__(self, target_bearing_deg: float, tolerance: float = 4.0, kp_yaw: float = 2.5):
        super().__init__(name="LookAt", priority=ActionPriority.P3_NAVIGATION, timeout=3.0)
        self.target_bearing = target_bearing_deg
        self.tolerance = tolerance
        self.kp_yaw = kp_yaw

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if self.is_timed_out():
            return ActionStatus.FAILED

        curr_heading = state.get("navigation", {}).get("heading_deg", 0.0)
        delta_yaw = self.target_bearing - curr_heading
        while delta_yaw > 180.0:
            delta_yaw -= 360.0
        while delta_yaw < -180.0:
            delta_yaw += 360.0

        if abs(delta_yaw) <= self.tolerance:
            return ActionStatus.SUCCESS

        if self.context:
            mouse_dx = int(max(-100, min(100, self.kp_yaw * delta_yaw)))
            self.context.input_backend.move_camera(dx=mouse_dx, dy=0)

        return ActionStatus.RUNNING


class RotateCamera(BaseAction):
    """Aksi memutar kamera sebesar pergeseran delta piksel mentah (dx, dy)."""

    def __init__(self, dx: int, dy: int = 0):
        super().__init__(name="RotateCamera", priority=ActionPriority.P3_NAVIGATION, timeout=1.0)
        self.dx = dx
        self.dy = dy
        self.executed = False

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if not self.executed and self.context:
            self.context.input_backend.move_camera(dx=self.dx, dy=self.dy)
            self.executed = True
            return ActionStatus.SUCCESS
        return ActionStatus.SUCCESS if self.executed else ActionStatus.FAILED


class SweepSearch(BaseAction):
    """Aksi memutar kamera melingkar 360 derajat untuk memindai prompt interaksi lokal."""

    def __init__(self, sweep_steps: int = 6, step_delay: float = 0.2):
        super().__init__(name="SweepSearch", priority=ActionPriority.P3_NAVIGATION, timeout=3.5)
        self.sweep_steps = sweep_steps
        self.step_delay = step_delay
        self.current_step = 0
        self.last_step_time = 0.0

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if self.is_timed_out():
            return ActionStatus.FAILED

        # Jika prompt interaksi F sudah tampak, hentikan pencarian seketika
        if state.get("interaction", {}).get("prompt_visible", False):
            return ActionStatus.SUCCESS

        now = time.time()
        if (now - self.last_step_time) >= self.step_delay:
            if self.context:
                # Putar kamera sekitar 60 derajat per langkah
                self.context.input_backend.move_camera(dx=120, dy=0)
            self.current_step += 1
            self.last_step_time = now

            if self.current_step >= self.sweep_steps:
                return ActionStatus.SUCCESS

        return ActionStatus.RUNNING
