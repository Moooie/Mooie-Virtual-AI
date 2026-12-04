"""Sandboxed Process Runner untuk Mooie Coding Agent.

Menjalankan perintah validasi, build, dan test dengan batasan ketat:
1. Typed command list (shell=False).
2. Clean environment (scrub API key Mooie, redirect cache ke Drive D).
3. Process tree kill via Taskkill / Job Object.
4. Hard timeout, output cap (200 KB), dan sensor kredensial.
5. Network offline secara default untuk test/run.
6. Validator internal HTML & CSS berbasis standard library.
"""
import ctypes
import html.parser
import logging
import os
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from modules.config import (
    CODING_MAX_OUTPUT_BYTES,
    CODING_TIMEOUT_BUILD,
    CODING_TIMEOUT_TEST,
    CODING_TIMEOUT_RUN,
    PIP_CACHE_DIR,
    NPM_CONFIG_CACHE,
    CARGO_HOME,
    RUSTUP_HOME,
    NUGET_PACKAGES,
    COMPOSER_CACHE_DIR,
)

logger = logging.getLogger("SandboxRunner")

# Kunci environment yang DILARANG keras bocor ke proses kode yang dihasilkan
BLOCKED_ENV_PREFIXES = (
    "OPENAI_", "GROQ_", "FISH_", "MOOIE_", "NINEROUTER_", "DISCORD_",
    "AWS_", "AZURE_", "GCP_", "GOOGLE_", "ANTHROPIC_", "GEMINI_",
    "GITHUB_", "GITLAB_", "TELEGRAM_", "SLACK_", "STRIPE_",
    "CLOUDFLARE_", "CF_", "TWILIO_", "SENDGRID_", "HF_", "HUGGINGFACE_",
)
BLOCKED_ENV_EXACT = {
    "OPENAI_API_KEY", "GROQ_API_KEY", "FISH_API_KEY", "NINEROUTER_API_KEY",
    "DISCORD_BOT_TOKEN", "GITHUB_TOKEN", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
    "DATABASE_URL", "USER_NAME", "USER_FILTER_NAMES",
    "YOUTUBE_LIVE_URL", "BROWSER_EXECUTABLE",
}
BLOCKED_ENV_SUBSTRINGS = (
    "API_KEY", "APIKEY", "SECRET", "TOKEN",
    "PASSWORD", "PASSWD", "PRIVATE_KEY", "CREDENTIAL",
    "AUTH", "COOKIE", "SESSION", "DATABASE_URL",
    "CONNECTION_STRING", "BEARER", "WEBHOOK",
)

# Minimal safe allowlist environment sistem yang diperlukan toolchain Windows/CLI
SAFE_ENV_ALLOWLIST = {
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC",
    "TEMP", "TMP", "OS", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE",
    "PROCESSOR_IDENTIFIER", "PROCESSOR_LEVEL", "PROCESSOR_REVISION",
    "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432",
    "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)", "COMMONPROGRAMW6432",
    "PROGRAMDATA", "LOCALAPPDATA", "APPDATA", "USERPROFILE",
    "HOMEDRIVE", "HOMEPATH", "HOME",
    "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TERM", "COLORTERM",
    "PYTHONIOENCODING", "PYTHONUTF8", "VIRTUAL_ENV",
    "DOTNET_ROOT", "MSYS",
}


def is_blocked_env_key(key: str) -> bool:
    """Memeriksa apakah nama variabel environment sensitif dan wajib diblokir."""
    k_upper = (key or "").strip().upper()
    if not k_upper:
        return True
    if any(k_upper.startswith(p) for p in BLOCKED_ENV_PREFIXES):
        return True
    if k_upper in BLOCKED_ENV_EXACT:
        return True
    if any(sub in k_upper for sub in BLOCKED_ENV_SUBSTRINGS):
        return True
    return False


def is_running_as_admin() -> bool:
    """Memeriksa apakah proses berjalan dengan hak akses Administrator."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def get_clean_env(extra_env: Optional[Dict[str, str]] = None, allow_network: bool = False) -> Dict[str, str]:
    """Membangun dictionary environment minimal yang steril dari kredensial & rahasia host."""
    clean: Dict[str, str] = {}

    # Salin HANYA variabel sistem dari minimal safe allowlist dan lulus filter blokir
    for k, v in os.environ.items():
        k_upper = k.upper()
        if k_upper not in SAFE_ENV_ALLOWLIST:
            continue
        if is_blocked_env_key(k):
            continue
        clean[k] = v

    # Terapkan extra_env melalui filter blocklist rahasia yang sama ketatnya
    if extra_env:
        for k, v in extra_env.items():
            if not is_blocked_env_key(k):
                clean[k] = str(v)

    # Pusatkan seluruh cache toolchain ke Drive D
    clean["PIP_CACHE_DIR"] = PIP_CACHE_DIR
    clean["NPM_CONFIG_CACHE"] = NPM_CONFIG_CACHE
    clean["CARGO_HOME"] = CARGO_HOME
    clean["RUSTUP_HOME"] = RUSTUP_HOME
    clean["NUGET_PACKAGES"] = NUGET_PACKAGES
    clean["COMPOSER_CACHE_DIR"] = COMPOSER_CACHE_DIR

    # Cegah Python membuat bytecode di luar workspace
    clean["PYTHONDONTWRITEBYTECODE"] = "1"

    # Default offline: blokir koneksi outbound bila network dilarang (tidak bisa ditimpa extra_env)
    if not allow_network:
        clean.pop("NO_PROXY", None)
        clean.pop("no_proxy", None)
        clean["HTTP_PROXY"] = "http://127.0.0.1:0"
        clean["HTTPS_PROXY"] = "http://127.0.0.1:0"
        clean["ALL_PROXY"] = "http://127.0.0.1:0"
        clean["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
        clean["NPM_CONFIG_AUDIT"] = "false"

    return clean


def kill_process_tree(pid: int):
    """Membunuh seluruh pohon proses (process tree) di Windows untuk mencegah orphan."""
    if not pid or pid <= 0:
        return
    try:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=5,
        )
    except Exception as e:
        logger.debug("[SandboxRunner] Gagal taskkill tree PID %s: %s", pid, e)


class HTMLSyntaxValidator(html.parser.HTMLParser):
    """Validator sintaks HTML berbasis standard library tanpa dependensi eksternal."""

    SELF_CLOSING = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr", "!doctype"
    }

    def __init__(self):
        super().__init__()
        self.stack: List[Tuple[str, int]] = []
        self.errors: List[str] = []

    def handle_starttag(self, tag: str, attrs: list):
        tag_lower = tag.lower()
        if tag_lower not in self.SELF_CLOSING:
            self.stack.append((tag_lower, self.getpos()[0]))

    def handle_endtag(self, tag: str):
        tag_lower = tag.lower()
        if tag_lower in self.SELF_CLOSING:
            return
        if not self.stack:
            self.errors.append(f"Baris {self.getpos()[0]}: Tag penutup </{tag}> tanpa tag pembuka.")
            return
        expected_tag, line = self.stack.pop()
        if expected_tag != tag_lower:
            self.errors.append(
                f"Baris {self.getpos()[0]}: Tag penutup </{tag}> tidak cocok dengan tag pembuka <{expected_tag}> pada baris {line}."
            )


def validate_html_content(content: str) -> Tuple[bool, str]:
    """Memeriksa kepatuhan struktur HTML dasar."""
    parser = HTMLSyntaxValidator()
    try:
        parser.feed(content)
        parser.close()
        if parser.errors:
            return False, "\n".join(parser.errors[:5])
        if parser.stack:
            unclosed = ", ".join(f"<{t}> (baris {l})" for t, l in parser.stack[-3:])
            return False, f"Tag HTML tidak ditutup dengan benar: {unclosed}"
        return True, "Validasi HTML berhasil."
    except Exception as e:
        return False, f"Error parsing HTML: {e}"


def validate_css_content(content: str) -> Tuple[bool, str]:
    """Memeriksa keseimbangan kurung kurawal dan sintaks dasar CSS."""
    # Hapus komentar CSS
    clean = re.sub(r"/\*.*?\*/", "", content, flags=re.DOTALL)
    brace_balance = 0
    paren_balance = 0
    bracket_balance = 0

    lines = clean.splitlines()
    for idx, line in enumerate(lines, start=1):
        for ch in line:
            if ch == "{":
                brace_balance += 1
            elif ch == "}":
                brace_balance -= 1
                if brace_balance < 0:
                    return False, f"Baris {idx}: Kurung kurawal tutup '}}' berlebih."
            elif ch == "(":
                paren_balance += 1
            elif ch == ")":
                paren_balance -= 1
                if paren_balance < 0:
                    return False, f"Baris {idx}: Kurung tutup ')' berlebih."
            elif ch == "[":
                bracket_balance += 1
            elif ch == "]":
                bracket_balance -= 1
                if bracket_balance < 0:
                    return False, f"Baris {idx}: Kurung siku ']' berlebih."

    if brace_balance != 0:
        return False, f"Kurung kurawal CSS tidak seimbang (sisa {brace_balance} belum ditutup)."
    if paren_balance != 0:
        return False, f"Kurung lengkung CSS tidak seimbang (sisa {paren_balance} belum ditutup)."
    if bracket_balance != 0:
        return False, f"Kurung siku CSS tidak seimbang (sisa {bracket_balance} belum ditutup)."

    return True, "Validasi CSS berhasil."


class SandboxRunner:
    """Eksekutor perintah terkendali dengan isolasi environment dan batas waktu."""

    def __init__(self, workspace_path: str):
        self.workspace_path = os.path.abspath(workspace_path)
        self.output_cap = CODING_MAX_OUTPUT_BYTES

    def run_command(
        self,
        cmd: List[str],
        timeout: int = CODING_TIMEOUT_BUILD,
        allow_network: bool = False,
        extra_env: Optional[Dict[str, str]] = None,
        confirmation_token: Optional[str] = None,
        allow_destructive: bool = False,
        allow_admin: bool = False,
    ) -> Dict[str, Any]:
        """Mengeksekusi perintah list ber-tipe dengan shell=False di dalam direktori workspace."""
        if not cmd or not isinstance(cmd, list):
            return {
                "success": False,
                "exit_code": -1,
                "stdout": "",
                "stderr": "Format perintah harus berupa list argument (bukan raw shell string).",
                "timed_out": False,
                "duration_sec": 0.0,
            }

        # Gerbang izin: aksi yang tidak bisa dibatalkan perlu keputusan eksplisit.
        if not allow_destructive:
            from modules.permissions import get_permission_gate
            verdict = get_permission_gate().evaluate(cmd, token=confirmation_token)
            if not verdict["allowed"]:
                return {
                    "success": False,
                    "exit_code": -1,
                    "stdout": "",
                    "stderr": (
                        f"Perintah berisiko ({verdict['reason']}) butuh konfirmasi. "
                        f"Setujui token {verdict['token']} lalu jalankan ulang perintah yang sama."
                    ),
                    "timed_out": False,
                    "duration_sec": 0.0,
                    "requires_confirmation": True,
                    "confirmation_token": verdict["token"],
                }

        # Tolak eksekusi kode tidak tepercaya saat proses berjalan sebagai Administrator
        if is_running_as_admin() and not allow_admin:
            logger.error("[SandboxRunner] Eksekusi ditolak: proses berjalan sebagai Administrator.")
            return {
                "success": False,
                "exit_code": -1,
                "stdout": "",
                "stderr": "Eksekusi sandbox ditolak saat proses berjalan dengan hak Administrator.",
                "timed_out": False,
                "duration_sec": 0.0,
            }

        env = get_clean_env(extra_env=extra_env, allow_network=allow_network)
        t0 = time.time()
        proc = None
        timed_out = False
        stdout_bytes = b""
        stderr_bytes = b""
        exit_code = -1

        try:
            # shell=False MUTLAK demi keamanan injeksi argumen shell
            proc = subprocess.Popen(
                cmd,
                cwd=self.workspace_path,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                shell=False,
            )

            try:
                stdout_bytes, stderr_bytes = proc.communicate(timeout=timeout)
                exit_code = proc.returncode
            except subprocess.TimeoutExpired:
                timed_out = True
                kill_process_tree(proc.pid)
                stdout_bytes, stderr_bytes = proc.communicate()
                exit_code = -999

        except FileNotFoundError as e:
            return {
                "success": False,
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Toolchain/executable tidak ditemukan pada sistem: {cmd[0]} ({e})",
                "timed_out": False,
                "duration_sec": round(time.time() - t0, 2),
            }
        except Exception as e:
            return {
                "success": False,
                "exit_code": -1,
                "stdout": "",
                "stderr": f"Kegagalan eksekusi proses sandbox: {e}",
                "timed_out": False,
                "duration_sec": round(time.time() - t0, 2),
            }
        finally:
            if proc and proc.poll() is None:
                kill_process_tree(proc.pid)

        dur = round(time.time() - t0, 2)

        # Potong output jika melebihi batas (200 KB)
        if len(stdout_bytes) > self.output_cap:
            stdout_bytes = stdout_bytes[:self.output_cap] + b"\n... [STDOUT TRUNCATED]"
        if len(stderr_bytes) > self.output_cap:
            stderr_bytes = stderr_bytes[:self.output_cap] + b"\n... [STDERR TRUNCATED]"

        stdout_str = stdout_bytes.decode("utf-8", errors="replace")
        stderr_str = stderr_bytes.decode("utf-8", errors="replace")

        return {
            "success": (exit_code == 0) and not timed_out,
            "exit_code": exit_code,
            "stdout": stdout_str,
            "stderr": stderr_str,
            "timed_out": timed_out,
            "duration_sec": dur,
        }
