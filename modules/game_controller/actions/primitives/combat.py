"""Combat Action Primitives (Tactical & Reflex Motorics).
Mengelola eksekusi serangan, skill elemental, burst, hindaran iframes, dan pertukaran slot karakter.
"""

import time
from typing import Any, Dict
from ..base import BaseAction, ActionPriority, ActionStatus


class CastSkill(BaseAction):
    """Aksi melepaskan Elemental Skill (E)."""

    def __init__(self, hold: bool = False, hold_duration: float = 0.5):
        super().__init__(name="CastSkill", priority=ActionPriority.P2_TACTICAL, timeout=hold_duration + 0.8)
        self.hold = hold
        self.hold_duration = hold_duration
        self.phase = 0

    def validate_precondition(self, state: Dict[str, Any]) -> bool:
        if not super().validate_precondition(state):
            return False
        # Validasi kesiapan skill
        return state.get("player", {}).get("skill_ready", True)

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if self.is_timed_out():
            return ActionStatus.FAILED

        if not self.hold:
            if self.context and self.phase == 0:
                self.context.input_backend.press_key("e", duration=0.08)
                self.phase = 1
                return ActionStatus.SUCCESS
        else:
            if self.context and self.phase == 0:
                self.context.input_backend.key_down("e")
                self.phase = 1
                return ActionStatus.RUNNING
            elif self.phase == 1:
                if (time.time() - self.start_time) >= self.hold_duration:
                    if self.context:
                        self.context.input_backend.key_up("e")
                    return ActionStatus.SUCCESS
                return ActionStatus.RUNNING

        return ActionStatus.SUCCESS if self.phase > 0 else ActionStatus.FAILED

    def cancel(self):
        if self.hold and self.context:
            self.context.input_backend.key_up("e")
        super().cancel()


class CastBurst(BaseAction):
    """Aksi melepaskan Elemental Burst (Q)."""

    def __init__(self):
        super().__init__(name="CastBurst", priority=ActionPriority.P2_TACTICAL, timeout=1.0)
        self.executed = False

    def validate_precondition(self, state: Dict[str, Any]) -> bool:
        if not super().validate_precondition(state):
            return False
        # Validasi kesiapan burst
        return state.get("player", {}).get("burst_ready", False)

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if not self.executed and self.context:
            self.context.input_backend.press_key("q", duration=0.08)
            self.executed = True
            return ActionStatus.SUCCESS
        return ActionStatus.SUCCESS if self.executed else ActionStatus.FAILED


class AttackCombo(BaseAction):
    """Aksi kombinasi Normal Attack (Klik Kiri N-kali)."""

    def __init__(self, hits: int = 3, interval: float = 0.22):
        super().__init__(name="AttackCombo", priority=ActionPriority.P2_TACTICAL, timeout=hits * interval + 1.0)
        self.hits = hits
        self.interval = interval
        self.current_hit = 0
        self.last_hit_time = 0.0

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if self.is_timed_out():
            return ActionStatus.FAILED

        now = time.time()
        if (now - self.last_hit_time) >= self.interval:
            if self.context:
                self.context.input_backend.click_mouse("left", duration=0.04)
            self.current_hit += 1
            self.last_hit_time = now

            if self.current_hit >= self.hits:
                return ActionStatus.SUCCESS

        return ActionStatus.RUNNING


class Dodge(BaseAction):
    """Aksi reflek hindaran cepat (Shift) dengan frame kekebalan (i-frames)."""

    def __init__(self):
        super().__init__(name="Dodge", priority=ActionPriority.P1_REFLEX, timeout=0.6)
        self.executed = False

    def validate_precondition(self, state: Dict[str, Any]) -> bool:
        if not super().validate_precondition(state):
            return False
        # Cek ketersediaan stamina (> 20%)
        return state.get("player", {}).get("stamina_ratio", 1.0) >= 0.20

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if not self.executed and self.context:
            self.context.input_backend.press_key("shift", duration=0.05)
            self.executed = True
            return ActionStatus.SUCCESS
        return ActionStatus.SUCCESS if self.executed else ActionStatus.FAILED


class SwitchCharacter(BaseAction):
    """Aksi berganti karakter aktif ke slot tertentu (1, 2, 3, atau 4)."""

    def __init__(self, slot: int):
        super().__init__(name=f"SwitchCharacter_{slot}", priority=ActionPriority.P2_TACTICAL, timeout=0.8)
        self.slot = max(1, min(4, int(slot)))
        self.executed = False

    def step(self, state: Dict[str, Any]) -> ActionStatus:
        if not self.executed and self.context:
            key_str = str(self.slot)
            self.context.input_backend.press_key(key_str, duration=0.06)
            self.executed = True
            return ActionStatus.SUCCESS
        return ActionStatus.SUCCESS if self.executed else ActionStatus.FAILED
