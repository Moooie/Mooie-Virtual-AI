"""Base classes dan permission model untuk Sistem Skill Mooie (Fitur No. 8)."""
from enum import Enum
from typing import Set, Dict, Any, Optional
import time


class SkillPermission(str, Enum):
    FILESYSTEM_READ = "filesystem:read"
    FILESYSTEM_WRITE = "filesystem:write"
    BROWSER = "browser"
    NETWORK = "network"
    AUDIO = "audio"
    SYSTEM_COMMAND = "system:command"
    WORKSPACE_READ = "workspace:read"
    WORKSPACE_WRITE = "workspace:write"
    CODE_VALIDATE = "code:validate"
    CODE_TEST = "code:test"
    CODE_RUN = "code:run"
    DEPENDENCY_INSTALL = "dependency:install"


class SkillContext:
    """Konteks eksekusi skill yang membawa metadata pemanggil dan cancellation token."""

    def __init__(
        self,
        caller: str = "system",
        user_id: str = "default",
        session_id: str = "default",
        platform: str = "web",
        parameters: Optional[Dict[str, Any]] = None,
        is_admin: bool = False,
    ):
        self.caller = caller
        self.user_id = user_id
        self.session_id = session_id
        self.platform = platform
        self.parameters = parameters or {}
        self.is_admin = is_admin
        self._is_cancelled = False
        self.created_at = time.time()

    def cancel(self):
        self._is_cancelled = True

    @property
    def is_cancelled(self) -> bool:
        return self._is_cancelled


class SkillResult:
    """Hasil standar dari setiap eksekusi skill."""

    def __init__(
        self,
        success: bool,
        message: str = "",
        data: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        duration_ms: float = 0.0,
    ):
        self.success = success
        self.message = message
        self.data = data or {}
        self.error = error
        self.duration_ms = duration_ms

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "message": self.message,
            "data": self.data,
            "error": self.error,
            "duration_ms": self.duration_ms,
        }

    def __repr__(self) -> str:
        status = "OK" if self.success else f"FAIL({self.error})"
        return f"<SkillResult {status} dur={self.duration_ms:.1f}ms msg={self.message[:40]!r}>"


class SkillBase:
    """Kelas dasar untuk setiap plugin / skill Mooie."""

    name: str = "base_skill"
    version: str = "1.0.0"
    description: str = "Deskripsi skill dasar"
    permissions: Set[SkillPermission] = set()
    enabled: bool = True

    def __init__(self):
        self._active_contexts = set()

    def can_execute(self, context: SkillContext) -> bool:
        """Memeriksa apakah konteks memenuhi syarat hak akses skill."""
        if not self.enabled:
            return False
        # Skill sensitif butuh konteks terpercaya (lokal/admin).
        sensitive = {
            SkillPermission.SYSTEM_COMMAND,
            SkillPermission.FILESYSTEM_WRITE,
            SkillPermission.BROWSER,
            SkillPermission.WORKSPACE_WRITE,
            SkillPermission.CODE_VALIDATE,
            SkillPermission.CODE_TEST,
            SkillPermission.CODE_RUN,
            SkillPermission.DEPENDENCY_INSTALL,
        }
        if (self.permissions & sensitive) and not context.is_admin:
            return False
        return True

    def execute(self, context: SkillContext, **kwargs) -> SkillResult:
        """Metode utama eksekusi yang wajib diimplementasikan oleh turunan."""
        raise NotImplementedError("Skill wajib mengimplementasikan metode execute()")

    def cancel_all(self):
        """Membatalkan seluruh eksekusi yang sedang berjalan."""
        for ctx in list(self._active_contexts):
            ctx.cancel()
        self._active_contexts.clear()
