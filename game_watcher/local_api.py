"""HTTP micro-server lokal (port 8001) untuk jembatan shortcut Desktop Pet -> Game Watcher.

Menerima sinyal shortcut global (Ctrl+Alt+V/M/R/S/G/K/X) dan menyediakan endpoint
`/api/voice_status` untuk indikator privasi mikrofon serta status tidur Desktop Pet.
"""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading
from typing import Any, Callable, Dict


def build_local_api_handler(
    action_resolvers: Dict[str, Callable[[], Callable[[], Any]]],
    voice_status_provider: Callable[[], Dict[str, bool]],
):
    """Membuat kelas BaseHTTPRequestHandler yang terikat pada callback Game Watcher."""

    class GameWatcherLocalHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in action_resolvers:
                target_fn = action_resolvers[self.path]()
                threading.Thread(target=target_fn, daemon=True).start()
                self._send_ok()
            elif self.path == "/api/health":
                self._send_ok()
            elif self.path == "/api/voice_status":
                self._send_json(voice_status_provider())
            else:
                self._send_not_found()

        def do_POST(self):
            self.do_GET()

        def _send_ok(self):
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"OK")
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass

        def _send_json(self, payload: Dict[str, Any]):
            try:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass

        def _send_not_found(self):
            try:
                self.send_response(404)
                self.send_header("Content-Length", "0")
                self.end_headers()
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass

        def log_message(self, format, *args):
            pass

    return GameWatcherLocalHandler


def serve_local_api(port: int, handler_cls) -> None:
    """Menjalankan HTTP micro-server lokal pada 127.0.0.1:<port>."""
    try:
        server = HTTPServer(("127.0.0.1", port), handler_cls)
        server.serve_forever()
    except Exception as exc:
        print(f"[Warning] Gagal menjalankan local shortcut server di port {port}: {exc}")
