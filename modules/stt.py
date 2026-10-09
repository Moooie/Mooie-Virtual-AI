"""Modul Speech-to-Text (STT) menggunakan Groq Whisper."""
from groq import Groq
from modules.config import GROQ_API_KEY

_groq_client = None


def get_groq_client():
    global _groq_client
    if _groq_client is None:
        _groq_client = Groq(api_key=GROQ_API_KEY)
    return _groq_client


def transcribe_audio_bytes(audio_bytes: bytes, format_hint: str = "webm") -> str:
    """Mengubah rekaman suara menjadi teks menggunakan Whisper API."""
    if not audio_bytes or len(audio_bytes) < 100:
        return ""

    # Normalisasi ekstensi dari MIME type
    clean_fmt = format_hint.lower().split(";")[0].replace("audio/", "").strip()
    if clean_fmt not in ["webm", "wav", "mp3", "ogg", "m4a", "flac"]:
        clean_fmt = "webm"

    filename = f"recording.{clean_fmt}"
    client = get_groq_client()

    try:
        res = client.audio.transcriptions.create(
            file=(filename, audio_bytes),
            model="whisper-large-v3-turbo",
            language="id",
            response_format="text",
        )
        return str(res).strip()
    except Exception as e:
        print(f"Error STT Groq Whisper: {e}")
        return ""
