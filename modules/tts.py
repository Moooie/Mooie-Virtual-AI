"""Integrasi Fish Audio TTS dan Translator."""
import base64
import hashlib
import os
import re
import time
from typing import Optional
import httpx
import requests
import translators as ts
from modules.config import (
    FISH_API_KEY,
    FISH_MODEL_ID,
    FISH_TTS_ENGINE,
    TTS_SPEED,
    FISH_TEMPERATURE,
    FISH_TOP_P,
    FISH_REPETITION_PENALTY,
)

# Direktori cache audio lokal (0ms latency untuk sapaan / kalimat berulang)
TTS_CACHE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "storage", "tts_cache")
os.makedirs(TTS_CACHE_DIR, exist_ok=True)


# Statistik cache per turn suara (dibaca telemetri game_watcher).
_CACHE_STATS = {"hit": 0, "miss": 0}


def reset_cache_stats() -> None:
    _CACHE_STATS["hit"] = 0
    _CACHE_STATS["miss"] = 0


def get_cache_stats() -> dict:
    return dict(_CACHE_STATS)


def _get_cache_path(clean_text: str, model_id: str, speed: float) -> str:
    key = f"{clean_text.strip().lower()}_{model_id}_{speed:.2f}"
    h = hashlib.md5(key.encode("utf-8")).hexdigest()
    return os.path.join(TTS_CACHE_DIR, f"{h}.mp3")


def get_cached_audio_bytes(clean_text: str, model_id: str, speed: float) -> Optional[bytes]:
    """Membaca cache audio jika teks yang sama persis pernah di-generate sebelumnya."""
    path = _get_cache_path(clean_text, model_id, speed)
    if os.path.exists(path) and os.path.getsize(path) > 100:
        try:
            with open(path, "rb") as f:
                data = f.read()
            _CACHE_STATS["hit"] += 1
            return data
        except Exception:
            pass
    _CACHE_STATS["miss"] += 1
    return None


def save_cached_audio_bytes(clean_text: str, model_id: str, speed: float, data: bytes):
    """Menyimpan hasil audio ke cache lokal."""
    if not data or len(data) < 100:
        return
    path = _get_cache_path(clean_text, model_id, speed)
    try:
        with open(path, "wb") as f:
            f.write(data)
    except Exception:
        pass


# Persistent Async HTTP Client untuk keep-alive ke Fish Audio API (HTTP/2 Multiplexing)
_tts_async_client: httpx.AsyncClient = None

def get_tts_async_client() -> httpx.AsyncClient:
    global _tts_async_client
    if _tts_async_client is None or _tts_async_client.is_closed:
        _tts_async_client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=5.0),
            limits=httpx.Limits(max_keepalive_connections=20, max_connections=30, keepalive_expiry=180.0),
            http2=True
        )
    return _tts_async_client


def create_fish_voice_session(end_user_id: str = "user_01", name: str = "User", timezone: str = "Asia/Jakarta") -> dict:
    """Membuat session token untuk Fish Audio Agent dari server backend."""
    url = "https://api.fish.audio/v1/agent/sessions"
    headers = {
        "Authorization": f"Bearer {FISH_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "end_user_id": end_user_id,
        "timezone": timezone,
        "dynamic_variables": {"name": name},
    }
    response = requests.post(url, headers=headers, json=payload, timeout=10)
    response.raise_for_status()
    return response.json()


def compute_prosody_speed(motion_tag: str = "talk") -> float:
    """Menentukan kecepatan prosody Fish Audio berdasarkan TTS_SPEED di .env,
    tag gerakan avatar, dan waktu lokal.
    - excited/yay/determined: +0.04 (cepat & riang)
    - manja/embarrassed/shy atau larut malam (23:00-05:00): -0.04 (lembut & santai)
    - normal: TTS_SPEED (default 1.0)
    """
    speed = TTS_SPEED
    m = (motion_tag or "talk").lower()
    hour = time.localtime().tm_hour
    if m in {"excited", "yay", "determined"}:
        speed = round(min(1.20, TTS_SPEED + 0.04), 2)
    elif m in {"manja", "embarrassed", "shy"} or (hour >= 23 or hour < 5):
        speed = round(max(0.90, TTS_SPEED - 0.04), 2)
    return speed


async def generate_speech_fish_audio(text: str, motion_tag: str = "talk") -> str:
    """Mengubah teks menjadi audio MP3 base64 menggunakan Fish Audio API,
    dengan variasi prosody kecepatan dinamis mengikuti tag gerakan dan waktu.
    """
    if not text or not text.strip():
        return ""

    speed = compute_prosody_speed(motion_tag)

    # Sanitisasi tag kurung siku agar vocoder tidak glitch/letup di awal kata
    clean_text = re.sub(r"\[(?:long\s+)?pause\]", ", ", text, flags=re.IGNORECASE)
    clean_text = re.sub(r"\[(?!\s*motion:)[a-zA-Z\s\-]{2,30}\]", "", clean_text)
    clean_text = re.sub(r"\s+", " ", clean_text).strip()
    clean_text = re.sub(r"\s+([,!?\.])", r"\1", clean_text)
    if not clean_text:
        return ""

    # Cek cache audio lokal terlebih dahulu (0ms latency)
    cached_data = get_cached_audio_bytes(clean_text, FISH_MODEL_ID, speed)
    if cached_data:
        return base64.b64encode(cached_data).decode("utf-8")

    url = "https://api.fish.audio/v1/tts"
    headers = {
        "Authorization": f"Bearer {FISH_API_KEY}",
        "Content-Type": "application/json",
        "model": FISH_TTS_ENGINE,
    }
    body = {
        "text": clean_text,
        "reference_id": FISH_MODEL_ID,
        "format": "mp3",
        "mp3_bitrate": 192,
        "temperature": min(1.0, max(0.60, FISH_TEMPERATURE)),
        "top_p": min(1.0, max(0.80, FISH_TOP_P)),
        "repetition_penalty": min(1.00, FISH_REPETITION_PENALTY),
        "normalize": True,
        "latency": "balanced",
        "prosody": {
            "speed": speed,
            "volume": 0,
            "normalize_loudness": False,
        },
    }

    try:
        client = get_tts_async_client()
        res = await client.post(url, headers=headers, json=body)
        if res.status_code == 200:
            save_cached_audio_bytes(clean_text, FISH_MODEL_ID, speed, res.content)
            return base64.b64encode(res.content).decode("utf-8")
        else:
            print(f"Error Fish Audio TTS ({res.status_code}): {res.text}")
            return ""
    except Exception as e:
        print(f"Gagal memanggil Fish Audio TTS API: {e}")
        return ""


def _translate_chunk(text: str) -> str:
    """Menerjemahkan satu potongan teks dengan fallback Google -> Bing."""
    try:
        return ts.translate_text(text, to_language="en", translator="google")
    except Exception:
        try:
            return ts.translate_text(text, to_language="en", translator="bing")
        except Exception:
            return text


def translate_to_english(text: str) -> str:
    """Menerjemahkan teks Indonesia ke Bahasa Inggris.

    Teks dipecah per paragraf lalu dikelompokkan menjadi potongan
    <= 1500 karakter agar aman dari batas karakter translator,
    sekaligus MEMPERTAHANKAN struktur paragraf/judul/markdown
    sehingga subtitle Inggris senada dengan subtitle Indonesia.
    """
    if not text or not text.strip():
        return ""

    paragraphs = text.split("\n\n")
    chunks = []
    current = []
    current_len = 0

    for para in paragraphs:
        # Paragraf sendirian yang sangat panjang -> potong per kalimat
        if len(para) > 1500:
            sentences = re.split(r"(?<=[.!?])\s+", para)
            pieces = []
            piece = ""
            for s in sentences:
                if len(piece) + len(s) + 1 > 1400:
                    if piece:
                        pieces.append(piece)
                    piece = s
                else:
                    piece = (piece + " " + s).strip()
            if piece:
                pieces.append(piece)
            for pc in pieces:
                if current_len + len(pc) + 2 > 1500 and current:
                    chunks.append("\n\n".join(current))
                    current = []
                    current_len = 0
                current.append(pc)
                current_len += len(pc) + 2
        else:
            if current_len + len(para) + 2 > 1500 and current:
                chunks.append("\n\n".join(current))
                current = []
                current_len = 0
            current.append(para)
            current_len += len(para) + 2

    if current:
        chunks.append("\n\n".join(current))

    translated_parts = []
    for chunk in chunks:
        translated_parts.append(_translate_chunk(chunk))

    return "\n\n".join(translated_parts)
