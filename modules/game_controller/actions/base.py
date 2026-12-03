"""Base Action & Action Status Architecture (Fase 2).
Menyediakan abstraksi non-blocking tick-based untuk seluruh action primitives.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
import time
from typing import Any, Dict, Optional


class ActionStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    PREEMPTED = "preempted"


class ActionPriority(Enum):
    P0_EMERGENCY = 0   # Killswitch, emergency stops
    P1_REFLEX = 1      # Dodge iframe, critical HP healer switch
    P2_TACTICAL = 2    # CastSkill, CastBurst, AttackCombo
    P3_NAVIGATION = 3  # MoveTo, LookAt, Interact, LootArea


@dataclass
class ActionContext:
    """Konteks runtime yang disuplai ke action primitive saat dieksekusi."""
    input_backend: Any
    safety_guard: Any = None
    tracker: Any = None
    on_event_cb: Optional[Any] = None


class BaseAction(ABC):
    """Kelas dasar untuk seluruh aksi motorik game."""

    def __init__(
        self,
        name: str,
        priority: ActionPriority = ActionPriority.P3_NAVIGATION,
        timeout: float = 5.0,
    ):
        self.name = name
        self.priority = priority
        self.timeout = timeout
        self.status = ActionStatus.PENDING
        self.start_time: float = 0.0
        self.context: Optional[ActionContext] = None

    def validate_precondition(self, state: Dict[str, Any]) -> bool:
        """Memeriksa apakah kondisi game mengizinkan aksi ini dijalankan."""
        if state.get("ui", {}).get("is_loading", False):
            return False
        return True

    def start(self, context: ActionContext, state: Dict[str, Any]):
        """Inisialisasi aksi saat pertama kali diambil dari antrean."""
        self.context = context
        self.start_time = time.time()
        self.status = ActionStatus.RUNNING

    @abstractmethod
    def step(self, state: Dict[str, Any]) -> ActionStatus:
        """Satu langkah evaluasi non-blocking per tick.
        Mengembalikan status aksi saat ini (RUNNING, SUCCESS, FAILED).
        """
        pass

    def cancel(self):
        """Membatalkan aksi ketika diinterupsi oleh aksi berprioritas lebih tinggi."""
        self.status = ActionStatus.PREEMPTED

    def is_timed_out(self) -> bool:
        """Memeriksa apakah aksi melampaui batas waktu maksimum."""
        if self.timeout <= 0:
            return False
        return (time.time() - self.start_time) > self.timeout
