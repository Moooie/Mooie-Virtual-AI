"""Manajer Web Preview Server Terisolasi untuk Proyek HTML/CSS/JS.

Fitur:
1. Membuka loopback server (127.0.0.1) pada port acak bebas.
2. Mendaftarkan origin spesifik ke allowlist privasi browser (skills.browser.privacy).
3. Menghentikan server dan mencabut izin saat selesai atau saat killswitch ditekan.
"""
import functools
import http.server
import logging
import os
import socket
import threading
import urllib.parse
from typing import Dict, Optional, Tuple

from modules.config import CODING_WORKSPACE_DIR
from skills.browser.privacy import register_preview_origin, unregister_preview_origin

logger = logging.getLogger("PreviewServer")


def _is_link_or_junction(path: str) -> bool:
    """Memeriksa apakah path merupakan symlink atau NTFS junction."""
    if os.path.islink(path):
        return True
    isjunction = getattr(os.path, "isjunction", None)
    if callable(isjunction):
        try:
            if isjunction(path):
                return True
        except OSError:
            pass
    return False


class JailedHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    """Handler HTTP statis yang dikunci ketat ke satu direktori proyek."""

    def __init__(self, *args, directory: str = "", **kwargs):
        self._project_dir = os.path.realpath(os.path.abspath(directory))
        super().__init__(*args, directory=self._project_dir, **kwargs)

    def log_message(self, format: str, *args):
        # Meredam logging stdout agar tidak mencemari konsol
        pass

    def list_directory(self, path):
        """Menonaktifkan directory listing sepenuhnya demi keamanan."""
        self.send_error(403, "Directory listing disabled")
        return None

    def _is_within_project(self, fs_path: str) -> bool:
        try:
            target_real = os.path.realpath(fs_path)
            return os.path.commonpath([self._project_dir, target_real]) == self._project_dir
        except ValueError:
            return False

    def _validate_request_path(self) -> Tuple[bool, str]:
        """Memvalidasi request path terhadap dotfiles, traversal, dan symlink/junction escape."""
        raw_path = self.path or ""
        if "\x00" in raw_path or "\\" in raw_path:
            return False, "Forbidden path characters"

        url_path = urllib.parse.urlsplit(raw_path).path
        decoded = urllib.parse.unquote(url_path)
        if "\x00" in decoded or "\\" in decoded:
            return False, "Forbidden path characters"

        # Tolak segmen traversal dan dotfile (segmen diawali '.')
        for seg in decoded.split("/"):
            if not seg:
                continue
            if seg.startswith("."):
                return False, "Access to hidden files or traversal paths is forbidden"

        translated = self.translate_path(raw_path)

        # Periksa kembali segmen relatif hasil translate_path
        try:
            rel = os.path.relpath(translated, self._project_dir)
        except ValueError:
            return False, "Cross-drive access forbidden"

        if rel != ".":
            for seg in rel.replace("\\", "/").split("/"):
                if not seg:
                    continue
                if seg.startswith("."):
                    return False, "Access to hidden files is forbidden"

        # Tolak symlink/junction atau realpath yang keluar dari self._project_dir
        if not self._is_within_project(translated):
            return False, "Path escapes project directory"

        # Periksa komponen symlink/junction antara target dan root
        check_p = os.path.abspath(translated)
        while True:
            if _is_link_or_junction(check_p) and not self._is_within_project(check_p):
                return False, "Symlink or junction escapes project directory"
            if os.path.normcase(check_p) == os.path.normcase(self._project_dir):
                break
            parent = os.path.dirname(check_p)
            if parent == check_p:
                break
            check_p = parent

        return True, translated

    def send_head(self):
        allowed, result = self._validate_request_path()
        if not allowed:
            self.send_error(403, result)
            return None

        translated = result
        if os.path.isdir(translated):
            # Jika direktori memiliki index.html/index.htm, pastikan index tidak berupa symlink escape
            found_index = False
            for idx_name in ("index.html", "index.htm"):
                idx_path = os.path.join(translated, idx_name)
                if os.path.exists(idx_path):
                    if not self._is_within_project(idx_path):
                        self.send_error(403, "Index file escapes project directory")
                        return None
                    found_index = True
                    break
            if not found_index:
                return self.list_directory(translated)

        return super().send_head()


class PreviewManager:
    """Manajer siklus hidup server preview web lokal."""

    def __init__(self):
        self._servers: Dict[str, Tuple[http.server.HTTPServer, threading.Thread, int]] = {}
        self._lock = threading.RLock()

    @staticmethod
    def _find_free_port() -> int:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def start_preview(
        self,
        project_name: str,
        directory: str,
        workspace_root: Optional[str] = None,
    ) -> Tuple[bool, str, Optional[str]]:
        """Memulai HTTP server lokal untuk sebuah proyek web di dalam workspace coding."""
        with self._lock:
            # Hentikan server lama untuk proyek ini jika ada
            self.stop_preview(project_name)

            if not directory or not os.path.isdir(directory):
                err = f"Direktori proyek tidak ditemukan: {directory}"
                return False, "", err

            ws_root = workspace_root or CODING_WORKSPACE_DIR
            ws_real = os.path.realpath(ws_root)
            dir_real = os.path.realpath(directory)

            try:
                common = os.path.commonpath([ws_real, dir_real])
            except ValueError:
                return False, "", "Direktori proyek berada di luar workspace coding (lintas drive)."

            if common != ws_real:
                return False, "", "Direktori proyek berada di luar workspace coding yang diizinkan."

            # Jangan pernah menyajikan root global CODING_WORKSPACE_DIR secara langsung
            if workspace_root is None and dir_real == os.path.realpath(CODING_WORKSPACE_DIR):
                return False, "", "Tidak diizinkan menyajikan root workspace coding secara langsung."

            port = self._find_free_port()
            handler = functools.partial(JailedHTTPRequestHandler, directory=dir_real)

            try:
                server = http.server.HTTPServer(("127.0.0.1", port), handler)
            except Exception as e:
                return False, "", f"Gagal mengikat port loopback {port}: {e}"

            thread = threading.Thread(
                target=server.serve_forever,
                name=f"preview-{project_name}-{port}",
                daemon=True,
            )
            thread.start()

            origin = f"http://127.0.0.1:{port}"
            register_preview_origin(origin)
            self._servers[project_name] = (server, thread, port)

            logger.info("[PreviewServer] Proyek '%s' disajikan di %s", project_name, origin)
            return True, origin, None

    def stop_preview(self, project_name: str) -> bool:
        """Menghentikan preview server untuk sebuah proyek."""
        with self._lock:
            info = self._servers.pop(project_name, None)
            if not info:
                return False

            server, thread, port = info
            origin = f"http://127.0.0.1:{port}"
            unregister_preview_origin(origin)

            try:
                server.shutdown()
                server.server_close()
            except Exception as e:
                logger.warning("[PreviewServer] Gagal menutup server %s: %s", origin, e)

            return True

    def stop_all(self):
        """Menghentikan seluruh server preview yang aktif."""
        with self._lock:
            for p_name in list(self._servers.keys()):
                self.stop_preview(p_name)


# Singleton
_preview_manager = PreviewManager()


def get_preview_manager() -> PreviewManager:
    return _preview_manager
