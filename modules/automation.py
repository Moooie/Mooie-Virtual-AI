"""Otomatisasi Sistem & Aplikasi Lokal (Notepad, Word, VS Code, Browser, Tools).

Mendukung eksekusi perintah instan (kalkulator, cmd, youtube, google)
serta permintaan komposit (misal: analisis perjalanan Jakarta lalu susun ke notepad/word).
"""
import datetime
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from typing import Optional, Tuple, Dict, Any

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

from modules.db import STORAGE_SUBDIRS


def _safe_open_file(filepath: str):
    """Membuka file di desktop lokal jika didukung OS (Windows/Mac/Linux GUI)."""
    if hasattr(os, "startfile"):
        try:
            os.startfile(filepath)
            return
        except Exception as e:
            print(f"os.startfile error: {e}")
    # Jika di server headless / cloud (seperti Render.com), lewati tanpa error


def _resolve_document_output_path(filename: str) -> str:
    """Simpan berkas dokumen relatif di bawah storage/documents/ (bukan root proyek)."""
    if os.path.isabs(filename):
        return os.path.abspath(filename)
    base_docs = STORAGE_SUBDIRS.get("documents", os.path.join("storage", "documents"))
    os.makedirs(base_docs, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9_\.\-]", "_", os.path.basename(filename)) or "dokumen_mooie.txt"
    return os.path.abspath(os.path.join(base_docs, safe_name))


def _resolve_code_output_path(filename: str) -> str:
    """Simpan berkas kode relatif di bawah storage/code/ (bukan root proyek)."""
    if os.path.isabs(filename):
        return os.path.abspath(filename)
    base_code = STORAGE_SUBDIRS.get("code", os.path.join("storage", "code"))
    os.makedirs(base_code, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9_\.\-]", "_", os.path.basename(filename)) or "script_waifu.py"
    return os.path.abspath(os.path.join(base_code, safe_name))


def _find_vscode_executable() -> Optional[str]:
    """Cari binary VS Code secara eksplisit tanpa shell=True."""
    return shutil.which("code.cmd") or shutil.which("code") or shutil.which("code.exe")


def save_and_open_notepad(filename: str, content: str) -> str:
    """Menyimpan file .txt ke storage/documents/ dan membukanya jika ada antarmuka desktop."""
    filepath = _resolve_document_output_path(filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    try:
        subprocess.Popen(["notepad.exe", filepath], shell=False)
    except Exception:
        _safe_open_file(filepath)
    return filepath


def save_and_open_word(filename: str, content: str) -> str:
    """Menyimpan file .docx ke storage/documents/ dan membukanya jika ada antarmuka desktop."""
    doc = Document()
    paragraphs = content.split("\n\n")
    for p in paragraphs:
        p_clean = p.strip()
        if p_clean:
            doc.add_paragraph(p_clean)

    filepath = _resolve_document_output_path(filename)
    doc.save(filepath)
    _safe_open_file(filepath)
    return filepath


def save_and_open_vscode(filename: str, code_content: str) -> str:
    """Menyimpan file kodingan dan membukanya langsung di VS Code tanpa shell=True."""
    filepath = _resolve_code_output_path(filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(code_content)
    try:
        code_exe = _find_vscode_executable()
        if code_exe:
            subprocess.Popen([code_exe, filepath], shell=False)
        else:
            _safe_open_file(filepath)
    except Exception:
        _safe_open_file(filepath)
    return filepath


def open_folder_in_vscode(folder_path: str) -> bool:
    """Membuka folder direktori proyek di editor VS Code tanpa shell=True."""
    abs_dir = os.path.abspath(folder_path)
    if not os.path.isdir(abs_dir):
        return False
    try:
        code_exe = _find_vscode_executable()
        if not code_exe:
            return False
        subprocess.Popen([code_exe, abs_dir], shell=False)
        return True
    except Exception:
        return False


# Daftar kata sambung/filler yang diabaikan saat membuat slug nama proyek
_CODING_STOP_WORDS = {
    "di", "ke", "dari", "untuk", "buat", "folder", "testing", "test",
    "drive", "d", "c", "vscode", "vs", "code", "saya", "aku", "dan", "tolong",
    "mooie", "codingan", "kodingan", "bikin", "buatkan", "bikinkan",
}


def detect_coding_intent(text: str) -> Optional[Dict[str, Any]]:
    """Mendeteksi permintaan pembuatan kode/proyek/website/aplikasi dari bahasa alami.

    Contoh:
    - 'Mooie buatkan saya codingan website portofolio di drive D folder testing vscode'
    - 'buatkan kode python kalkulator'
    - 'bikin proyek web html css'
    """
    t = (text or "").strip()
    if not t or len(t) < 5 or t.startswith("/"):
        return None

    t_lower = t.lower()

    # 1. Deteksi kata kerja pembuatan & kata benda pemrograman
    has_make_verb = bool(re.search(
        r"\b(?:buatkan|bikinkan|bikin|buat|codingkan|kodingkan|tuliskan|create|generate|develop|bangun)\b",
        t_lower,
    ))
    has_code_noun = bool(re.search(
        r"\b(?:codingan|kodingan|kode|code|website|web|webpage|portofolio|portfolio|aplikasi|app|program|proyek|project|skrip|script|kalkulator)\b",
        t_lower,
    ))
    has_direct_code = bool(re.search(r"\b(?:ngoding|coding|koding)\b", t_lower))

    if not ((has_make_verb and has_code_noun) or has_direct_code):
        return None

    # 2. Deteksi preferensi pembukaan VS Code
    open_vscode = bool(re.search(r"\b(?:vscode|vs\s*code|visual\s*studio\s*code)\b", t_lower))

    # 3. Ekstraksi nama proyek
    project_name = "coding_project"
    m_combo = re.search(r"\b(website|web)\s+(portofolio|portfolio|landing_page|toko)\b", t_lower)
    if m_combo:
        project_name = f"{m_combo.group(1)}_{m_combo.group(2)}"
    else:
        m_noun = re.search(
            r"\b(?:website|web|aplikasi|program|proyek|project|kalkulator|portofolio|portfolio)\b(?:\s+([a-zA-Z0-9_\-]+))?",
            t_lower,
        )
        if m_noun:
            base_word = m_noun.group(0).split()[0]
            extra_word = m_noun.group(1) if m_noun.group(1) and m_noun.group(1).lower() not in _CODING_STOP_WORDS else ""
            project_name = f"{base_word}_{extra_word}".strip("_") if extra_word else base_word

    # 4. Deteksi bahasa yang diminta secara eksplisit
    language = None
    lang_map = {
        "python": "python", "py": "python",
        "javascript": "javascript", "js": "javascript",
        "typescript": "typescript", "ts": "typescript",
        "html": "html", "css": "css",
        "c++": "cpp", "cpp": "cpp",
        "c#": "csharp", "csharp": "csharp",
        "rust": "rust", "rs": "rust",
        "php": "php",
    }
    for kw, l_id in lang_map.items():
        if re.search(rf"\b{re.escape(kw)}\b", t_lower):
            language = l_id
            break

    # Jika website/portofolio dan bahasa belum diset, default ke html
    if not language and any(k in t_lower for k in ["website", "web", "portofolio", "portfolio", "landing page"]):
        language = "html"

    return {
        "prompt": t,
        "project_name": project_name,
        "open_vscode": open_vscode,
        "language": language,
    }


def execute_system_command(command_type: str, query: str = "") -> str:
    """Menjalankan perintah sistem: kalkulator, CMD, YouTube, Google."""
    cmd = command_type.lower()

    if "kalkulator" in cmd or "calculator" in cmd:
        subprocess.Popen(["calc.exe"])
        return "Aku sudah bukakan Kalkulator untukmu~!"

    elif "cmd" in cmd or "terminal" in cmd:
        creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        subprocess.Popen(["cmd.exe"], shell=False, creationflags=creationflags)
        return "Command Prompt sudah aku buka ya!"

    elif "youtube" in cmd:
        if query:
            url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}"
            open_url_in_default_browser(url)
            return f"Aku sudah bukakan YouTube dan mencarikan '{query}'!"
        else:
            open_url_in_default_browser("https://www.youtube.com")
            return "YouTube sudah terbuka!"

    elif "google" in cmd or "search" in cmd:
        if query:
            url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}"
            open_url_in_default_browser(url)
            return f"Aku sudah cari tahu tentang '{query}' di Google ya~"
        else:
            open_url_in_default_browser("https://www.google.com")
            return "Google Browser sudah terbuka!"


# -------------------------------------------------------------
# DETEKSI & PEMBUKAAN WEBSITE (Brave / Browser Default)
# -------------------------------------------------------------
BRAVE_CANDIDATES = [
    r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
    r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
]

WEB_SITE_ALIASES = {
    "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
    "facebook": "https://www.facebook.com",
    "instagram": "https://www.instagram.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "github": "https://github.com",
    "wikipedia": "https://www.wikipedia.org",
    "chatgpt": "https://chatgpt.com",
    "gemini": "https://gemini.google.com",
    "gmail": "https://mail.google.com",
    "maps": "https://maps.google.com",
    "drive": "https://drive.google.com",
    "reddit": "https://www.reddit.com",
    "stackoverflow": "https://stackoverflow.com",
    "tokopedia": "https://www.tokopedia.com",
    "shopee": "https://shopee.co.id",
    "bukalapak": "https://www.bukalapak.com",
    "blibli": "https://www.blibli.com",
    "detik": "https://www.detik.com",
    "kompas": "https://www.kompas.com",
}

_DOMAIN_RE = re.compile(
    r"^(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}(?::\d{1,5})?(?:[/?#][^\s]*)?$"
)
_URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_OPEN_VERB_RE = re.compile(r"\b(?:buka(?:kan)?|open|jalankan)\b", re.IGNORECASE)
_WEB_NOUN_RE = re.compile(
    r"^(?:website|situs(?:\s+web)?|web|halaman|laman|link|url|tautan)\s+",
    re.IGNORECASE,
)
_SEARCH_WORD_RE = re.compile(r"\b(?:cari|carikan|search|telusuri|googling)\b", re.IGNORECASE)


def find_brave_executable() -> Optional[str]:
    """Mencari executable Brave di lokasi instalasi umum Windows."""
    candidates = [os.environ.get("BROWSER_EXECUTABLE", "").strip(), *BRAVE_CANDIDATES]
    for path in candidates:
        if path and os.path.isfile(path):
            return os.path.abspath(path)
    found = shutil.which("brave") or shutil.which("brave.exe")
    return os.path.abspath(found) if found else None


def open_url_in_default_browser(url: str, prefer_brave: bool = True) -> str:
    """Membuka URL di Brave (jika ada) atau browser default, dengan validasi privasi."""
    from skills.browser.privacy import is_domain_forbidden

    target = (url or "").strip()
    if not target:
        return "Tautan website tidak valid."

    if not target.lower().startswith(("http://", "https://")):
        target = f"https://{target}"

    forbidden, reason = is_domain_forbidden(target)
    if forbidden:
        return f"Maaf, aku tidak bisa membuka tautan itu: {reason}"

    host = urllib.parse.urlparse(target).hostname or target

    if prefer_brave:
        brave = find_brave_executable()
        if brave:
            try:
                subprocess.Popen(
                    [brave, target],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                )
                return f"Website {host} sudah aku buka di Brave ya!"
            except Exception:
                pass

    try:
        if webbrowser.open(target):
            return f"Website {host} sudah aku buka di browser default ya!"
    except Exception:
        pass

    return f"Gagal membuka website {host}. Coba periksa browser yang terpasang ya."


def detect_web_open_request(text: str) -> Optional[str]:
    """Mendeteksi perintah membuka website dan mengembalikan URL yang dinormalisasi.

    Contoh yang dikenali:
    - "buka website google" -> https://www.google.com
    - "buka situs github.com" -> https://github.com
    - "open https://example.com" -> https://example.com
    - "buka brave di wikipedia" (bukan perintah web) -> None
    """
    t = (text or "").strip()
    if not t:
        return None

    # 1. URL eksplisit: hanya jika ada kata buka, atau pesan memang hanya URL
    url_match = _URL_IN_TEXT_RE.search(t)
    if url_match:
        explicit = url_match.group(0).rstrip(".,!?)\"'")
        if _OPEN_VERB_RE.search(t) or t.strip().lower() == explicit.lower():
            return explicit

    # 2. Harus ada kata kerja membuka
    if not _OPEN_VERB_RE.search(t):
        return None

    match = re.search(r"\b(?:buka(?:kan)?|open|jalankan)\b\s+(.+)", t, re.IGNORECASE)
    if not match:
        return None

    target = match.group(1).strip()
    target = _WEB_NOUN_RE.sub("", target).strip()
    target = re.sub(
        r"\s+(?:ya|dong|please|sekarang|untukku|buat aku)$", "", target, flags=re.IGNORECASE
    ).strip(" .,!?\"'")

    if not target:
        return None

    # Jangan berebut dengan perintah pencarian ("buka google cari resep")
    if _SEARCH_WORD_RE.search(target):
        return None

    # Bersihkan keterangan browser di belakang target
    target = re.sub(
        r"\s+(?:di|pakai|pake|dengan|lewat)\s+(?:browser|brave|chrome|edge|firefox|playwright).*$",
        "",
        target,
        flags=re.IGNORECASE,
    ).strip()

    words = target.split()
    if not words:
        return None

    # Alias situs populer (hanya bila target diawali alias dan tidak terlalu panjang)
    first = words[0].lower().strip(".,!?")
    if first in WEB_SITE_ALIASES and len(words) <= 3:
        return WEB_SITE_ALIASES[first]

    # Domain polos atau domain dengan path
    for token in words:
        candidate = token.strip(".,!?\"'")
        if _DOMAIN_RE.match(candidate):
            return f"https://{candidate}"

    return None

# -------------------------------------------------------------
# FUNGSI KONTROL SISTEM WINDOWS (TOOL CALLING TERKONTROL)
# -------------------------------------------------------------
WORDS_TO_NUM = {
    "nol": 0, "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5,
    "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9, "sepuluh": 10,
    "sebelas": 11, "dua belas": 12, "tiga belas": 13, "empat belas": 14,
    "lima belas": 15, "enam belas": 16, "tujuh belas": 17, "delapan belas": 18,
    "sembilan belas": 19, "dua puluh": 20, "dua puluh lima": 25, "tiga puluh": 30,
    "empat puluh": 40, "lima puluh": 50, "enam puluh": 60, "tujuh puluh": 70,
    "tujuh puluh lima": 75, "delapan puluh": 80, "sembilan puluh": 90,
    "seratus": 100, "setengah": 50, "maksimal": 100, "mentok": 100, "pol": 100, "penuh": 100
}


def extract_volume_intent(text: str) -> Optional[dict]:
    """Mendeteksi intensitas & nilai persentase volume dari ucapan bahasa alami.
    Mendukung format angka ('20%', '50 persen', 'ke 40') maupun kata terbilang ('setengah', 'maksimal').
    Returns dict: {'action': 'up'|'down'|'set'|'mute', 'percent': int|None} atau None.
    """
    t = (text or "").lower().strip()
    if not t:
        return None

    # 1. Cek mute/unmute murni
    if any(k in t for k in ["mute", "unmute", "bisu", "senyap"]) and not any(k in t for k in ["naik", "turun", "tambah", "kurang", "keras", "kecil"]):
        return {"action": "mute", "percent": None}

    # 2. Ekstraksi angka / persentase
    parsed_num = None
    m = re.search(r"(\d+)\s*(?:%|persen)?", t)
    if m:
        parsed_num = max(0, min(100, int(m.group(1))))
    else:
        for word, val in sorted(WORDS_TO_NUM.items(), key=lambda x: -len(x[0])):
            if re.search(rf"\b{re.escape(word)}\b", t):
                parsed_num = val
                break

    is_up = any(k in t for k in ["naik", "tambah", "gede", "besar", "keras", "perbesar", "up"])
    is_down = any(k in t for k in ["turun", "kecil", "kurang", "pelan", "perkecil", "down"])
    is_set = any(k in t for k in ["set", "atur", "ubah", "ganti", "bikin", "jadikan", "menjadi", "jadi"]) or (parsed_num is not None and not is_up and not is_down)
    is_dikit = any(k in t for k in ["dikit", "sedikit"])

    if is_set and parsed_num is not None:
        return {"action": "set", "percent": parsed_num}
    elif is_up:
        pct = parsed_num if parsed_num is not None else (4 if is_dikit else 10)
        return {"action": "up", "percent": pct}
    elif is_down:
        pct = parsed_num if parsed_num is not None else (4 if is_dikit else 10)
        return {"action": "down", "percent": pct}
    elif ("volume" in t or "suara" in t) and parsed_num is not None:
        return {"action": "set", "percent": parsed_num}

    return None


def control_windows_volume(action: str = "mute", steps: int = 2, percent: Optional[int] = None) -> str:
    """Mengatur volume master Windows via virtual key code:
    - 'mute': toggle mute/unmute
    - 'set': set volume ke persentase tertentu (0-100%)
    - 'up': menaikkan volume sesuai persentase/step
    - 'down': menurunkan volume sesuai persentase/step
    """
    try:
        import ctypes
        user32 = ctypes.windll.user32
        VK_VOLUME_MUTE = 0xAD
        VK_VOLUME_DOWN = 0xAE
        VK_VOLUME_UP = 0xAF

        act = action.lower()
        if "mute" in act or "bisu" in act:
            user32.keybd_event(VK_VOLUME_MUTE, 0, 0, 0)
            user32.keybd_event(VK_VOLUME_MUTE, 0, 2, 0)
            return "Volume sudah di-mute / unmute ya!"

        elif "set" in act or "atur" in act:
            target_pct = max(0, min(100, percent if percent is not None else 50))
            # Reset ke 0% terlebih dahulu (50 kali tekan @ 2%)
            for _ in range(50):
                user32.keybd_event(VK_VOLUME_DOWN, 0, 0, 0)
                user32.keybd_event(VK_VOLUME_DOWN, 0, 2, 0)
            # Naikkan ke target persentase
            up_steps = round(target_pct / 2)
            for _ in range(up_steps):
                user32.keybd_event(VK_VOLUME_UP, 0, 0, 0)
                user32.keybd_event(VK_VOLUME_UP, 0, 2, 0)
            return f"Volume sudah diatur ke {target_pct}% ya!"

        elif "naik" in act or "tambah" in act or "up" in act or "gede" in act or "keras" in act:
            if percent is not None:
                calc_steps = max(1, min(50, round(percent / 2)))
                display_str = f"{percent}%"
            else:
                calc_steps = max(1, steps)
                display_str = f"{calc_steps * 2}%"

            for _ in range(calc_steps):
                user32.keybd_event(VK_VOLUME_UP, 0, 0, 0)
                user32.keybd_event(VK_VOLUME_UP, 0, 2, 0)
                time.sleep(0.005)
            return f"Volume sudah dinaikkan {display_str} ya!"

        elif "turun" in act or "kurang" in act or "down" in act or "kecil" in act or "pelan" in act:
            if percent is not None:
                calc_steps = max(1, min(50, round(percent / 2)))
                display_str = f"{percent}%"
            else:
                calc_steps = max(1, steps)
                display_str = f"{calc_steps * 2}%"

            for _ in range(calc_steps):
                user32.keybd_event(VK_VOLUME_DOWN, 0, 0, 0)
                user32.keybd_event(VK_VOLUME_DOWN, 0, 2, 0)
                time.sleep(0.005)
            return f"Volume sudah diturunkan {display_str} ya!"

    except Exception as e:
        return f"Gagal mengatur volume: {e}"
    return "Aksi volume tidak dikenali."


def control_windows_media(action: str = "play_pause") -> str:
    """Mengontrol pemutaran media Windows (Play/Pause, Resume, Next/Skip, Prev/Redo)."""
    try:
        import ctypes
        user32 = ctypes.windll.user32
        VK_MEDIA_NEXT_TRACK = 0xB0
        VK_MEDIA_PREV_TRACK = 0xB1
        VK_MEDIA_PLAY_PAUSE = 0xB3

        act = action.lower()
        if any(k in act for k in ["next", "skip", "berikut"]):
            code = VK_MEDIA_NEXT_TRACK
            pesan = "Lagu selanjutnya sudah diputar!"
        elif any(k in act for k in ["prev", "sebelum", "redo", "ulang", "balik"]):
            code = VK_MEDIA_PREV_TRACK
            pesan = "Lagu sebelumnya / ulang lagu sudah diputar!"
        elif any(k in act for k in ["pause", "jeda", "stop", "berhenti"]):
            code = VK_MEDIA_PLAY_PAUSE
            pesan = "Musik sudah dijeda (pause) ya!"
        elif any(k in act for k in ["resume", "lanjut", "continue", "play", "lagi"]):
            code = VK_MEDIA_PLAY_PAUSE
            pesan = "Musik dilanjutkan kembali ya! 🎵"
        else:
            code = VK_MEDIA_PLAY_PAUSE
            pesan = "Media sudah di-play / pause ya!"

        user32.keybd_event(code, 0, 0, 0)
        user32.keybd_event(code, 0, 2, 0)
        return pesan
    except Exception as e:
        return f"Gagal mengontrol media: {e}"


def extract_media_intent(text: str) -> Optional[str]:
    """Mendeteksi intensitas kontrol navigasi media (Next, Prev, Resume/Lanjutkan/Continue, Pause/Jeda).
    Returns: 'next' | 'prev' | 'resume' | 'pause' | None.
    """
    t = (text or "").lower().strip()
    if not t:
        return None

    # Bersihkan sapaan awal dan kata pelengkap
    t = re.sub(r"^(?:mooie|tolong|coba|tolong dong|dong)\s+", "", t).strip()
    t = re.sub(r"\s+(?:ya|dong|tolong|mooie|please)$", "", t).strip()

    # 1. Next / Skip
    if any(k in t for k in [
        "lagu selanjutnya", "lagu berikutnya", "next lagu", "next musik", 
        "next track", "skip lagu", "skip musik", "pindah lagu"
    ]) or t in ["next", "skip"]:
        return "next"

    # 2. Prev / Ulang / Redo
    if any(k in t for k in [
        "lagu sebelumnya", "prev lagu", "prev musik", "prev track", 
        "ulang lagu", "ulang musik", "putar ulang", "redo lagu", "balik lagu"
    ]) or t in ["prev", "previous", "redo", "ulang"]:
        return "prev"

    # 3. Resume / Lanjutkan / Continue / Putar lagi
    if any(k in t for k in [
        "resume", "lanjutkan", "continue", "putar lagi", "play lagi", 
        "dengerin lagi", "jalanin lagi", "nyalakan lagi", "setel lagi"
    ]) or t in ["lanjut", "lanjut lagu", "lanjut musik", "play", "play lagu", "play musik"]:
        return "resume"

    # 4. Pause / Jeda / Stop
    if any(k in t for k in [
        "pause lagu", "pause musik", "jeda lagu", "jeda musik", 
        "stop lagu", "stop musik", "berhenti lagu", "berhenti musik"
    ]) or t in ["pause", "jeda"]:
        return "pause"

    return None


# -------------------------------------------------------------
# FUNGSI INTEGRASI PEMUTAR MUSIK WEB & PLAYLIST PRIBADI
# -------------------------------------------------------------
MUSIC_PLAYLISTS_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "storage", "music_playlists.json")


def load_music_playlists() -> dict:
    """Membaca daftar URL playlist tersimpan dari storage/music_playlists.json."""
    if os.path.exists(MUSIC_PLAYLISTS_PATH):
        try:
            with open(MUSIC_PLAYLISTS_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"Gagal memuat storage/music_playlists.json: {e}")
    return {}


def extract_music_intent(text: str) -> Optional[dict]:
    """Menganalisis teks perintah suara untuk memutar playlist pribadi atau mencari musik di web.
    Mendukung YouTube Music (watch?list= untuk auto-play instan), Apple Music, dan YouTube Video.
    Returns: dict {'type': 'playlist'|'search', 'name': str, 'url': str, 'service': str} atau None.
    """
    t = (text or "").lower().strip()
    if not t:
        return None

    # Hindari bentrok dengan kontrol media (pause, resume, next, prev, dll)
    if extract_media_intent(t) is not None:
        return None

    is_play_intent = any(k in t for k in ["putar", "play", "setel", "stel", "dengerin", "mainkan", "cari lagu", "buka lagu", "carikan lagu"])
    has_music_domain = any(k in t for k in ["ytmusic", "youtube music", "apple music", "playlist", "koleksi"])
    if not is_play_intent and not has_music_domain:
        return None

    playlists = load_music_playlists()

    # 1. Cek kecocokan playlist koleksi pribadi (prioritas tertinggi, auto-play)
    for pl_name, pl_url in sorted(playlists.items(), key=lambda x: -len(x[0])):
        if pl_name in t:
            return {
                "type": "playlist",
                "name": pl_name.title(),
                "url": pl_url,
                "service": "YouTube Music"
            }

    # 2. Cek platform spesifik
    target_service = None
    if "ytmusic" in t or "youtube music" in t or "yt music" in t:
        target_service = "ytmusic"
    elif "apple music" in t or "applemusic" in t:
        target_service = "applemusic"
    elif "youtube" in t or "yt" in t:
        target_service = "youtube"

    # Ekstraksi judul / query lagu
    clean_q = t
    prefixes = [
        "mooie tolong", "tolong", "mooie", "putar playlist", "putar koleksi",
        "putar lagu", "putarkan lagu", "putarin lagu", "setelkan lagu", "setel lagu",
        "dengerin lagu", "mainkan lagu", "cari lagu", "carikan lagu", "putar",
        "play", "setel", "stel", "buka", "cari", "carikan"
    ]
    for p in prefixes:
        clean_q = re.sub(rf"^\b{re.escape(p)}\b\s*", "", clean_q).strip()

    clean_q = re.sub(r"\s+(?:di|pada|lewat)\s+(?:youtube\s*music|yt\s*music|ytmusic|apple\s*music|applemusic|youtube|yt)\b.*$", "", clean_q).strip()
    clean_q = re.sub(r"^(?:lagu|musik|video|playlist|koleksi)\s+", "", clean_q).strip()
    clean_q = re.sub(r"\s+(?:ya|dong|tolong|please)$", "", clean_q).strip()

    if not clean_q and target_service is None:
        return None

    if not clean_q:
        clean_q = "popular music"

    encoded_q = urllib.parse.quote_plus(clean_q)

    if target_service == "applemusic":
        return {
            "type": "search",
            "name": clean_q,
            "url": f"https://music.apple.com/us/search?term={encoded_q}",
            "service": "Apple Music"
        }
    elif target_service == "youtube":
        return {
            "type": "search",
            "name": clean_q,
            "url": f"https://www.youtube.com/results?search_query={encoded_q}",
            "service": "YouTube"
        }
    else:
        # Default YouTube Music
        return {
            "type": "search",
            "name": clean_q,
            "url": f"https://music.youtube.com/search?q={encoded_q}",
            "service": "YouTube Music"
        }


def play_music_track(intent: dict) -> str:
    """Membuka tautan pemutaran lagu / playlist di browser default setelah validasi skema & domain."""
    from skills.browser.privacy import is_domain_forbidden

    url = str(intent.get("url") or "").strip()
    name = intent.get("name", "lagu")
    service = intent.get("service", "YouTube Music")
    if not url:
        return "Gagal memutar musik: tautan URL tidak valid."

    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return "Gagal memutar musik: hanya tautan http:// atau https:// yang diizinkan."

    forbidden, reason = is_domain_forbidden(url)
    if forbidden:
        return f"Gagal memutar musik: tautan diblokir ({reason})."

    webbrowser.open(url)
    if intent.get("type") == "playlist":
        return f"Siap! Memutar playlist koleksi {name} di {service} untuk kamu~ 🎵"
    return f"Siap! Aku bukakan {name} di {service} ya~ 🎵"


def lock_windows_workstation() -> str:
    """Mengunci komputer Windows via Win32 API LockWorkStation."""
    try:
        import ctypes
        user32 = ctypes.windll.user32
        user32.LockWorkStation()
        return "Komputer sudah aku kunci ya, sampai jumpa sebentar lagi!"
    except Exception as e:
        return f"Gagal mengunci komputer: {e}"


def schedule_reminder_timer(seconds: int, message: str, callback=None) -> str:
    """Menyetel pengingat / timer di background thread yang memberi notifikasi saat waktu habis."""
    def _timer_worker():
        time.sleep(seconds)
        if callback:
            callback(message)
        else:
            print(f"\n[PENGINGAT MOOIE]: {message}")

    t = threading.Thread(target=_timer_worker, daemon=True)
    t.start()
    menit = seconds // 60
    sisa_detik = seconds % 60
    waktu_str = f"{menit} menit " if menit > 0 else ""
    waktu_str += f"{sisa_detik} detik" if sisa_detik > 0 or not waktu_str else ""
    return f"Siap! Timer sudah disetel untuk {waktu_str} lagi: '{message}'."


def detect_composite_save_intent(text_lower: str) -> str:
    """Mendeteksi apakah user meminta hasil analisisnya disimpan ke file:
    - 'notepad' -> simpan ke txt & buka
    - 'word' -> simpan ke docx & buka
    - None -> respon biasa tanpa file
    """
    wants_save = bool(re.search(r"\b(susun|simpan|tulis|tuliskan|buatkan|buat|taruh|masukkan|catat|catatan|buka)\b", text_lower))
    has_notepad = bool(re.search(r"\b(notepad|catatan|\.txt)\b", text_lower))
    has_word = bool(re.search(r"\b(word|ms word|dokumen word|\.docx)\b", text_lower))

    if wants_save and has_word:
        return "word"
    elif wants_save and has_notepad:
        return "notepad"
    return ""


# -------------------------------------------------------------
# GENERATOR DOKUMEN RINGKASAN RAPI & ON-DEMAND DOWNLOAD
# -------------------------------------------------------------
def detect_summary_document_request(text: str) -> bool:
    """Mendeteksi apakah pengguna menyetujui / meminta dibuatkan berkas ringkasan (Word .docx).
    Contoh yang didukung:
    - 'iya buatkan ringkasannya'
    - 'buatkan ringkasannya'
    - 'iya tolong buatkan ringkasannya'
    - 'buatkan wordnya dong'
    - 'iya buatkan dokumennya'
    - 'boleh buatkan filenya'
    - 'iya tolong'
    - 'buatkan rangkuman'
    - 'iya silakan'
    - 'mau download rangkumannya'
    """
    t = text.lower().strip()
    if not t:
        return False

    patterns = [
        r"\b(iya|ya|boleh|mau|ok|oke|tolong)?\s*(tolong)?\s*(buatkan|buatin|bikinin|bikin|buat|susun|siapkan|cetak|export|ekspor|download|unduh)\s*(dong|ya|kan|lah)?\s*(berkas|file|dokumen|doc|docx|word|ringkasan|rangkuman|hasilnya|ringkasannya|rangkumannya)\b",
        r"\b(iya|ya|boleh|mau|ok|oke)\s*(buatkan|buatin|bikinin|tolong|mau|bisa)\b",
        r"\b(buatkan|buatin|bikinin|download|unduh)\s+(ringkasan|rangkuman|word|dokumen|file|berkas)(nya)?\b",
        r"^(iya|ya|boleh|mau|ok|oke|tolong)\s*(buatkan|buatin|bikinin|ringkasannya|rangkumannya)?\s*(ya|dong)?$"
    ]
    for p in patterns:
        if re.search(p, t):
            return True
    return False


def create_styled_summary_docx(
    title: str,
    content: str,
    source_filename: str,
    output_filepath: str,
) -> str:
    """Menyusun dokumen Word (.docx) hasil rangkuman dengan tata letak profesional:
    - Margin standar 1 inci
    - Judul utama tebal & berukuran 20pt
    - Subtitle metadata (sumber dokumen & tanggal)
    - Heading 1/2 berwarna kontras elegan
    - Bullet point & teks tebal berformat rapi
    """
    doc = Document()

    # 1. Page Margins (1 inch)
    for section in doc.sections:
        section.top_margin = Inches(1)
        section.bottom_margin = Inches(1)
        section.left_margin = Inches(1)
        section.right_margin = Inches(1)

    # 2. Main Title
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run_title = p_title.add_run(title)
    run_title.font.name = "Segoe UI"
    run_title.font.size = Pt(20)
    run_title.font.bold = True
    run_title.font.color.rgb = RGBColor(33, 33, 33)
    p_title.paragraph_format.space_after = Pt(4)

    # 3. Subtitle / Metadata
    p_meta = doc.add_paragraph()
    p_meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run_meta = p_meta.add_run(f"Sumber: {source_filename} | Disusun otomatis oleh Mooie AI")
    run_meta.font.name = "Segoe UI"
    run_meta.font.size = Pt(10)
    run_meta.font.italic = True
    run_meta.font.color.rgb = RGBColor(120, 120, 120)
    p_meta.paragraph_format.space_after = Pt(20)

    # 4. Parse Markdown into Docx elements
    lines = content.split("\n")
    for line in lines:
        line_s = line.strip()
        if not line_s:
            continue

        # Heading 2 or 3
        if line_s.startswith("### "):
            h = doc.add_heading(level=2)
            run = h.add_run(line_s[4:])
            run.font.name = "Segoe UI"
            run.font.size = Pt(13)
            run.font.color.rgb = RGBColor(57, 73, 171)
            h.paragraph_format.space_before = Pt(12)
            h.paragraph_format.space_after = Pt(4)
        elif line_s.startswith("## ") or line_s.startswith("# "):
            clean_head = line_s.lstrip("#").strip()
            h = doc.add_heading(level=1)
            run = h.add_run(clean_head)
            run.font.name = "Segoe UI"
            run.font.size = Pt(15)
            run.font.bold = True
            run.font.color.rgb = RGBColor(26, 35, 126)
            h.paragraph_format.space_before = Pt(14)
            h.paragraph_format.space_after = Pt(6)
        elif line_s.startswith("- ") or line_s.startswith("* "):
            p = doc.add_paragraph(style="List Bullet")
            text = line_s[2:]
            parts = re.split(r"(\*\*.*?\*\*)", text)
            for part in parts:
                if part.startswith("**") and part.endswith("**"):
                    r = p.add_run(part[2:-2])
                    r.font.bold = True
                else:
                    r = p.add_run(part)
                r.font.name = "Segoe UI"
                r.font.size = Pt(11)
            p.paragraph_format.space_after = Pt(3)
        else:
            p = doc.add_paragraph()
            parts = re.split(r"(\*\*.*?\*\*)", line_s)
            for part in parts:
                if part.startswith("**") and part.endswith("**"):
                    r = p.add_run(part[2:-2])
                    r.font.bold = True
                else:
                    r = p.add_run(part)
                r.font.name = "Segoe UI"
                r.font.size = Pt(11)
            p.paragraph_format.space_after = Pt(6)

    doc.save(output_filepath)
    return output_filepath


def generate_summary_download_file(
    summary_text: str,
    source_filename: str,
) -> Tuple[str, str, str]:
    """Membuat berkas Word (.docx) di storage/documents/ dan menghasilkan metadata unduhan.
    Returns:
        output_filepath : Path fisik berkas di storage/documents/
        download_name   : Nama berkas ramah pengguna (contoh: Ringkasan_Jurnal.docx)
        download_url    : URL endpoint unduhan (contoh: /download/...)
    """
    # Bersihkan nama dasar
    base_name = os.path.splitext(source_filename)[0]
    clean_base = re.sub(r"[^a-zA-Z0-9_\-]", "_", base_name).strip("_") or "Dokumen"
    user_filename = f"Ringkasan_{clean_base}.docx"

    # Beri nama unik di storage dengan token acak 64-bit
    unique_name = f"{int(time.time())}_{secrets.token_hex(8)}_Ringkasan_{clean_base}.docx"
    output_path = os.path.join(STORAGE_SUBDIRS["documents"], unique_name)

    title = f"Ringkasan: {base_name.replace('_', ' ')}"
    create_styled_summary_docx(
        title=title,
        content=summary_text,
        source_filename=source_filename,
        output_filepath=output_path,
    )

    download_url = f"/download/{unique_name}"
    return output_path, user_filename, download_url


# -------------------------------------------------------------
# FUNGSI EKSPOR JURNAL & REKAP HARIAN KE FOLDER TERPISAH
# storage/journals/{tahun}-{bulan}/ (Format .docx & .txt)
# -------------------------------------------------------------
def get_journal_folder(year_month: Optional[str] = None) -> str:
    """Mengembalikan path folder jurnal terpisah untuk periode tertentu (misal: storage/journals/2026-10/)."""
    ym = (year_month if year_month is not None else time.strftime("%Y-%m")).strip()
    if not re.fullmatch(r"\d{4}-\d{2}", ym):
        raise ValueError(f"Format year_month tidak valid (harus YYYY-MM): {ym!r}")
    month_num = int(ym.split("-")[1])
    if not (1 <= month_num <= 12):
        raise ValueError(f"Bulan pada year_month tidak valid (01-12): {ym!r}")
    base_journal_dir = STORAGE_SUBDIRS.get("journals", os.path.join("storage", "journals"))
    period_dir = os.path.join(base_journal_dir, ym)
    os.makedirs(period_dir, exist_ok=True)
    return period_dir


def export_journal_file(
    content: str,
    period_label: str = "Rekap_Mingguan",
    format_type: str = "docx",
    year_month: Optional[str] = None,
) -> Tuple[str, str]:
    """Mengekspor catatan buku harian Mooie ke format .docx atau .txt
    di folder terpisah storage/journals/{tahun}-{bulan}/.
    Returns:
        (filepath, filename)
    """
    folder = get_journal_folder(year_month)
    safe_label = re.sub(r"[^a-zA-Z0-9_\-]", "_", period_label).strip("_") or "Jurnal_Mooie"
    ts = time.strftime("%Y%m%d_%H%M%S")
    fmt = format_type.lower().strip()

    if fmt == "txt":
        filename = f"{safe_label}_{ts}.txt"
        filepath = os.path.join(folder, filename)
        header = f"=== CATATAN HARIAN MOOIE ===\nPeriode: {period_label}\nDiekspor: {time.strftime('%d %B %Y, %H:%M')}\n\n"
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(header + content)
        return filepath, filename
    else:
        filename = f"{safe_label}_{ts}.docx"
        filepath = os.path.join(folder, filename)
        doc = Document()
        for s in doc.sections:
            s.top_margin = Inches(1)
            s.bottom_margin = Inches(1)
            s.left_margin = Inches(1)
            s.right_margin = Inches(1)

        p_title = doc.add_paragraph()
        p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_t = p_title.add_run("Catatan Harian Mooie")
        r_t.font.name = "Segoe UI"
        r_t.font.size = Pt(20)
        r_t.font.bold = True
        r_t.font.color.rgb = RGBColor(233, 30, 99)

        p_meta = doc.add_paragraph()
        p_meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r_m = p_meta.add_run(f"{period_label} | Disusun otomatis oleh Mooie")
        r_m.font.name = "Segoe UI"
        r_m.font.size = Pt(10)
        r_m.font.italic = True
        r_m.font.color.rgb = RGBColor(120, 120, 120)

        for line in content.split("\n"):
            l = line.strip()
            if not l:
                continue
            if l.startswith("#"):
                p = doc.add_heading(level=2)
                p.add_run(l.lstrip("#").strip())
            else:
                p = doc.add_paragraph()
                p.add_run(l)
        doc.save(filepath)
        return filepath, filename


def detect_journal_export_request(text: str) -> str:
    """Mendeteksi permintaan ekspor jurnal/catatan harian.
    Returns: 'weekly' | 'monthly' | '' (kosong jika bukan permintaan jurnal).
    """
    t = (text or "").lower().strip()
    if not t:
        return ""
    has_journal_word = any(k in t for k in ["jurnal", "catatan harian", "rekap", "rangkuman", "diary", "catatan kegiatan"])
    has_export_word = any(k in t for k in ["buat", "buatkan", "ekspor", "export", "susun", "cetak", "unduh", "download", "tulis", "bikin"])
    # Atau frase langsung seperti "rekap mingguan", "rekap bulanan", "jurnal minggu ini"
    has_direct_phrase = any(k in t for k in ["rekap mingguan", "rekap bulanan", "jurnal bulanan", "jurnal mingguan", "catatan mingguan", "catatan bulanan"])

    if (has_journal_word and has_export_word) or has_direct_phrase:
        if any(k in t for k in ["bulan", "bulanan", "monthly", "sebulan"]):
            return "monthly"
        return "weekly"
    return ""


def build_journal_content(period: str = "weekly"):
    """Menyusun isi teks catatan harian dari tabel daily_journal.
    Returns: (content, label)
    """
    from modules.db import get_journal_entries

    today = datetime.date.today()
    if period == "monthly":
        start = today.replace(day=1)
        label = f"Rekap_Bulanan"
    else:
        start = today - datetime.timedelta(days=6)
        label = f"Rekap_Mingguan"

    entries = get_journal_entries(start.isoformat(), today.isoformat())
    if not entries:
        content = ("# Catatan Harian Mooie\n\nBelum ada catatan aktivitas pada periode ini. "
                   "Ayo lakukan sesuatu bersama-sama hari ini ya! ^_^")
    else:
        parts = [f"# Catatan Harian Mooie\n\nPeriode: {start.isoformat()} s.d. {today.isoformat()}"]
        for e in entries:
            parts.append(f"## {e['entry_date']}\n{e['summary']}")
        content = "\n\n".join(parts)
    return content, label
