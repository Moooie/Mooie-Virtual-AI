"""Navigation Action Primitives (Non-Blocking Closed-Loop).
Mengatur pergerakan fisik karakter berbasis koordinat tujuan real-time.
"""

import math
import time
from typing import Any, Dict, List, Optional
from ..base import BaseAction, ActionPriority, ActionStatus


class MoveTo(BaseAction):
    """Aksi non-blocking melangkah menuju koordinat target [x, y]."""

    def __init__(
        self,
        target_x: float,
        target_y: float,
        tolerance: float = 2.0,
        kp_yaw: float = 2.5,
        timeout: float = 15.0,
    ):
        super().__init__(name="MoveTo", priority=ActionPriority.P3_NAVIGATION, timeout=timeout)
        self.target_x = target_x
        self.target_y = target_y
        self.tolerance = tolerance
        self.kp_yaw = kp_yaw
        self.w_held: bool = False
        self.last_pos: Optional[List[float]] = None
        self.stuck_time: Optional[float] = None

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if self.is_timed_out():
            self._release_walk()
            return ActionStatus.FAILED

        if state.get("ui", {}).get("is_loading", False):
            self._release_walk()
            return ActionStatus.RUNNING

        curr_pos = state.get("navigation", {}).get("world_pos", [0.0, 0.0])
        curr_heading = state.get("navigation", {}).get("heading_deg", 0.0)

        dx = self.target_x - curr_pos[0]
        dy = self.target_y - curr_pos[1]
        dist = math.hypot(dx, dy)

        # 1. Cek apakah sudah tiba
        if dist <= self.tolerance:
            self._release_walk()
            return ActionStatus.SUCCESS

        # 2. Kemudi Yaw
        target_bearing = math.degrees(math.atan2(dx, -dy))
        delta_yaw = target_bearing - curr_heading
        while delta_yaw > 180.0:
            delta_yaw -= 360.0
        while delta_yaw < -180.0:
            delta_yaw += 360.0

        if abs(delta_yaw) > 4.0 and self.context:
            mouse_dx = int(max(-100, min(100, self.kp_yaw * delta_yaw)))
            self.context.input_backend.move_camera(dx=mouse_dx, dy=0)

        # 3. Kontrol Tombol W
        if abs(delta_yaw) < 35.0:
            if not self.w_held and self.context:
                self.context.input_backend.key_down("w")
                self.w_held = True
        else:
            self._release_walk()

        # 4. Deteksi Stagnasi (Unstuck Trigger)
        now = time.time()
        if self.last_pos is not None and self.w_held:
            moved = math.hypot(curr_pos[0] - self.last_pos[0], curr_pos[1] - self.last_pos[1])
            if moved < 0.2:
                if self.stuck_time is None:
                    self.stuck_time = now
                elif (now - self.stuck_time) > 0.8 and self.context:
                    # Lompat koreksi
                    self.context.input_backend.press_key("space", duration=0.08)
                    self.stuck_time = now
            else:
                self.stuck_time = None

        self.last_pos = [curr_pos[0], curr_pos[1]]
        return ActionStatus.RUNNING

    def cancel(self):
        self._release_walk()
        super().cancel()

    def _release_walk(self):
        if self.w_held and self.context:
            self.context.input_backend.key_up("w")
            self.w_held = False


class Jump(BaseAction):
    """Aksi melompati undakan/rintangan."""

    def __init__(self):
        super().__init__(name="Jump", priority=ActionPriority.P3_NAVIGATION, timeout=1.0)
        self.executed = False

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if not self.executed and self.context:
            self.context.input_backend.press_key("space", duration=0.08)
            self.executed = True
            return ActionStatus.SUCCESS
        return ActionStatus.SUCCESS if self.executed else ActionStatus.FAILED


class Stop(BaseAction):
    """Aksi menghentikan seluruh pergerakan motorik seketika."""

    def __init__(self):
        super().__init__(name="Stop", priority=ActionPriority.P3_NAVIGATION, timeout=0.5)

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if self.context:
            self.context.input_backend.release_all()
        return ActionStatus.SUCCESS


class Sprint(BaseAction):
    """Aksi lari cepat (Sprint) dengan konsumsi stamina."""

    def __init__(self, duration: float = 0.5):
        super().__init__(name="Sprint", priority=ActionPriority.P3_NAVIGATION, timeout=duration + 0.5)
        self.duration = duration
        self.step_phase = 0

    def validate_precondition(self, state: Dict[str, Any]) -> bool:
        if not super().validate_precondition(state):
            return False
        # Batalkan jika stamina kritis (< 20%)
        return state.get("player", {}).get("stamina_ratio", 1.0) >= 0.20

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if self.context and self.step_phase == 0:
            self.context.input_backend.key_down("w")
            self.context.input_backend.click_mouse("right", duration=0.06)
            self.step_phase = 1
            return ActionStatus.RUNNING
        elif self.step_phase == 1:
            if (time.time() - self.start_time) >= self.duration:
                if self.context:
                    self.context.input_backend.key_up("w")
                return ActionStatus.SUCCESS
            return ActionStatus.RUNNING
        return ActionStatus.FAILED
