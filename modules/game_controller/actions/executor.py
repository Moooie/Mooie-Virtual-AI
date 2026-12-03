"""Action Executor & Preemptible Priority Dispatcher.
Mengelola antrean aksi berprioritas, penanganan interupsi (preemption), dan pemutakhiran tick non-blocking.
"""

import heapq
import itertools
import logging
from typing import Any, Dict, List, Optional
from .base import BaseAction, ActionContext, ActionPriority, ActionStatus

logger = logging.getLogger("ActionExecutor")


class ActionExecutor:
    """Eksekutor aksi motorik otonom berbasis antrean prioritas dan evaluasi per tick."""

    def __init__(self, context: ActionContext):
        self.context = context
        self.current_action: Optional[BaseAction] = None
        # Antrean prioritas heap: (priority_int, sequence_counter, action)
        self._queue: List[Any] = []
        self._counter = itertools.count()

    def submit(self, action: BaseAction, state: Optional[Dict[str, Any]] = None) -> bool:
        """Mendaftarkan aksi baru ke dalam eksekutor.
        Jika prioritas aksi baru lebih tinggi (angka enum lebih kecil) dari aksi yang sedang berjalan,
        maka aksi saat ini di-preempt (dibatalkan) dan aksi baru langsung mengambil alih.
        """
        # Validasi prakondisi awal jika state disediakan
        if state is not None and not action.validate_precondition(state):
            logger.warning("[ActionExecutor] Prakondisi '%s' tidak terpenuhi. Ditolak.", action.name)
            return False

        # Cek Preemption
        if self.current_action is not None and self.current_action.status == ActionStatus.RUNNING:
            if action.priority.value < self.current_action.priority.value:
                logger.info(
                    "[ActionExecutor] PREEMPTION: '%s' (P%d) menginterupsi '%s' (P%d)!",
                    action.name,
                    action.priority.value,
                    self.current_action.name,
                    self.current_action.priority.value,
                )
                self.current_action.cancel()
                self.current_action = action
                if state:
                    self.current_action.start(self.context, state)
                return True

        # Masukkan ke heap antrean prioritas
        count = next(self._counter)
        heapq.heappush(self._queue, (action.priority.value, count, action))
        return True

    def cancel_all(self):
        """Membatalkan seluruh antrean aksi dan melepas semua tombol (Emergency)."""
        if self.current_action:
            self.current_action.cancel()
            self.current_action = None
        self._queue.clear()
        if self.context and self.context.input_backend:
            self.context.input_backend.release_all()

    def is_idle(self) -> bool:
        """Memeriksa apakah tidak ada aksi yang sedang berjalan atau menunggu."""
        return self.current_action is None and len(self._queue) == 0

    def get_current_action(self) -> Optional[BaseAction]:
        return self.current_action

    def tick(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """Satu siklus evaluasi non-blocking dipanggil di setiap frame persepsi (< 1 ms)."""
        # 1. Jika tidak ada aksi aktif, ambil dari antrean
        if self.current_action is None or self.current_action.status != ActionStatus.RUNNING:
            while self._queue:
                _, _, next_act = heapq.heappop(self._queue)
                if next_act.validate_precondition(state):
                    self.current_action = next_act
                    self.current_action.start(self.context, state)
                    break
                else:
                    logger.debug("[ActionExecutor] Mengabaikan '%s' karena prakondisi gagal.", next_act.name)

        if self.current_action is None:
            return {"status": "idle", "active_action": None}

        # 2. Jalankan satu step non-blocking dari aksi aktif
        status = self.current_action.step(state)
        self.current_action.status = status

        result = {
            "status": status.value,
            "active_action": self.current_action.name,
            "priority": self.current_action.priority.value,
        }

        # 3. Jika selesai atau gagal, lepaskan referensi aksi aktif
        if status in (ActionStatus.SUCCESS, ActionStatus.FAILED, ActionStatus.PREEMPTED):
            logger.debug("[ActionExecutor] Aksi '%s' selesai dengan status: %s", self.current_action.name, status.value)
            if status != ActionStatus.SUCCESS and hasattr(self.current_action, "cancel"):
                self.current_action.cancel()
            self.current_action = None

        return result
