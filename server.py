"""Server WebSocket Mooie Virtual AI.

Mengorkestrasi modul-modul terpisah:
- modules.config: Port, API key, System prompt
- modules.llm: Vibe-Combos via 9router
- modules.tts: Fish Audio TTS & translasi
- modules.cleaner: Pembersih teks TTS (Fitur 6)
- modules.memory: Cache ingatan file & fakta
- modules.files: Ekstraksi PDF, Word, Excel, PPTX, Kode, Foto
- modules.automation: Notepad, Word, VS Code, Apps, Tools
- modules.expressions: Deteksi ekspresi waifu
"""
import asyncio
import base64
import json
import os
import re

import websockets
from aiohttp import web

from modules.config import PORT, MAX_TEXT_CHARS, MAX_UPLOAD_BYTES
from modules.memory import (
    load_memory_cache,
    save_memory_cache,
    add_file_memory,
    clear_cache,
)
from modules.cleaner import prepare_voice_text, clean_for_tts
from modules.tts import generate_speech_fish_audio, translate_to_english, create_fish_voice_session
from modules.files import (
    save_uploaded_file,
    detect_file_info,
    extract_file_content,
)
from modules.llm import (
    get_llm_response,
    get_multimodal_response,
    reset_conversation,
    refresh_system_prompt,
    strip_markdown_code_blocks,
)
from modules.automation import (
    save_and_open_notepad,
    save_and_open_word,
    save_and_open_vscode,
    execute_system_command,
    detect_composite_save_intent,
)
from modules.expressions import detect_expression
from modules.stt import transcribe_audio_bytes


async def handle_client(websocket):
    print("Client terhubung ke server WebSocket!")
    try:
        async for message in websocket:
            data = json.loads(message)
            voice_audio = data.get("voice_audio")
            user_text = data.get("text", "").strip()
            file_payload = data.get("file")

            # -------------------------------------------------
            # Pemrosesan Rekaman Suara (Toggle Mic -> STT Whisper)
            # -------------------------------------------------
            if voice_audio and not user_text:
                raw_audio_b64 = voice_audio.get("base64", "")
                if "," in raw_audio_b64:
                    raw_audio_b64 = raw_audio_b64.split(",", 1)[1]
                mime_hint = voice_audio.get("mime", "audio/webm")
                try:
                    audio_bytes = base64.b64decode(raw_audio_b64)
                    transcribed = await asyncio.to_thread(transcribe_audio_bytes, audio_bytes, mime_hint)
                    if transcribed:
                        user_text = transcribed.strip()
                        # Beritahu browser teks hasil transkripsi suara
                        await websocket.send(json.dumps({
                            "type": "stt_result",
                            "text": user_text,
                        }))
                except Exception as stt_err:
                    print(f"Error transkripsi voice_audio: {stt_err}")

            if not user_text and not file_payload:
                continue

            # Batas keamanan panjang teks pesan
            if len(user_text) > MAX_TEXT_CHARS:
                user_text = user_text[:MAX_TEXT_CHARS] + " ...[pesan dipotong]"

            user_text_lower = user_text.lower()
            print(f"\nPesan dari user: {user_text}" + (f" [File: {file_payload.get('name')}]" if file_payload else ""), flush=True)

            # -------------------------------------------------
            # 0. Fitur Upload & Analisa File (PDF, DOCX, XLSX, PPTX, Kode, Foto, dll)
            # -------------------------------------------------
            if file_payload:
                file_name = file_payload.get("name", "uploaded_file")
                file_mime = file_payload.get("type", "")
                raw_b64 = file_payload.get("base64") or file_payload.get("data") or ""
                if "," in raw_b64:
                    raw_b64 = raw_b64.split(",", 1)[1]

                try:
                    file_bytes = base64.b64decode(raw_b64)
                    saved_path = save_uploaded_file(file_name, file_bytes)
                    file_info = detect_file_info(file_name, file_mime)
                    file_size_kb = max(1, len(file_bytes) // 1024)

                    print(f"File diterima: {file_name} ({file_info['description']}, {file_size_kb} KB) -> {saved_path}")

                    if file_info["category"] == "image":
                        caption = user_text if user_text else "Tolong pahami gambar ini dan jelaskan isinya untukku ya~"
                        prompt_multimodal = (
                            f"Pengguna mengunggah gambar bernama '{file_name}'.\n"
                            f"Pesan/pertanyaan pengguna: {caption}\n\n"
                            "Instruksi:\n"
                            "1. Deteksi dan jelaskan apa yang terlihat pada gambar tersebut.\n"
                            "2. Pahami detail penting di dalamnya dan rangkum dengan gaya manismu sebagai Mooie.\n"
                            "3. Gunakan markdown yang rapi (judul ##, poin -, bold **).\n"
                            "4. Jawab pertanyaan pengguna jika ada."
                        )
                        ai_response_text = await asyncio.to_thread(
                            get_multimodal_response,
                            prompt_multimodal,
                            raw_b64,
                            file_mime or "image/jpeg",
                        )
                    else:
                        extracted = extract_file_content(saved_path, file_name, file_bytes, file_info["category"])
                        caption = user_text if user_text else "Tolong deteksi jenis file ini, pahami, dan rangkum isinya untukku ya~"
                        prompt_file = (
                            f"Pengguna mengunggah berkas bernama '{file_name}' (Tipe: {file_info['description']}, Ukuran: {file_size_kb} KB).\n"
                            f"Pesan/pertanyaan pengguna: {caption}\n\n"
                            f"--- ISI BERKAS ---\n"
                            f"{extracted}\n"
                            f"--- AKHIR ISI BERKAS ---\n\n"
                            "Instruksi untuk Mooie:\n"
                            "1. Deteksi dan sebutkan jenis berkas apa ini kepada pengguna dengan ramah.\n"
                            "2. Pahami dan buatkan rangkuman isi berkas secara runtut, rapi, dan mudah dimengerti sesuai karakter manismu.\n"
                            "3. Gunakan markdown yang terstruktur rapi (judul ##, bullet -, bold **).\n"
                            "4. Jika pengguna menyertakan pertanyaan atau instruksi khusus tentang berkas tersebut, berikan solusinya secara jelas."
                        )
                        ai_response_text = await asyncio.to_thread(get_llm_response, prompt_file)

                    # Simpan informasi berkas ke memori cache persisten
                    add_file_memory(file_name, file_info["description"], ai_response_text)
                    refresh_system_prompt()

                except Exception as file_err:
                    print(f"Gagal memproses file upload: {file_err}")
                    ai_response_text = f"Aduh, maaf ya Kak... Mooie mengalami kendala saat membaca file '{file_name}': {file_err}"

            # -------------------------------------------------
            # 1. Fitur Request Session Token Fish Audio Agent
            # -------------------------------------------------
            elif user_text_lower in {"/get_voice_session", "/fish_session"}:
                try:
                    session_data = await asyncio.to_thread(create_fish_voice_session)
                    await websocket.send(json.dumps({
                        "type": "fish_session",
                        "status": "success",
                        "session_data": session_data,
                        "text": "Session Fish Audio Agent berhasil dibuat!",
                    }))
                    continue
                except Exception as err:
                    print(f"Error Fish Audio Session: {err}")
                    await websocket.send(json.dumps({
                        "type": "fish_session",
                        "status": "error",
                        "message": str(err),
                        "text": "Gagal membuat session voice agent dari Fish Audio.",
                    }))
                    continue

            # -------------------------------------------------
            # 2. Fitur Reset Memori & Clear Cache
            # -------------------------------------------------
            elif user_text_lower == "/reset":
                reset_conversation()
                ai_response_text = "Memori percakapan saat ini sudah direset ya!"

            elif user_text_lower == "/clear_cache":
                clear_cache()
                reset_conversation()
                ai_response_text = "Seluruh ingatan file dan riwayat cache Mooie sudah dibersihkan ya Kak!"

            # -------------------------------------------------
            # 3. Fitur Perintah Langsung (hanya perintah pendek <= 80 karakter)
            # -------------------------------------------------
            elif len(user_text_lower) <= 80 and re.search(r"\bkalkulator\b", user_text_lower) and re.search(r"\b(buka|jalankan|tunjukkan|start|open)\b", user_text_lower):
                ai_response_text = execute_system_command("kalkulator")

            elif len(user_text_lower) <= 80 and re.search(r"\b(cmd|terminal|command prompt)\b", user_text_lower) and re.search(r"\b(buka|jalankan|tunjukkan|start|open)\b", user_text_lower):
                ai_response_text = execute_system_command("cmd")

            elif len(user_text_lower) <= 80 and re.search(r"\byoutube\b", user_text_lower) and re.search(r"\b(buka|cari|tunjukkan|search|carikan|play)\b", user_text_lower):
                q = re.sub(r"\b(buka youtube|cari di youtube|cari|carikan|di youtube|youtube|tunjukkan|play)\b", "", user_text_lower).strip()
                ai_response_text = execute_system_command("youtube", q)

            elif len(user_text_lower) <= 80 and (re.search(r"\bgoogle\b", user_text_lower) or re.search(r"\bsearch\b|\bpencarian\b", user_text_lower)) and re.search(r"\b(buka|cari|tunjukkan|carikan|search di|go)\b", user_text_lower):
                q = re.sub(r"\b(buka google|cari di google|search di google|search|go|google|carikan|cari)\b", "", user_text_lower).strip()
                ai_response_text = execute_system_command("google", q)

            elif len(user_text_lower) <= 80 and re.search(r"\b(vscode|visual studio code)\b", user_text_lower) and re.search(r"\b(buka|open|start)\b", user_text_lower):
                save_and_open_vscode("script_waifu.py", "# Siap ngoding bersama Mooie!\n")
                ai_response_text = "VS Code sudah aku buka ya Kak~!"

            # -------------------------------------------------
            # 4. Percakapan Utama dengan AI Vibe-Combos
            #    Mendukung permintaan panjang komposit (misal analisis perjalanan lalu simpan)
            # -------------------------------------------------
            else:
                # LLM memproses seluruh konteks terlebih dahulu secara mendalam (di thread terpisah agar non-blocking)
                ai_response_text = await asyncio.to_thread(get_llm_response, user_text)

                # Cek apakah user juga meminta hasil ini disusun/disimpan ke file
                save_target = detect_composite_save_intent(user_text_lower)
                if save_target == "word":
                    try:
                        await asyncio.to_thread(save_and_open_word, "dokumen_waifu.docx", ai_response_text)
                        ai_response_text += "\n\n📄 *(Jadwal/dokumen ini juga sudah otomatis aku susun dan buka di Microsoft Word untukmu ya Kak!)*"
                    except Exception as e:
                        print(f"Gagal menyimpan ke word: {e}")
                elif save_target == "notepad":
                    try:
                        await asyncio.to_thread(save_and_open_notepad, "catatan_waifu.txt", ai_response_text)
                        ai_response_text += "\n\n📝 *(Catatan ini juga sudah otomatis aku buatkan dan buka di Notepad ya!)*"
                    except Exception as e:
                        print(f"Gagal menyimpan ke notepad: {e}")

            print(f"\nRespon AI (ID):\n{ai_response_text}\n", flush=True)

            # -------------------------------------------------
            # Translasi & Penyiapan Audio (Non-blocking)
            # Subtitle EN mempertahankan paragraf/judul asli
            # Voice TTS dibersihkan dari simbol & tanda baca (Fitur 6)
            # -------------------------------------------------
            english_text = await asyncio.to_thread(translate_to_english, ai_response_text)
            clean_english_voice = prepare_voice_text(english_text)

            expression = detect_expression(ai_response_text)

            # Sintesis audio Fish Audio MP3
            audio_base64 = await generate_speech_fish_audio(clean_english_voice)

            response_payload = {
                "type": "chat_response",
                "text": ai_response_text,
                "english_text": english_text,
                "expression": expression,
                "audio": audio_base64,
            }

            await websocket.send(json.dumps(response_payload))
            print(f"Respon terkirim (ekspresi: {expression}, audio: {len(audio_base64)} b64 chars)\n", flush=True)

    except websockets.exceptions.ConnectionClosedError:
        print("Client terputus.")
    except Exception as e:
        print(f"Error handler: {e}")


class AiohttpWsAdapter:
    """Adapter agar handler websocket yang sama bisa berjalan di aiohttp (port 8000)."""
    def __init__(self, ws):
        self._ws = ws

    async def send(self, data):
        await self._ws.send_str(data)

    def __aiter__(self):
        return self

    async def __anext__(self):
        msg = await self._ws.receive()
        if msg.type == web.WSMsgType.TEXT:
            return msg.data
        elif msg.type in (web.WSMsgType.CLOSE, web.WSMsgType.CLOSED, web.WSMsgType.CLOSING, web.WSMsgType.ERROR):
            raise StopAsyncIteration
        raise StopAsyncIteration


async def aiohttp_ws_route(request):
    """Endpoint WebSocket pada port 8000 (/ws) yang kompatibel dengan Cloudflare Tunnel."""
    ws = web.WebSocketResponse(max_msg_size=MAX_UPLOAD_BYTES, heartbeat=30.0)
    await ws.prepare(request)
    adapter = AiohttpWsAdapter(ws)
    await handle_client(adapter)
    return ws


STATIC_DIR = os.path.dirname(os.path.abspath(__file__))


async def index_handler(request):
    """Menyajikan file index.html pada root path."""
    return web.FileResponse(os.path.join(STATIC_DIR, "index.html"))


async def start_aiohttp_server(port=8000):
    """Menjalankan server web HTTP + WebSocket terpadu di port 8000."""
    app = web.Application()
    app.router.add_get('/ws', aiohttp_ws_route)
    app.router.add_get('/', index_handler)
    app.router.add_static('/', path=STATIC_DIR, show_index=True)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', port)
    await site.start()
    return runner


def get_local_ip():
    """Mendapatkan alamat IP lokal PC di jaringan WiFi."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


async def main():
    # Render.com menetapkan port dinamis melalui environment variable $PORT
    http_port = int(os.getenv("PORT", "8000"))
    await start_aiohttp_server(http_port)
    local_ip = get_local_ip()
    print("=" * 65)
    print("Mooie Virtual AI siap digunakan!")
    print(f"Server Port          : {http_port}")
    print(f"Browser PC lokal     : http://localhost:{http_port}")
    print(f"Browser HP (WiFi)    : http://{local_ip}:{http_port}")
    print(f"Cloudflare Tunnel    : cloudflared tunnel --url http://localhost:{http_port}")
    print("=" * 65)

    # Dedicated port 8765 untuk backward compatibility jika port berbeda
    ws_port = int(os.getenv("WS_PORT", "8765"))
    if ws_port != http_port:
        try:
            async with websockets.serve(
                handle_client,
                "0.0.0.0",
                ws_port,
                max_size=MAX_UPLOAD_BYTES,
                ping_interval=30,
                ping_timeout=60,
            ):
                await asyncio.get_running_loop().create_future()
        except Exception as e:
            print(f"Info: Port cadangan {ws_port} dilewati ({e})")
            await asyncio.get_running_loop().create_future()
    else:
        await asyncio.get_running_loop().create_future()


if __name__ == "__main__":
    asyncio.run(main())
