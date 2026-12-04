"""Gerbang izin untuk aksi destruktif (hapus file, timpa riwayat git, shutdown).

Tujuannya bukan melarang, tapi memaksa ada keputusan eksplisit sebelum aksi
yang tidak bisa dibatalkan. Tanpa konfirmasi, aksi ditolak dengan token yang
bisa dipakai untuk melanjutkan.
"""

import re
import secrets
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

# (pola, alasan manusiawi)
DESTRUCTIVE_PATTERNS: List[Tuple[str, str]] = [
    (r"\brm\s+-[a-z]*r[a-z]*f|\brm\s+-[a-z]*f[a-z]*r", "hapus rekursif paksa"),
    (r"\brmdir\s+/s\b|\bdel\s+/[a-z]*[fq]|\berase\s+/", "hapus paksa Windows"),
    (r"\bformat\s+[a-z]:", "format drive"),
    (r"\bshutdown\b|\bpoweroff\b|\breboot\b", "matikan atau reboot mesin"),
    (r"git\s+reset\s+--hard", "buang perubahan git yang belum disimpan"),
    (r"git\s+clean\s+-[a-z]*[fd]", "hapus file untracked git"),
    (r"git\s+push\s+.*--force|git\s+push\s+-f\b", "timpa riwayat remote"),
    (r"\b(drop|truncate)\s+(table|database|schema)\b", "hapus data database"),
    (r"\b(curl|wget)\b[^|]*\|\s*(sh|bash)\b", "unduh lalu langsung jalankan"),
    (r"\bsend[-_]?(message|email)\b", "kirim pesan keluar"),
    (r"\bremove-item\b.*-recurse\b", "hapus rekursif PowerShell"),
    (r"\bstop-computer\b|\brestart-computer\b", "matikan atau restart komputer PowerShell"),
    (r"\binvoke-expression\b|\biex\b", "eksekusi ekspresi PowerShell dinamis"),
    (r"\bformat-volume\b", "format volume PowerShell"),
]

DEFAULT_TTL = 180.0


class PermissionGate:
    """Menyimpan permintaan konfirmasi yang belum dijawab."""

    def __init__(self, ttl: float = DEFAULT_TTL):
        self.ttl = ttl
        self._pending: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def classify(command: Any) -> Optional[str]:
        """Mengembalikan alasan jika perintah destruktif, atau None."""
        if isinstance(command, (list, tuple)):
            text = " ".join(str(part) for part in command)
        else:
            text = str(command or "")
        text = text.strip().lower()
        if not text:
            return None
        for pattern, reason in DESTRUCTIVE_PATTERNS:
            if re.search(pattern, text):
                return reason
        return None

    def evaluate(self, command: Any, token: Optional[str] = None) -> Dict[str, Any]:
        """Menilai perintah. Jika butuh konfirmasi, kembalikan token baru."""
        reason = self.classify(command)
        if not reason:
            return {"allowed": True, "reason": "", "token": None}

        with self._lock:
            self._purge_expired_locked()
            if token:
                entry = self._pending.get(token)
                if entry and entry.get("state") == "confirmed" and entry.get("command") == command:
                    self._pending.pop(token, None)
                    return {"allowed": True, "reason": f"dikonfirmasi: {reason}", "token": token}

            new_token = secrets.token_hex(16)
            self._pending[new_token] = {
                "command": command,
                "reason": reason,
                "created": time.time(),
                "state": "pending",
            }
            return {"allowed": False, "reason": reason, "token": new_token}

    def confirm(self, token: str) -> bool:
        with self._lock:
            self._purge_expired_locked()
            entry = self._pending.get(token)
            if not entry or entry["state"] != "pending":
                return False
            entry["state"] = "confirmed"
            return True

    def cancel(self, token: str) -> bool:
        with self._lock:
            return self._pending.pop(token, None) is not None

    def pending(self) -> List[Dict[str, Any]]:
        with self._lock:
            self._purge_expired_locked()
            return [
                {"token": token, "reason": entry["reason"], "command": entry["command"]}
                for token, entry in self._pending.items()
                if entry["state"] == "pending"
            ]

    def _purge_expired_locked(self) -> None:
        cutoff = time.time() - self.ttl
        for token in [t for t, e in self._pending.items() if e["created"] < cutoff]:
            self._pending.pop(token, None)


_gate = PermissionGate()


def get_permission_gate() -> PermissionGate:
    return _gate