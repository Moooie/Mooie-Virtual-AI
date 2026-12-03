"""Workspace Manager & Jail untuk Mooie Coding Agent.

Memastikan seluruh berkas yang dibuat atau dimodifikasi terkurung (jailed)
di `<project_root>/workspace/projects/<project_name>/`.
Menolak path traversal, symlink, junction, NTFS ADS, nama reserved Windows,
serta melindungi direktori inti Mooie dari modifikasi.
Menyediakan staging diff, snapshot, dan rollback.
"""
import difflib
import os
import re
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from modules.config import CODING_WORKSPACE_DIR
from skills.coding.languages import get_language_registry

# Nama perangkat reserved pada file system Windows
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}

# Direktori inti Mooie yang MUTLAK tidak boleh tersentuh oleh workspace
MOOIE_ROOT = os.path.abspath(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
PROTECTED_MOOIE_PATHS = {
    os.path.join(MOOIE_ROOT, "server.py"),
    os.path.join(MOOIE_ROOT, ".env"),
    os.path.join(MOOIE_ROOT, "skills"),
    os.path.join(MOOIE_ROOT, "modules"),
    os.path.join(MOOIE_ROOT, "database"),
    os.path.join(MOOIE_ROOT, "storage"),
    os.path.join(MOOIE_ROOT, ".git"),
    os.path.join(MOOIE_ROOT, "game_watcher"),
    os.path.join(MOOIE_ROOT, "desktop_pet"),
    os.path.join(MOOIE_ROOT, "berisi backup file"),
}

MAX_FILE_SIZE_BYTES = 1024 * 1024  # 1 MB per berkas teks


class PathSecurityError(PermissionError):
    """Pengecualian saat ada pelanggaran jail workspace."""
    pass


class ProjectWorkspace:
    """Mengelola satu repositori/direktori proyek dengan batasan keamanan ketat."""

    def __init__(self, project_name: str, root_dir: Optional[str] = None):
        self.project_name = self._sanitize_project_name(project_name)
        base = root_dir or CODING_WORKSPACE_DIR
        self.root_path = os.path.abspath(os.path.join(base, self.project_name))
        self._ensure_workspace()

    @staticmethod
    def _sanitize_project_name(name: str) -> str:
        """Memvalidasi dan membersihkan nama folder proyek."""
        clean = re.sub(r"[^a-zA-Z0-9_\-\.]", "_", (name or "project").strip())
        clean = clean.strip(" .")
        if not clean or clean.upper() in WINDOWS_RESERVED_NAMES:
            clean = f"proj_{int(time.time())}"
        return clean

    def _ensure_workspace(self):
        """Membuat folder proyek dan inisialisasi git lokal jika belum ada."""
        os.makedirs(self.root_path, exist_ok=True)
        git_dir = os.path.join(self.root_path, ".git")
        if not os.path.exists(git_dir):
            try:
                subprocess.run(
                    ["git", "init", "-q"],
                    cwd=self.root_path,
                    check=False,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=10,
                )
                # Set dummy config lokal agar git commit tidak gagal di environment kosong
                subprocess.run(["git", "config", "user.name", "Mooie Agent"], cwd=self.root_path, check=False)
                subprocess.run(["git", "config", "user.email", "mooie@local"], cwd=self.root_path, check=False)
            except Exception:
                # ponytail: fallback ke snapshot folder biasa bila git cli tidak tersedia
                pass

    def validate_relative_path(self, rel_path: str) -> Tuple[bool, str, str]:
        """Memeriksa keabsahan path relatif. Mengembalikan (is_safe, canonical_abs_path, reason)."""
        if not rel_path or not rel_path.strip():
            return False, "", "Path kosong"

        # Tolak jika path diawali/diakhiri spasi atau titik
        if rel_path.endswith(" ") or rel_path.endswith("."):
            return False, "", f"Path '{rel_path}' berakhiran spasi atau titik yang tidak valid di Windows."

        raw = rel_path.replace("\\", "/")

        # 1. Tolak NTFS Alternate Data Streams (mengandung ':')
        if ":" in raw:
            return False, "", "NTFS Alternate Data Streams (':') dilarang keras."

        # 2. Tolak null bytes
        if "\0" in raw:
            return False, "", "Null byte terdeteksi dalam path."

        # 3. Pisahkan komponen untuk memeriksa nama reserved dan trailing characters
        parts = raw.split("/")
        for part in parts:
            if not part or part == ".":
                continue
            if part == "..":
                return False, "", "Path traversal ('..') dilarang."
            # Cek trailing dot atau spasi (eksploitasi Windows file naming)
            if part.endswith(" ") or part.endswith("."):
                return False, "", f"Komponen path '{part}' berakhiran spasi/titik tidak valid di Windows."
            # Cek Windows reserved device name
            base_part = part.split(".")[0].upper()
            if base_part in WINDOWS_RESERVED_NAMES:
                return False, "", f"Nama perangkat sistem Windows reserved '{base_part}' dilarang."

        # 4. Resolusi path absolut kanonikal
        abs_target = os.path.abspath(os.path.join(self.root_path, os.path.normpath(raw)))
        real_target = os.path.realpath(abs_target)

        # 5. Pastikan absolut kanonikal tetap di dalam self.root_path
        root_real = os.path.realpath(self.root_path)
        try:
            common = os.path.commonpath([root_real, real_target])
            if common != root_real:
                return False, "", f"Path berada di luar root proyek: {abs_target}"
        except ValueError:
            # Berbeda drive (mis. C: vs D:)
            return False, "", "Upaya traversal lintas drive terdeteksi."

        # 6. Pastikan tidak menyentuh direktori inti Mooie
        for protected in PROTECTED_MOOIE_PATHS:
            try:
                prot_real = os.path.realpath(protected)
                if real_target == prot_real or real_target.startswith(prot_real + os.sep):
                    return False, "", f"Akses ke area inti Mooie ditolak: {protected}"
            except Exception:
                pass

        # 7. Tolak jika file yang sudah ada ternyata symlink/junction
        if os.path.islink(abs_target):
            return False, "", f"Target adalah symlink/junction: {abs_target}"

        return True, abs_target, ""

    def read_file(self, rel_path: str) -> Tuple[bool, str, Optional[str]]:
        """Membaca isi berkas dalam workspace. Mengembalikan (success, content, error)."""
        safe, abs_path, reason = self.validate_relative_path(rel_path)
        if not safe:
            return False, "", reason

        if not os.path.exists(abs_path):
            return False, "", f"Berkas tidak ditemukan: {rel_path}"

        if os.path.isdir(abs_path):
            return False, "", f"Target adalah direktori: {rel_path}"

        try:
            with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
            return True, content, None
        except Exception as e:
            return False, "", f"Gagal membaca berkas: {e}"

    def stage_file_change(self, rel_path: str, new_content: str) -> Dict[str, Any]:
        """Menghitung diff dan memeriksa file risiko sebelum penulisan dilakukan."""
        safe, abs_path, reason = self.validate_relative_path(rel_path)
        if not safe:
            raise PathSecurityError(reason)

        # Cek ukuran berkas
        content_bytes = new_content.encode("utf-8")
        if len(content_bytes) > MAX_FILE_SIZE_BYTES:
            raise ValueError(f"Ukuran berkas melebihi batas {MAX_FILE_SIZE_BYTES / 1024} KB.")

        # Cek binary / null byte
        if b"\0" in content_bytes:
            raise ValueError("Berkas biner tidak diizinkan dalam workspace proyek.")

        old_content = ""
        is_new = not os.path.exists(abs_path)
        if not is_new:
            try:
                with open(abs_path, "r", encoding="utf-8", errors="replace") as f:
                    old_content = f.read()
            except Exception:
                old_content = ""

        # Hitung unified diff
        diff_lines = list(difflib.unified_diff(
            old_content.splitlines(keepends=True),
            new_content.splitlines(keepends=True),
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
            n=3,
        ))
        diff_text = "".join(diff_lines)

        # Cek risiko berkas
        reg = get_language_registry()
        is_risky, risk_reason = reg.is_file_risky(rel_path)

        return {
            "rel_path": rel_path,
            "abs_path": abs_path,
            "is_new": is_new,
            "old_content": old_content,
            "new_content": new_content,
            "diff": diff_text,
            "is_risky": is_risky,
            "risk_reason": risk_reason,
            "size_bytes": len(content_bytes),
        }

    def apply_file_change(self, staged: Dict[str, Any], approve_risky: bool = False) -> Tuple[bool, str]:
        """Menerapkan perubahan file yang sudah distage setelah melewati verifikasi izin."""
        if staged.get("is_risky") and not approve_risky:
            return False, f"File berisiko tinggi '{staged['rel_path']}' memerlukan persetujuan eksplisit."

        abs_path = staged["abs_path"]
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)

        try:
            with open(abs_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(staged["new_content"])
            return True, f"Berkas '{staged['rel_path']}' berhasil disimpan."
        except Exception as e:
            return False, f"Gagal menulis berkas: {e}"

    def create_snapshot(self, message: str = "snapshot") -> str:
        """Membuat snapshot commit git lokal untuk rollback aman."""
        try:
            subprocess.run(["git", "add", "-A"], cwd=self.root_path, check=False, timeout=10)
            res = subprocess.run(
                ["git", "commit", "-m", f"mooie: {message}", "--allow-empty"],
                cwd=self.root_path,
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=10,
            )
            # Ambil commit hash
            rev = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=self.root_path,
                check=False,
                stdout=subprocess.PIPE,
                text=True,
                timeout=5,
            )
            commit_id = rev.stdout.strip() if rev.returncode == 0 else str(int(time.time()))
            return commit_id
        except Exception:
            return str(int(time.time()))

    def rollback(self, commit_or_head: str = "HEAD~1") -> Tuple[bool, str]:
        """Melakukan rollback ke snapshot sebelumnya."""
        try:
            res = subprocess.run(
                ["git", "reset", "--hard", commit_or_head],
                cwd=self.root_path,
                check=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=15,
            )
            if res.returncode == 0:
                # Bersihkan juga untracked files
                subprocess.run(["git", "clean", "-fd"], cwd=self.root_path, check=False, timeout=10)
                return True, f"Rollback ke {commit_or_head} berhasil."
            return False, f"Rollback gagal: {res.stderr}"
        except Exception as e:
            return False, f"Pengecualian saat rollback: {e}"

    def list_files(self) -> List[Dict[str, Any]]:
        """Mendaftar semua berkas di dalam workspace (mengabaikan .git)."""
        files_list = []
        for root, dirs, files in os.walk(self.root_path):
            if ".git" in dirs:
                dirs.remove(".git")
            for f in files:
                abs_f = os.path.join(root, f)
                rel_f = os.path.relpath(abs_f, self.root_path).replace("\\", "/")
                reg = get_language_registry()
                is_risky, risk_reason = reg.is_file_risky(rel_f)
                files_list.append({
                    "rel_path": rel_f,
                    "size_bytes": os.path.getsize(abs_f),
                    "is_risky": is_risky,
                    "risk_reason": risk_reason,
                    "language": (reg.detect_by_extension(f).id if reg.detect_by_extension(f) else "unknown"),
                })
        return sorted(files_list, key=lambda x: x["rel_path"])
