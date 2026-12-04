"""Skill Backup Otomatis Mingguan dengan DPAPI Encryption dan Retensi (Fitur No. 1)."""
import os
import io
import json
import time
import zipfile
import hashlib
import sqlite3
import logging
import threading
from typing import List, Dict, Any, Optional, Tuple

from skills.base import SkillBase, SkillContext, SkillResult, SkillPermission
from skills.backup.dpapi import protect_data

logger = logging.getLogger("BackupSkill")


class BackupSkill(SkillBase):
    """Skill pencadangan mingguan berkas proyek dan database secara aman."""

    name: str = "backup"
    version: str = "1.0.0"
    description: str = "Pencadangan proyek mingguan otomatis dengan enkripsi DPAPI untuk kredensial"
    permissions = {SkillPermission.FILESYSTEM_READ, SkillPermission.FILESYSTEM_WRITE}
    enabled: bool = True

    EXCLUDE_DIRS = {
        ".venv",
        "node_modules",
        ".pip_cache",
        ".npm_cache",
        ".cargo_cache",
        ".rustup_cache",
        ".browser_cache",
        ".playwright_browsers",
        "berisi backup file",
        "__pycache__",
        ".git",
        ".browser_profile",
        "temp_audio",
        "storage",
        "uploads",
        "target",
    }

    ALLOWED_EXTENSIONS = {
        ".py", ".js", ".html", ".css", ".bat", ".ps1", ".md", ".json", ".txt",
        ".vrm", ".env.example", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".xml",
        ".svg", ".csv", ".sql",
    }

    def __init__(
        self,
        base_dir: Optional[str] = None,
        backup_dir: Optional[str] = None,
        interval_days: int = 7,
        max_keep: int = 8,
        db_paths: Optional[List[str]] = None,
    ):
        super().__init__()
        default_base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.base_dir = os.path.abspath(base_dir or default_base)
        self.backup_dir = os.path.abspath(
            backup_dir or os.path.join(self.base_dir, "berisi backup file", "weekly")
        )
        self.interval_seconds = interval_days * 86400
        self.max_keep = max_keep
        self.db_paths = list(db_paths) if db_paths else None
        self._backup_lock = threading.Lock()
        os.makedirs(self.backup_dir, exist_ok=True)

    def _get_metadata_path(self) -> str:
        return os.path.join(self.backup_dir, ".backup_meta.json")

    def get_last_backup_time(self) -> float:
        """Mengambil waktu pencadangan mingguan terakhir."""
        meta_file = self._get_metadata_path()
        if os.path.exists(meta_file):
            try:
                with open(meta_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    return float(data.get("last_backup_time", 0.0))
            except Exception:
                pass
        return 0.0

    def _save_last_backup_time(self, t: float, archive_name: str, count: int, size_mb: float):
        meta_file = self._get_metadata_path()
        try:
            with open(meta_file, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "last_backup_time": t,
                        "last_backup_date": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t)),
                        "last_archive": archive_name,
                        "total_files": count,
                        "size_mb": round(size_mb, 2),
                    },
                    f,
                    indent=2,
                )
        except Exception as e:
            logger.warning("[BackupSkill] Gagal menyimpan metadata backup: %s", e)

    def should_run_backup(self) -> bool:
        """Memeriksa apakah sudah saatnya melakukan pencadangan mingguan (>= 7 hari)."""
        last_t = self.get_last_backup_time()
        return (time.time() - last_t) >= self.interval_seconds

    def _clean_old_backups(self):
        """Menjaga batas maksimal arsip (retensi default 8 versi)."""
        try:
            archives = []
            for fname in os.listdir(self.backup_dir):
                if fname.startswith("mooie_backup_") and fname.endswith(".zip"):
                    fpath = os.path.join(self.backup_dir, fname)
                    archives.append((os.path.getmtime(fpath), fpath))

            archives.sort(key=lambda x: x[0], reverse=True)
            if len(archives) > self.max_keep:
                for _, path_to_remove in archives[self.max_keep:]:
                    try:
                        os.remove(path_to_remove)
                        logger.info("[BackupSkill] Rotasi: Menghapus backup lama %s", os.path.basename(path_to_remove))
                    except Exception as e:
                        logger.warning("[BackupSkill] Gagal menghapus backup lama %s: %s", path_to_remove, e)
        except Exception as e:
            logger.warning("[BackupSkill] Error saat rotasi backup: %s", e)

    def _resolve_db_paths(self) -> List[Tuple[str, str]]:
        """Menentukan path database yang benar (database/chat.db & database/files.db)."""
        if self.db_paths:
            return [(os.path.abspath(p), os.path.basename(p)) for p in self.db_paths]

        try:
            from modules.db import CHAT_DB_PATH, FILES_DB_PATH
            return [(CHAT_DB_PATH, "chat.db"), (FILES_DB_PATH, "files.db")]
        except Exception:
            # Fallback untuk pemakaian standalone / test
            return [
                (os.path.join(self.base_dir, "database", "chat.db"), "chat.db"),
                (os.path.join(self.base_dir, "database", "files.db"), "files.db"),
            ]

    def _backup_sqlite_to_bytes(self, db_path: str) -> Optional[bytes]:
        """Menyalin database SQLite secara konsisten menggunakan backup API."""
        if not os.path.exists(db_path):
            return None
        try:
            src_conn = sqlite3.connect(db_path)
            mem_conn = sqlite3.connect(":memory:")
            src_conn.backup(mem_conn)
            src_conn.close()

            # Ekspor SQLite memori ke bytes
            temp_bytes = io.BytesIO()
            for line in mem_conn.iterdump():
                temp_bytes.write((line + "\n").encode("utf-8", errors="replace"))
            mem_conn.close()
            return temp_bytes.getvalue()
        except Exception as e:
            logger.warning("[BackupSkill] Gagal backup SQLite %s: %s", db_path, e)
            return None

    def execute(self, context: SkillContext, force: bool = False, **kwargs) -> SkillResult:
        """Menjalankan proses backup berkas dan database."""
        now = time.time()
        if not force and not self.should_run_backup():
            last_t = self.get_last_backup_time()
            days_ago = (now - last_t) / 86400.0 if last_t > 0 else 0
            return SkillResult(
                success=True,
                message=f"Backup mingguan belum jatuh tempo (terakhir {days_ago:.1f} hari lalu).",
                data={"skipped": True, "last_backup_time": last_t},
            )

        # Cegah dua proses backup berjalan bersamaan (scheduler + manual).
        if not self._backup_lock.acquire(blocking=False):
            return SkillResult(
                success=True,
                message="Backup lain sedang berjalan; permintaan ini dilewati.",
                data={"skipped": True, "busy": True},
            )

        try:
            return self._execute_backup(context, now)
        finally:
            self._backup_lock.release()

    def _execute_backup(self, context: SkillContext, now: float) -> SkillResult:
        """Implementasi inti backup, dipanggil dengan lock sudah dipegang."""
        ts_str = time.strftime("%Y%m%d_%H%M%S", time.localtime(now))
        archive_name = f"mooie_backup_{ts_str}.zip"
        archive_path = os.path.join(self.backup_dir, archive_name)

        manifest: Dict[str, str] = {}
        total_files = 0

        logger.info("[BackupSkill] Memulai pembuatan backup mingguan: %s", archive_name)

        try:
            with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                # 1. Arsipkan berkas proyek standar
                exclude_dirs_lower = {d.lower() for d in self.EXCLUDE_DIRS}
                for root, dirs, files in os.walk(self.base_dir):
                    # Filter direktori yang dikecualikan (case-insensitive di Windows)
                    dirs[:] = [d for d in dirs if d.lower() not in exclude_dirs_lower]

                    for f in files:
                        if context.is_cancelled:
                            return SkillResult(success=False, error="Proses backup dibatalkan oleh pengguna.")

                        fpath = os.path.join(root, f)
                        rel_path = os.path.relpath(fpath, self.base_dir)
                        f_lower = f.lower()
                        ext = os.path.splitext(f)[1].lower()

                        # Jangan simpan .env plaintext (case-insensitive; ditangani khusus dengan DPAPI)
                        if f_lower == ".env" or (f_lower.startswith(".env.") and f_lower != ".env.example"):
                            continue

                        # Periksa ekstensi yang diizinkan
                        if ext in self.ALLOWED_EXTENSIONS or f in {"requirements.txt", "manifest.json", "sw.js"}:
                            try:
                                with open(fpath, "rb") as fp:
                                    content = fp.read()
                                sha = hashlib.sha256(content).hexdigest()
                                manifest[rel_path] = sha
                                zf.writestr(rel_path, content)
                                total_files += 1
                            except Exception as e:
                                logger.debug("[BackupSkill] Lewati berkas %s: %s", rel_path, e)

                # 2. Tangani .env dengan enkripsi Windows DPAPI
                env_path = os.path.join(self.base_dir, ".env")
                if os.path.exists(env_path):
                    try:
                        with open(env_path, "rb") as env_fp:
                            env_content = env_fp.read()
                        encrypted_env = protect_data(env_content, description="Mooie Backup .env")
                        zf.writestr("env.dpapi.bin", encrypted_env)
                        manifest["env.dpapi.bin"] = hashlib.sha256(encrypted_env).hexdigest()
                        total_files += 1
                        logger.info("[BackupSkill] Kredensial .env berhasil dienkripsi via DPAPI.")
                    except Exception as e:
                        logger.warning("[BackupSkill] Gagal mengamankan .env via DPAPI: %s", e)

                # 3. Tangani salinan database SQLite secara aman
                # Path diambil dari modules.db (database/chat.db & database/files.db),
                # bukan folder data/ yang sudah tidak dipakai.
                for db_full_path, db_name in self._resolve_db_paths():
                    dump_bytes = self._backup_sqlite_to_bytes(db_full_path)
                    if dump_bytes:
                        arcname = f"data_dumps/{db_name}.sql"
                        zf.writestr(arcname, dump_bytes)
                        manifest[arcname] = hashlib.sha256(dump_bytes).hexdigest()
                        total_files += 1
                    else:
                        logger.warning("[BackupSkill] Database tidak ditemukan/dilewati: %s", db_full_path)

                # 4. Tulis manifest.sha256 ke dalam arsip
                manifest_json = json.dumps(manifest, indent=2)
                zf.writestr("manifest.sha256.json", manifest_json.encode("utf-8"))

            size_mb = os.path.getsize(archive_path) / (1024 * 1024)
            self._save_last_backup_time(now, archive_name, total_files, size_mb)
            self._clean_old_backups()

            msg = f"Backup mingguan berhasil dibuat: {archive_name} ({total_files} file, {size_mb:.2f} MB)."
            logger.info("[BackupSkill] %s", msg)

            return SkillResult(
                success=True,
                message=msg,
                data={
                    "archive_path": archive_path,
                    "archive_name": archive_name,
                    "total_files": total_files,
                    "size_mb": round(size_mb, 2),
                    "created_at": now,
                },
            )
        except Exception as e:
            logger.error("[BackupSkill] Gagal membuat backup mingguan: %s", e, exc_info=True)
            if os.path.exists(archive_path):
                try:
                    os.remove(archive_path)
                except Exception:
                    pass
            return SkillResult(success=False, error=str(e))
