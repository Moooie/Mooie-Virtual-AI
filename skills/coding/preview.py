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
from typing import Dict, Optional, Tuple

from skills.browser.privacy import register_preview_origin, unregister_preview_origin

logger = logging.getLogger("PreviewServer")


class JailedHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    """Handler HTTP statis yang dikunci ke satu direktori proyek."""

    def __init__(self, *args, directory: str = "", **kwargs):
        self._project_dir = os.path.abspath(directory)
        super().__init__(*args, directory=self._project_dir, **kwargs)

    def log_message(self, format: str, *args):
        # Meredam logging stdout agar tidak mencemari konsol
        pass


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

    def start_preview(self, project_name: str, directory: str) -> Tuple[bool, str, Optional[str]]:
        """Memulai HTTP server lokal untuk sebuah proyek web."""
        with self._lock:
            # Hentikan server lama untuk proyek ini jika ada
            self.stop_preview(project_name)

            if not os.path.isdir(directory):
                return False, f"Direktori proyek tidak ditemukan: {directory}", None

            port = self._find_free_port()
            handler = functools.partial(JailedHTTPRequestHandler, directory=directory)

            try:
                server = http.server.HTTPServer(("127.0.0.1", port), handler)
            except Exception as e:
                return False, f"Gagal mengikat port loopback {port}: {e}", None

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
