"""Registry terpusat untuk penemuan dan eksekusi Skill Mooie dengan audit log."""
import time
import logging
import threading
from typing import Dict, List, Optional, Any
from .base import SkillBase, SkillContext, SkillResult

logger = logging.getLogger("SkillsRegistry")


class SkillRegistry:
    """Manajer pendaftaran dan eksekusi skill dinamis."""

    def __init__(self):
        self._skills: Dict[str, SkillBase] = {}
        self._lock = threading.Lock()
        self._init_audit_table()

    def _init_audit_table(self):
        """Membuat tabel audit jika belum ada."""
        try:
            from modules.db import get_chat_db
            with get_chat_db() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS skill_audit (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        skill_name TEXT NOT NULL,
                        caller TEXT NOT NULL,
                        platform TEXT NOT NULL,
                        success INTEGER NOT NULL,
                        message TEXT,
                        error TEXT,
                        duration_ms REAL NOT NULL,
                        executed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                conn.commit()
        except Exception as e:
            logger.warning("[SkillRegistry] Database audit table init fallback: %s", e)

    def register(self, skill: SkillBase):
        """Mendaftarkan skill baru ke registry."""
        with self._lock:
            self._skills[skill.name.lower()] = skill
            logger.info("[SkillRegistry] Skill '%s' v%s terdaftar.", skill.name, skill.version)

    def unregister(self, name: str):
        """Menghapus pendaftaran skill."""
        with self._lock:
            self._skills.pop(name.lower(), None)

    def get(self, name: str) -> Optional[SkillBase]:
        """Mengambil instance skill berdasarkan nama."""
        with self._lock:
            return self._skills.get(name.lower())

    def list_skills(self) -> List[Dict[str, Any]]:
        """Mendaftar semua skill yang aktif beserta izinnya."""
        with self._lock:
            return [
                {
                    "name": s.name,
                    "version": s.version,
                    "description": s.description,
                    "permissions": [p.value for p in s.permissions],
                    "enabled": s.enabled,
                }
                for s in self._skills.values()
            ]

    def record_audit(self, skill_name: str, context: SkillContext, result: SkillResult):
        """Mencatat riwayat eksekusi ke sqlite audit table."""
        try:
            from modules.db import get_chat_db
            with get_chat_db() as conn:
                conn.execute(
                    """
                    INSERT INTO skill_audit (skill_name, caller, platform, success, message, error, duration_ms)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        skill_name,
                        context.caller,
                        context.platform,
                        1 if result.success else 0,
                        result.message[:255] if result.message else "",
                        result.error[:255] if result.error else "",
                        result.duration_ms,
                    )
                )
                conn.commit()
        except Exception as e:
            logger.debug("[SkillRegistry] Gagal mencatat audit log: %s", e)

    def execute(self, name: str, context: Optional[SkillContext] = None, **kwargs) -> SkillResult:
        """Mengeksekusi skill secara aman dengan pengukuran waktu, permission check, dan audit."""
        skill = self.get(name)
        if not skill:
            return SkillResult(success=False, error=f"Skill '{name}' tidak ditemukan.")

        ctx = context or SkillContext(caller="system", is_admin=True)

        if not skill.can_execute(ctx):
            res = SkillResult(
                success=False,
                error=f"Izin ditolak untuk skill '{name}' pada konteks caller={ctx.caller} platform={ctx.platform}."
            )
            self.record_audit(name, ctx, res)
            return res

        t0 = time.perf_counter()
        try:
            result = skill.execute(ctx, **kwargs)
        except Exception as e:
            logger.error("[SkillRegistry] Exception saat eksekusi skill '%s': %s", name, e, exc_info=True)
            result = SkillResult(success=False, error=str(e))
        finally:
            dur = (time.perf_counter() - t0) * 1000.0
            result.duration_ms = dur

        self.record_audit(name, ctx, result)
        return result


# Singleton registry global
_global_registry: Optional[SkillRegistry] = None
_registry_lock = threading.Lock()


def get_registry() -> SkillRegistry:
    global _global_registry
    if _global_registry is None:
        with _registry_lock:
            if _global_registry is None:
                _global_registry = SkillRegistry()
    return _global_registry
