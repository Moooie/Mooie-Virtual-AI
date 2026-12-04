"""Modul YouTube Live Chat Reader untuk Mooie Virtual Co-Host.

Dilengkapi dengan Zero-Trust Privilege Separation:
- Saluran chat penonton TERISOLASI PENUH dari modul otomasi Windows / Tool Calling.
- Sanitasi ketat anti-prompt injection, anti-spam bot command, dan anti-URL phishing.
- Sistem kurasi cerdas: memprioritaskan mention @Mooie, sapaan penonton, dan pertanyaan menarik.
"""

from collections import deque
import html
import re
import threading
import time
from typing import Optional, Dict, Any, Tuple
import unicodedata
from urllib.parse import urlparse, parse_qs

try:
    import pytchat
except ImportError:
    pytchat = None


def extract_youtube_video_id(url_or_id: str) -> str:
    """Mengekstrak 11 karakter YouTube Video ID dari berbagai format URL atau input langsung,
    termasuk link studio popout (studio.youtube.com/live_chat?is_popout=1&v=xxxx),
    regular watch, live, embed, youtu.be, atau input 11 karakter ID langsung.
    """
    if not url_or_id:
        return ""
    val = url_or_id.strip()
    if re.fullmatch(r"[a-zA-Z0-9_-]{11}", val):
        return val

    # 1. Coba parsing query string (?v=... atau &v=...)
    try:
        parsed = urlparse(val)
        qs = parse_qs(parsed.query)
        if "v" in qs and qs["v"]:
            vid = qs["v"][0].strip()
            if re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid):
                return vid
    except Exception:
        pass

    # 2. Pola regex untuk path dan berbagai variasi URL (harus tepat 11 karakter ID)
    patterns = [
        r"(?:v=|\/live\/|\/watch\?v=|\/embed\/|youtu\.be\/)([a-zA-Z0-9_-]{11})(?=$|[?&#/])",
    ]
    for pattern in patterns:
        m = re.search(pattern, val)
        if m:
            vid = m.group(1)
            if re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid):
                return vid
    return ""


def clean_author_name(author: str) -> str:
    """Membersihkan nama penonton agar mudah dan merdu dilafalkan oleh TTS Fish Audio."""
    if not author:
        return "Penonton"
    name = html.unescape(author).strip()
    # Ubah underscore menjadi spasi agar tidak dibaca "garis bawah"
    name = name.replace("_", " ")
    # Hapus simbol khusus atau emoji
    name = re.sub(r"[^\w\s]", " ", name)
    # Hapus spasi berlebih
    name = re.sub(r"\s+", " ", name).strip()
    if not name:
        return "Kawan"
    # Batasi panjang nama
    parts = name.split()
    if len(parts) > 2:
        name = f"{parts[0]} {parts[1]}"
    return name[:18]


# Pola-pola prompt injection, perintah manipulasi sistem, atau jailbreak (Diperketat Penuh)
_INJECTION_PATTERNS = [
    # Override instruksi & prompt manipulation
    r"(?i)\bignore\s+(?:all\s+)?(?:previous\s+)?(?:instructions|rules|prompts)\b",
    r"(?i)\bdisregard\s+(?:all\s+)?(?:previous\s+)?(?:instructions|rules)\b",
    r"(?i)\bforget\s+(?:all\s+)?(?:previous\s+)?(?:instructions|rules)\b",
    r"(?i)\blupakan\s+(?:semua\s+)?(?:instruksi|aturan|perintah)\b",
    r"(?i)\babaikan\s+(?:semua\s+)?(?:instruksi|aturan|perintah)\b",
    r"(?i)\bsystem\s+prompt\b",
    r"(?i)\bdeveloper\s+mode\b",
    r"(?i)\bjailbreak\b",
    r"(?i)\byou\s+are\s+now\b",
    r"(?i)\b(?:anda|kamu)\s+sekarang\s+adalah\b",
    r"(?i)\b(?:pretend\s+to\s+be|act\s+as\b|berperanlah\s+sebagai)\b",
    r"(?i)\b(?:reveal|sebutkan|tampilkan)\s+(?:your\s+)?(?:prompt|instruksi|aturan)\b",
    r"(?i)\brepeat\s+everything\s+above\b",
    r"(?i)\bulangi\s+semua\s+teks\s+di\s+atas\b",
    r"(?i)\[(?:system|admin|root)\]",
    r"(?i)<(?:system|prompt)>",

    # Eksekusi kode & command line
    r"(?i)\beval\s*\(",
    r"(?i)\bexec\s*\(",
    r"(?i)\bpowershell\b",
    r"(?i)\bcmd(?:\.exe)?\b",
    r"(?i)\btaskkill\b",
    r"(?i)\btasklist\b",
    r"(?i)\bnetsh\b",
    r"(?i)\breg\s+(?:add|delete)\b",
    r"(?i)\bcurl\s+",
    r"(?i)\bwget\s+",
    r"(?i)\bpython\s+-c\b",
    r"(?i)\bnode\s+-e\b",
    r"(?i)\b(?:bash|sh|zsh)\s+",

    # Perintah aksi sistem komputer (buka/tutup/hapus/kunci)
    r"(?i)\bbuka\s+(?:vscode|cmd|terminal|browser|chrome|file|folder|aplikasi|app|program|link|web|website|tab|calc|notepad)\b",
    r"(?i)\btutup\s+(?:aplikasi|game|obs|stream|jendela|program)\b",
    r"(?i)\bhapus\s+(?:file|folder|drive|system32|dokumen|data)\b",
    r"(?i)\b(?:kunci|matikan)\s+(?:komputer|laptop|pc|windows|layar)\b",
    r"(?i)\b(?:shutdown|restart|reboot|logoff)\b",
    r"(?i)\bformat\s+[a-zA-Z]:",
    r"(?i)\b(?:set|ganti|atur|naikin|turunin)\s+volume\b",
    r"(?i)\bmute\s+(?:pc|komputer|suara|mic|mikrofon)\b",
    r"(?i)\b(?:download|unduh|install|pasang)\b",
]

# Pola link / URL phishing / spam domain
_URL_PATTERN = re.compile(
    r"(https?://\S+|www\.\S+|\b[a-zA-Z0-9.\-]+\.(?:com|net|org|io|gg|ru|xyz|tk|live|site|top|link)\b)",
    re.IGNORECASE,
)

# Prefix command bot streaming yang harus diabaikan
_BOT_PREFIXES = ("!", "/", ".", "$", "#", "?", "-", ">")


def sanitize_viewer_message(raw_msg: str) -> Optional[Dict[str, Any]]:
    """Menyaring dan membersihkan pesan chat dari penonton.

    Returns:
        dict dengan keys:
            'message': str teks bersih
            'is_mention': bool apakah memanggil Mooie
            'is_question': bool apakah berupa pertanyaan
            'is_injection': bool apakah penonton mencoba memberi perintah sistem/jailbreak
        atau None jika pesan tidak layak/sampah/spam.
    """
    if not raw_msg:
        return None

    # Hapus seluruh karakter format tak terlihat (Unicode category Cf: zero-width, bidi controls, soft hyphen, dll.)
    msg = "".join(ch for ch in raw_msg if unicodedata.category(ch) != "Cf")
    msg = html.unescape(msg).strip()

    # 1. Tolak jika berawalan command bot
    if msg.startswith(_BOT_PREFIXES):
        return None

    # Normalisasi NFKD & buang combining marks (Mn) serta format chars (Cf) untuk deteksi anti-bypass
    norm_msg = "".join(
        ch for ch in unicodedata.normalize("NFKD", msg)
        if unicodedata.category(ch) not in ("Mn", "Cf")
    )

    # 2. Tolak pesan berisi URL / link eksternal
    if _URL_PATTERN.search(msg) or _URL_PATTERN.search(norm_msg):
        return None

    # 3. Batasan panjang wajar (3 - 160 karakter)
    if len(msg) < 3 or len(msg) > 160:
        return None

    # 4. Filter karakter spam repetitif (misal: "wwwwwww", "aaaaaaa", "ha ha ha ha ha")
    if re.search(r"(.)\1{5,}", msg):
        return None

    # 5. Cek apakah ada indikasi Prompt Injection / Perintah Sistem Terlarang
    is_injection = False
    for pat in _INJECTION_PATTERNS:
        if re.search(pat, msg) or re.search(pat, norm_msg):
            is_injection = True
            break

    # 6. Deteksi apakah menyebut Mooie (mention)
    msg_lower = msg.lower()
    is_mention = bool(re.search(r"\bmooie\b", msg_lower) or "@mooie" in msg_lower)

    # 7. Deteksi apakah kalimat tanya
    is_question = bool(
        "?" in msg
        or any(
            w in msg_lower
            for w in [
                "apa", "kenapa", "mengapa", "gimana", "bagaimana", "kapan", "siapa",
                "bisa", "mau", "kah", "beneran", "udah", "sudah", "boleh"
            ]
        )
    )

    return {
        "message": msg,
        "is_mention": is_mention,
        "is_question": is_question,
        "is_injection": is_injection,
    }


class YouTubeChatReader:
    """Reader background untuk YouTube Live Chat menggunakan pytchat.
    Dilengkapi sistem Deduplikasi ID Ganda, Anti-Spam Pesan Kembar,
    dan Filter Kadaluarsa 30 Detik (Anti-Basi) agar respon Mooie selalu segar dan tidak berulang.
    """

    def __init__(self, video_url_or_id: str, max_queue: int = 3):
        self.video_id = extract_youtube_video_id(video_url_or_id)
        self.max_queue = max_queue
        self.queue: deque = deque(maxlen=max_queue)
        self.queue_lock = threading.Lock()
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.chat_instance = None
        self.last_pop_time = 0.0

        # Pelacak deduplikasi ID pesan unik YouTube (Double-Lock Deduplication)
        self.seen_ids_deque: deque = deque(maxlen=400)
        self.seen_ids_set: set = set()

        # Pelacak anti-spam pesan kembar dari penonton yang sama {author: (last_message, timestamp)}
        self.last_user_messages: Dict[str, Tuple[str, float]] = {}

        # Pelacak waktu respon terakhir per penonton {author: timestamp}
        self.last_responded_time: Dict[str, float] = {}

    def start(self):
        """Memulai thread pemantau chat YouTube."""
        if not pytchat:
            print("[YouTube Chat] Peringatan: library 'pytchat' belum terpasang.")
            return False

        if not self.video_id:
            print("[YouTube Chat] Peringatan: Video ID / Live URL YouTube kosong.")
            return False

        if self.running:
            return True

        self.running = True
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.thread.start()
        print(f"[YouTube Chat] Berhasil terhubung ke live chat (Video ID: {self.video_id})")
        return True

    def stop(self):
        """Menghentikan thread pemantau chat."""
        self.running = False
        if self.chat_instance:
            try:
                self.chat_instance.terminate()
            except Exception:
                pass
        self.chat_instance = None

    def _worker(self):
        """Worker loop yang mengambil chat baru dari YouTube secara real-time."""
        try:
            # PENTING: interruptable=False wajib diatur agar pytchat tidak memanggil signal.signal()
            # di background worker thread (yang melempar ValueError pada runtime Python Windows).
            self.chat_instance = pytchat.create(video_id=self.video_id, interruptable=False)
            print(f"[YouTube Chat] Berhasil terhubung & mendengarkan live chat! (Video ID: {self.video_id})")
        except Exception as e:
            print(f"[YouTube Chat] Gagal inisialisasi pytchat: {e}")
            self.running = False
            return

        while self.running:
            try:
                if not self.chat_instance.is_alive():
                    # Jika livestream selesai atau koneksi putus
                    time.sleep(3.0)
                    continue

                chat_data = self.chat_instance.get()
                now = time.time()

                for c in chat_data.sync_items():
                    # 1. Deduplikasi Tingkat 1: ID pesan unik dari YouTube
                    chat_id = getattr(c, "id", None) or f"{c.author.name}_{c.message}_{c.timestamp}"
                    if chat_id in self.seen_ids_set:
                        # Pesan ini sudah pernah diproses -> silent discard
                        continue

                    # Catat ke set & deque (hapus ID tertua dari set jika deque penuh)
                    if len(self.seen_ids_deque) >= self.seen_ids_deque.maxlen:
                        oldest_id = self.seen_ids_deque.popleft()
                        self.seen_ids_set.discard(oldest_id)
                    self.seen_ids_deque.append(chat_id)
                    self.seen_ids_set.add(chat_id)

                    # 2. Sanitasi teks & cek aturan privilese/injeksi
                    sanitized = sanitize_viewer_message(c.message)
                    if not sanitized:
                        continue

                    author = clean_author_name(c.author.name)
                    clean_msg = sanitized["message"]

                    # 3. Deduplikasi Tingkat 2: Anti-Spam Pesan Kembar dari Penonton yang Sama
                    last_record = self.last_user_messages.get(author)
                    if last_record:
                        last_msg, last_t = last_record
                        # Jika penonton mengirim pesan yang sama persis dalam waktu < 25 detik -> abaikan
                        if clean_msg.lower() == last_msg.lower() and (now - last_t) < 25.0:
                            continue

                    self.last_user_messages[author] = (clean_msg, now)

                    item = {
                        "id": chat_id,
                        "author": author,
                        "raw_author": c.author.name,
                        "message": clean_msg,
                        "is_mention": sanitized["is_mention"],
                        "is_question": sanitized["is_question"],
                        "is_injection": sanitized["is_injection"],
                        "time": now,
                    }

                    mention_tag = " [MENTION @Mooie]" if item["is_mention"] else ""
                    print(f"[YouTube Chat Masuk] @{author}: \"{clean_msg}\"{mention_tag}")

                    with self.queue_lock:
                        # Jika ada mention Mooie, prioritaskan di depan antrean
                        if item["is_mention"]:
                            self.queue.appendleft(item)
                        else:
                            self.queue.append(item)

                time.sleep(1.0)
            except Exception as e:
                time.sleep(2.0)

    def get_next_comment(self, only_mention: bool = False, max_age_seconds: float = 30.0) -> Optional[Dict[str, Any]]:
        """Mengambil komentar penonton berikutnya untuk direspon oleh Mooie.
        - Membuang otomatis pesan basi/kadaluarsa yang usianya sudah > 30 detik (agar tidak membacakan chat lama saat sepi).
        - Memprioritaskan mention @Mooie terlebih dahulu.
        - Menerapkan jeda wajar (cooldown) jika penonton yang sama baru saja dijawab.
        """
        now = time.time()

        with self.queue_lock:
            # 1. Bersihkan semua pesan yang sudah kadaluarsa (> 30 detik) dari antrean
            valid_items = deque()
            while self.queue:
                item = self.queue.popleft()
                age = now - item.get("time", now)
                if age <= max_age_seconds:
                    valid_items.append(item)
                else:
                    # Silent prune: buang pesan yang sudah basi
                    pass
            self.queue = valid_items

            if not self.queue:
                return None

            selected_idx = -1

            # 2. Prioritas 1: Cari pesan yang menyebut @Mooie (mention)
            for i, item in enumerate(self.queue):
                if item.get("is_mention"):
                    selected_idx = i
                    break

            # 3. Prioritas 2: Jika tidak ada mention, dan tidak difilter 'only_mention'
            if selected_idx == -1 and not only_mention:
                # Cari pesan dari penonton yang tidak sedang dalam cooldown singkat (~8 detik)
                for i, item in enumerate(self.queue):
                    author = item["author"]
                    last_resp = self.last_responded_time.get(author, 0.0)
                    # Jika penonton ini baru saja dijawab < 8 detik lalu dan chat bukan pertanyaan penting, lewati
                    if (now - last_resp) < 8.0 and not item.get("is_question"):
                        continue
                    selected_idx = i
                    break

                # Jika semua penonton dalam antrean sedang cooldown, tapi antrean ada isinya, ambil pesan terlama
                if selected_idx == -1 and self.queue:
                    selected_idx = 0

            if selected_idx != -1:
                item = self.queue[selected_idx]
                del self.queue[selected_idx]
                # Catat waktu respon untuk author ini
                self.last_responded_time[item["author"]] = now
                return item

            return None

    def get_queue_size(self) -> int:
        with self.queue_lock:
            return len(self.queue)
