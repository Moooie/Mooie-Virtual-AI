"""Integrasi Fish Audio TTS dan Translator."""
import base64
import re
import httpx
import requests
import translators as ts
from modules.config import FISH_API_KEY, FISH_MODEL_ID, FISH_TTS_ENGINE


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


async def generate_speech_fish_audio(text: str) -> str:
    """Mengubah teks menjadi audio MP3 base64 menggunakan Fish Audio API."""
    if not text or not text.strip():
        return ""

    url = "https://api.fish.audio/v1/tts"
    headers = {
        "Authorization": f"Bearer {FISH_API_KEY}",
        "Content-Type": "application/json",
        "model": FISH_TTS_ENGINE,
    }
    body = {
        "text": text,
        "reference_id": FISH_MODEL_ID,
        "format": "mp3",
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            res = await client.post(url, headers=headers, json=body)
            if res.status_code == 200:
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
