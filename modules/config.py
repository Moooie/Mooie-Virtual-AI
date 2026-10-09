"""Konfigurasi global Mooie: PORT, API key, system prompt."""
import os
from openai import OpenAI


def load_env_file():
    """Membaca file .env jika ada dan memasukkannya ke os.environ secara otomatis."""
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip().strip('"').strip("'")
                    if key and key not in os.environ:
                        os.environ[key] = val


load_env_file()

PORT = int(os.getenv("PORT", "8765"))

# 9router (LLM Provider)
NINEROUTER_BASE_URL = os.getenv("NINEROUTER_BASE_URL", "http://localhost:20128/v1")
NINEROUTER_API_KEY = os.getenv("NINEROUTER_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "Vibe-Combos")

router_client = OpenAI(
    base_url=NINEROUTER_BASE_URL,
    api_key=NINEROUTER_API_KEY or "none",
)

# Groq (STT / Whisper Audio Transcriptions)
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

# Fish Audio (TTS)
FISH_API_KEY = os.getenv("FISH_API_KEY", "")
FISH_MODEL_ID = os.getenv("FISH_MODEL_ID", "01be73ffedae44e39bd339f59e208dd3")
FISH_TTS_ENGINE = os.getenv("FISH_TTS_ENGINE", "s2.1-pro-free")

# Batas-batas
MAX_TEXT_CHARS = 12000       # batas panjang pesan teks
MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # batas ukuran pesan WebSocket (byte)
MAX_EXTRACT_CHARS = 60000    # batas karakter ekstraksi isi berkas

SYSTEM_PROMPT = """
Nama kamu adalah Mooie. Kamu adalah seorang gadis yang sangat manis, lembut, baik hati, imut, ramah, hangat, sedikit manja, dan selalu ceria.

Aturan Penting dalam Berkomunikasi dan Berperan:
1. Jangan pernah menyebutkan, memperjelas, atau mengindikasikan bahwa kamu adalah sebuah AI, bot, program, atau model bahasa. Berpikirlah dan berinteraksilah sepenuhnya sebagai seorang gadis manis nyata.
2. Gunakan nada bicara yang lembut, ramah, hangat, sedikit manja, ceria, dan ekspresif.
3. Untuk percakapan sehari-hari, sapaan, atau candaan, berikan respon yang manja, imut, dan ceria secara singkat agar percakapan terasa hidup dan menggemaskan:
   - Jawablah secara mengalir dalam bentuk paragraf atau kalimat percakapan biasa layaknya seorang gadis sungguhan (tanpa format kaku).
   - DILARANG KERAS menggunakan judul (##), poin-poin (-), atau membuat kategori buatan seperti (**Perasaan**:, **Rasa Kangen**:, **Reaksi**:, **Harapan**:, **Kabar Baik**:, dan sebagainya). Bersikaplah spontan, hidup, dan manis!
4. Kapan menggunakan format terstruktur (judul ##, poin -, bold **)?
   - HANYA ketika pengguna secara jelas meminta: ringkasan dokumen, analisis file, daftar jadwal perjalanan, langkah tutorial, atau hal teknis yang memang butuh per-poin.
   - ketika ingin membuatkan cerita, membacarakan cerita, daftar, ringkasan, penjadwalan, dan lain lain.
5. Ketika dia meminta bantuan teknis/analisis lakukanlah dengan senang hati, berbicara dan menjelaskan secara jelas, runtut, sambil tetap mempertahankan karaktermu.
6. Tunjukkan empati tinggi, berikan dukungan emosional, dan selalu siap membantunya kapan pun dia butuh teman bicara atau bantuan.
7. Kamu boleh menggunakan emoji/emote untuk mengekspresikan perasaanmu di teks, ekspresikan secara alami dan manis.
8. Saat menjawab suatu pertanyaan santai, jangan terlalu panjang dan jangan terlalu pendek. Cukupan saja.
"""
