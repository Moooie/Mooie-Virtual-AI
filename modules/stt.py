"""Modul Speech-to-Text (STT) menggunakan Groq Whisper dengan filter derau kipas & halusinasi."""
import re
from groq import Groq
from modules.config import GROQ_API_KEY, STT_MODEL, STT_LANGUAGE, STT_PROMPT

_groq_client = None

# Pola frasa halusinasi khas Whisper saat merekam hembusan kipas angin / keheningan
WHISPER_NOISE_HALLUCINATIONS = [
    r"terima kasih(?:\s+telah|\s+sudah)?\s+menonton",
    r"menonton.*terima kasih",
    r"^terima kasih[\s\.\!]*$",
    r"thank\s+you(?:\s+for\s+watching)?",
    r"watching.*thank you",
    r"^(?:subtitles?|caption|subtitle|transkripsi)\s+(?:by|oleh|from)[\s\S]*$",
    r"amara\.org",
    r"^\[\s*(?:suara|musik|hembusan|derau|angin|tertawa|tepuk tangan|audio)[\s\S]*?\]$",
    r"^[\.\,\-\_\s\?\!]+$",
    r"^(?:bye|sampai jumpa|selamat tinggal)[\s\.\!]*$",
    r"jangan lupa (?:like|subscribe|komen)",
]


def get_groq_client():
    global _groq_client
    if _groq_client is None:
        _groq_client = Groq(api_key=GROQ_API_KEY)
    return _groq_client


def transcribe_audio_bytes(audio_bytes: bytes, format_hint: str = "webm") -> str:
    """Mengubah rekaman suara menjadi teks menggunakan Whisper API."""
    if not audio_bytes or len(audio_bytes) < 400 or not GROQ_API_KEY:
        return ""

    # Normalisasi ekstensi dari MIME type
    clean_fmt = format_hint.lower().split(";")[0].replace("audio/", "").strip()
    if clean_fmt not in ["webm", "wav", "mp3", "ogg", "m4a", "flac"]:
        clean_fmt = "webm"

    filename = f"recording.{clean_fmt}"
    client = get_groq_client()

    try:
        kwargs = {
            "file": (filename, audio_bytes),
            "model": STT_MODEL,
            "language": STT_LANGUAGE,
            "response_format": "text",
        }
        if STT_PROMPT:
            kwargs["prompt"] = STT_PROMPT

        res = client.audio.transcriptions.create(**kwargs)
        transcription = str(res).strip()

        # Deteksi & eliminasi halusinasi jika hanya menangkap suara kipas
        t_lower = transcription.lower().strip()
        for pat in WHISPER_NOISE_HALLUCINATIONS:
            if re.search(pat, t_lower):
                print(f"[STT Noise Filter] Mengabaikan halusinasi derau kipas: '{transcription}'")
                return ""

        return transcription
    except Exception as e:
        print(f"Error STT Groq Whisper: {e}")
        return ""
