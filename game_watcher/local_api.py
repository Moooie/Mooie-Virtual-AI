"""HTTP micro-server lokal (port 8001) untuk jembatan shortcut Desktop Pet -> Game Watcher.

Menerima sinyal shortcut global (Ctrl+Alt+V/M/R/S/G/K/X) dan menyediakan endpoint
`/api/voice_status` untuk indikator privasi mikrofon serta status tidur Desktop Pet.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
from typing import Any, Callable, Dict, Optional, Tuple

MAX_JSON_BODY_BYTES = 64 * 1024  # 64 KB
_MAX_DRAIN_BYTES = 256 * 1024    # Batas drain body pada 413 agar Windows tidak mengirim TCP RST
LOCAL_API_SOCKET_TIMEOUT = 5.0

_LOCAL_HOSTNAMES = {"127.0.0.1", "localhost", "::1"}
_DISALLOWED_SIMPLE_CSRF_CT = (
    "text/plain",
    "application/x-www-form-urlencoded",
    "multipart/form-data",
)


def _get_allowed_cors_origins() -> set:
    try:
        from modules.config import PORT as _server_port
    except Exception:
        _server_port = 8000
    return {
        "http://tauri.localhost",
        "https://tauri.localhost",
        "tauri://localhost",
        f"http://localhost:{_server_port}",
        f"http://127.0.0.1:{_server_port}",
    }


def _extract_host_hostname(host_val: str) -> Optional[str]:
    h = (host_val or "").strip().lower()
    if not h or any(c in h for c in (" ", "\t", "/", "\\", "@", "?", "#", "\r", "\n")):
        return None
    if h.startswith("["):
        end = h.find("]")
        if end == -1:
            return None
        host_part = h[1:end]
        rest = h[end + 1:]
        if rest:
            if not rest.startswith(":") or not rest[1:].isdigit():
                return None
        return host_part
    if h == "::1":
        return "::1"
    if h.count(":") > 1:
        return None
    if ":" in h:
        host_part, port_part = h.rsplit(":", 1)
        if not port_part.isdigit():
            return None
        return host_part
    return h


class _LocalThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _emit_cors_headers(handler) -> None:
    """Kirim header CORS allowlist + Vary: Origin (aman dipanggil dari FakeHandler unbound)."""
    matched_origin = getattr(handler, "_matched_cors_origin", None)
    if matched_origin:
        handler.send_header("Access-Control-Allow-Origin", matched_origin)
    handler.send_header("Vary", "Origin")


def build_local_api_handler(
    action_resolvers: Dict[str, Callable[[], Callable[[], Any]]],
    voice_status_provider: Callable[[], Dict[str, bool]],
    json_get_handlers: Optional[Dict[str, Callable[[], Tuple[int, Dict[str, Any]]]]] = None,
    json_post_handlers: Optional[Dict[str, Callable[[Dict[str, Any]], Tuple[int, Dict[str, Any]]]]] = None,
):
    """Membuat kelas BaseHTTPRequestHandler yang terikat pada callback Game Watcher."""
    get_handlers = dict(json_get_handlers or {})
    post_handlers = dict(json_post_handlers or {})

    class GameWatcherLocalHandler(BaseHTTPRequestHandler):
        timeout = LOCAL_API_SOCKET_TIMEOUT

        def _get_header(self, name: str) -> Optional[str]:
            headers = getattr(self, "headers", None)
            if headers is None:
                return None
            if hasattr(headers, "items"):
                target = name.lower()
                for k, v in headers.items():
                    if str(k).lower() == target:
                        return str(v)
            elif hasattr(headers, "get"):
                val = headers.get(name)
                return str(val) if val is not None else None
            return None

        def _validate_local_security(self) -> Tuple[bool, Optional[str]]:
            """Validasi Host (anti DNS rebinding), Origin allowlist, dan Sec-Fetch-Site."""
            headers = getattr(self, "headers", None)
            if headers is None:
                return True, None

            host_val = self._get_header("Host")
            if host_val is not None:
                hostname = _extract_host_hostname(host_val)
                if hostname not in _LOCAL_HOSTNAMES:
                    return False, None

            allowed_origins = _get_allowed_cors_origins()
            origin_val = self._get_header("Origin")
            matched_origin: Optional[str] = None
            if origin_val is not None:
                origin_clean = origin_val.strip()
                if origin_clean.lower() not in allowed_origins:
                    return False, None
                matched_origin = origin_clean

            sfs_val = self._get_header("Sec-Fetch-Site")
            if sfs_val is not None:
                sfs = sfs_val.strip().lower()
                if sfs == "cross-site" or sfs not in {"same-origin", "same-site", "none"}:
                    # Izinkan cross-site HANYA jika Origin benar-benar berasal dari allowlist Tauri/lokal
                    if matched_origin is None:
                        return False, None

            return True, matched_origin

        def _send_forbidden(self, message: str = "Forbidden") -> None:
            self._send_json({"ok": False, "error": message}, status=403)

        def do_OPTIONS(self):
            allowed, matched_origin = self._validate_local_security()
            self._matched_cors_origin = matched_origin
            if not allowed:
                self._send_forbidden("Origin or Host not allowed")
                return
            try:
                self.send_response(204)
                _emit_cors_headers(self)
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Content-Length", "0")
                self.end_headers()
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass

        def do_GET(self):
            allowed, matched_origin = self._validate_local_security()
            self._matched_cors_origin = matched_origin
            if not allowed:
                self._send_forbidden("Origin, Host, or Sec-Fetch-Site not allowed")
                return

            path = (self.path or "").split("?", 1)[0]
            if path in action_resolvers:
                target_fn = action_resolvers[path]()
                threading.Thread(target=target_fn, daemon=True).start()
                self._send_ok()
            elif path == "/api/health":
                self._send_ok()
            elif path == "/api/voice_status":
                self._send_json(voice_status_provider())
            elif path in get_handlers:
                try:
                    status, payload = get_handlers[path]()
                    self._send_json(payload, status=status)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=500)
            else:
                self._send_not_found()

        def do_POST(self):
            allowed, matched_origin = self._validate_local_security()
            self._matched_cors_origin = matched_origin
            if not allowed:
                self._send_forbidden("Origin, Host, or Sec-Fetch-Site not allowed")
                return

            path = (self.path or "").split("?", 1)[0]
            if path in post_handlers:
                raw_len = self._get_header("Content-Length") or "0"
                try:
                    content_length = int(str(raw_len).strip())
                    if content_length < 0:
                        raise ValueError("negative")
                except (TypeError, ValueError):
                    self._send_json({"ok": False, "error": "Invalid Content-Length"}, status=400)
                    return

                if content_length > 0:
                    ct = (self._get_header("Content-Type") or "").strip().lower()
                    if ct and any(ct.startswith(prefix) for prefix in _DISALLOWED_SIMPLE_CSRF_CT):
                        self._drain_excess_body(content_length)
                        self._send_json(
                            {"ok": False, "error": "Unsupported Content-Type: use application/json"},
                            status=415,
                        )
                        return

                if content_length > MAX_JSON_BODY_BYTES:
                    self._drain_excess_body(content_length)
                    self.close_connection = True
                    self._send_json(
                        {"ok": False, "error": "Payload too large (max 64 KB)"},
                        status=413,
                        close_connection=True,
                    )
                    conn = getattr(self, "connection", None)
                    if conn is not None and hasattr(conn, "shutdown"):
                        try:
                            conn.shutdown(socket.SHUT_WR)
                        except OSError:
                            pass
                    return

                if content_length == 0:
                    body_data: Dict[str, Any] = {}
                else:
                    raw_body = self.rfile.read(content_length)
                    if len(raw_body) > MAX_JSON_BODY_BYTES:
                        self._send_json({"ok": False, "error": "Payload too large (max 64 KB)"}, status=413)
                        return
                    if not raw_body.strip():
                        body_data = {}
                    else:
                        try:
                            parsed = json.loads(raw_body.decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            self._send_json({"ok": False, "error": "Invalid JSON body"}, status=400)
                            return
                        if not isinstance(parsed, dict):
                            self._send_json({"ok": False, "error": "JSON body must be an object"}, status=400)
                            return
                        body_data = parsed

                try:
                    status, payload = post_handlers[path](body_data)
                    self._send_json(payload, status=status)
                except Exception as exc:
                    self._send_json({"ok": False, "error": str(exc)}, status=500)
                return

            self.do_GET()

        def _send_ok(self):
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                _emit_cors_headers(self)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"OK")
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass

        def _drain_excess_body(self, content_length: int) -> None:
            """Kuras sisa body terbatas sebelum mengirim 413 agar Winsock tidak mereset TCP."""
            rfile = getattr(self, "rfile", None)
            if rfile is None or content_length <= 0:
                return
            conn = getattr(self, "connection", None)
            prev_timeout = None
            if conn is not None and hasattr(conn, "gettimeout") and hasattr(conn, "settimeout"):
                try:
                    prev_timeout = conn.gettimeout()
                    conn.settimeout(0.5)
                except OSError:
                    conn = None
            remaining = min(content_length, _MAX_DRAIN_BYTES)
            try:
                while remaining > 0:
                    chunk = rfile.read(min(remaining, 8192))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            except (OSError, ValueError):
                pass
            finally:
                if conn is not None:
                    try:
                        conn.settimeout(prev_timeout)
                    except OSError:
                        pass

        def _send_json(self, payload: Dict[str, Any], status: int = 200, close_connection: bool = False):
            try:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                _emit_cors_headers(self)
                if close_connection:
                    self.send_header("Connection", "close")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                if hasattr(self.wfile, "flush"):
                    self.wfile.flush()
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass

        def _send_not_found(self):
            try:
                self.send_response(404)
                _emit_cors_headers(self)
                self.send_header("Content-Length", "0")
                self.end_headers()
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                pass

        def log_message(self, format, *args):
            pass

    return GameWatcherLocalHandler


def serve_local_api(port: int, handler_cls) -> None:
    """Menjalankan HTTP micro-server lokal multithreaded pada 127.0.0.1:<port>."""
    try:
        server = _LocalThreadingHTTPServer(("127.0.0.1", port), handler_cls)
        server.timeout = LOCAL_API_SOCKET_TIMEOUT
        server.serve_forever()
    except Exception as exc:
        print(f"[Warning] Gagal menjalankan local shortcut server di port {port}: {exc}")
