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
import sys
import threading
import time
from urllib.parse import unquote
import uuid
import websockets


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
from aiohttp import web

import modules.config as _config_mod
from modules.config import (
    PORT,
    WS_PORT,
    MAX_TEXT_CHARS,
    MAX_UPLOAD_BYTES,
    AUTO_DELETE_DAYS,
    ENABLE_SUBCONSCIOUS_IDLE,
    SUBCONSCIOUS_IDLE_MINUTES,
    SUBCONSCIOUS_MAX_BURST,
    WEEKLY_BACKUP_ENABLED,
    BACKUP_INTERVAL_DAYS,
    BACKUP_MAX_KEEP,
    BACKUP_DEST_DIR,
    PLAYWRIGHT_BROWSERS_PATH,
    BROWSER_PROFILE_DIR,
    BROWSER_EPHEMERAL,
    BROWSER_HEADLESS,
    BROWSER_ENGINE,
    BROWSER_KILLSWITCH_KEY,
    reload_runtime_config,
)
from skills import get_registry, SkillContext
from skills.backup import BackupSkill
from skills.browser import BrowserSkill, get_browser_killswitch
from skills.coding import CodingSkill
from skills.coding.preview import get_preview_manager
from modules.memory import (
    add_file_memory,
    clear_cache,
    generate_subconscious_thought,
    maybe_consolidate_memory,
)
from modules.db import (
    cleanup_old_database_data,
    set_session_state,
    get_session_state,
    STORAGE_SUBDIRS,
    record_interaction,
    add_journal_entry,
    get_chat_history,
    get_affection,
    get_top_preferences,
    get_journal_entries,
)
from modules.cleaner import (
    prepare_voice_text,
    extract_motion_tag,
    clean_for_display,
    SentenceStreamSplitter,
)
from modules.tts import generate_speech_fish_audio, translate_to_english, create_fish_voice_session
from modules.files import (
    save_uploaded_file,
    detect_file_info,
    extract_file_content,
)
from modules.llm import (
    get_llm_response,
    get_multimodal_response,
    stream_multimodal_response,
    reset_conversation,
    refresh_system_prompt,
)
from modules.automation import (
    save_and_open_notepad,
    save_and_open_word,
    save_and_open_vscode,
    open_folder_in_vscode,
    detect_coding_intent,
    execute_system_command,
    detect_composite_save_intent,
    detect_summary_document_request,
    generate_summary_download_file,
    detect_journal_export_request,
    build_journal_content,
    export_journal_file,
    detect_web_open_request,
    open_url_in_default_browser,
)
from modules.expressions import detect_expression
from modules.piano_intent import detect_piano_intent, handle_piano_request
from modules.stt import transcribe_audio_bytes

# Inisialisasi Skill Registry Terpadu (Pilar No. 1, 5, 8)
# Backup dan browser diinisialisasi terpisah agar kegagalan salah satu tidak
# membuat skill lainnya ikut tidak terdaftar.
skills_registry = get_registry()

try:
    backup_skill = BackupSkill(
        backup_dir=BACKUP_DEST_DIR,
        interval_days=BACKUP_INTERVAL_DAYS,
        max_keep=BACKUP_MAX_KEEP,
    )
    skills_registry.register(backup_skill)
except Exception as e:
    print(f"[Skills Init Warning] Skill backup gagal diinisialisasi: {e}")

try:
    browser_skill = BrowserSkill(
        profile_dir=BROWSER_PROFILE_DIR,
        browsers_path=PLAYWRIGHT_BROWSERS_PATH,
        ephemeral=BROWSER_EPHEMERAL,
        headless=BROWSER_HEADLESS,
        engine=BROWSER_ENGINE,
        killswitch_hotkey=BROWSER_KILLSWITCH_KEY,
    )
    skills_registry.register(browser_skill)
except Exception as e:
    print(f"[Skills Init Warning] Skill browser gagal diinisialisasi: {e}")

try:
    coding_skill = CodingSkill()
    skills_registry.register(coding_skill)
except Exception as e:
    print(f"[Skills Init Warning] Skill coding gagal diinisialisasi: {e}")

desktop_pet_clients = set()
web_clients = set()
desktop_pet_is_speaking = False

# Batas aman ukuran berkas hasil dekode base64 via WebSocket (15 MB)
MAX_DECODED_UPLOAD_BYTES = 15 * 1024 * 1024

# Pelacak Waktu Interaksi & Pikiran Bawah Sadar
last_interaction_timestamp = time.time()
last_thought_timestamp = 0.0
idle_thought_burst_count = 0


async def send_to_desktop_pets(payload: dict):
    """Mengirim respon animasi, audio, teks, dan motion HANYA ke Electron Desktop Pet."""
    message_str = json.dumps(payload)
    disconnected = set()
    for ws in list(desktop_pet_clients):
        try:
            await ws.send(message_str)
        except Exception:
            disconnected.add(ws)
    for ws in disconnected:
        desktop_pet_clients.discard(ws)


async def broadcast_thought(payload: dict):
    """Mengirim balon pikiran (thought bubble 💭) ke Desktop Pet dan Web Client tanpa memicu suara."""
    message_str = json.dumps(payload)
    disconnected = set()
    for ws in list(desktop_pet_clients | web_clients):
        try:
            await ws.send(message_str)
        except Exception:
            disconnected.add(ws)
    for ws in disconnected:
        desktop_pet_clients.discard(ws)
        web_clients.discard(ws)


async def _stream_web_chat_response(
    websocket,
    user_text: str,
    user_text_lower: str,
    cancel_event: threading.Event,
    is_local: bool = True,
):
    """Streaming LLM -> pemecah kalimat inkremental -> TTS Fish Audio paralel FIFO -> WebSocket Web.
    Menekan Time-To-First-Audio (TTFA) sehingga kalimat #1 langsung bersuara sementara kalimat
    berikutnya masih di-generate, sekaligus menjaga struktur paragraf/markdown tetap utuh.
    """
    stream_id = uuid.uuid4().hex[:10]
    loop = asyncio.get_running_loop()
    token_queue: asyncio.Queue = asyncio.Queue()
    tts_queue: asyncio.Queue = asyncio.Queue()

    await websocket.send(json.dumps({
        "type": "stream_start",
        "stream_id": stream_id,
    }))

    def _llm_producer():
        try:
            for tok in stream_multimodal_response(
                user_text,
                session_id="web_default",
                platform="web",
                user_id="web_user",
                user_name="User",
                max_tokens=4000,
                cancel_event=cancel_event,
            ):
                if cancel_event.is_set():
                    break
                loop.call_soon_threadsafe(token_queue.put_nowait, tok)
        except Exception as prod_err:
            if not cancel_event.is_set():
                print(f"[Web Stream] Producer error: {prod_err}")
        finally:
            loop.call_soon_threadsafe(token_queue.put_nowait, None)

    producer_thread = threading.Thread(target=_llm_producer, daemon=True)
    producer_thread.start()

    sent_audio_chunks = 0
    total_audio_chars = 0

    async def _audio_sender():
        nonlocal sent_audio_chunks, total_audio_chars
        while True:
            item = await tts_queue.get()
            if item is None:
                break
            seq_idx, tts_task, chunk_motion, chunk_expr = item
            if cancel_event.is_set():
                if not tts_task.done():
                    tts_task.cancel()
                continue
            try:
                audio_b64 = await tts_task
            except asyncio.CancelledError:
                continue
            except Exception as tts_err:
                print(f"[Web Stream] TTS chunk #{seq_idx} error: {tts_err}")
                continue
            if audio_b64 and not cancel_event.is_set():
                sent_audio_chunks += 1
                total_audio_chars += len(audio_b64)
                await websocket.send(json.dumps({
                    "type": "stream_audio",
                    "stream_id": stream_id,
                    "seq": seq_idx,
                    "audio": audio_b64,
                    "motion": chunk_motion,
                    "expression": chunk_expr,
                }))

    audio_sender_task = asyncio.create_task(_audio_sender())

    splitter = SentenceStreamSplitter()
    raw_chunks = []
    primary_motion = "talk"
    primary_expr = "relaxed"
    seq = 0
    last_text_push = 0.0
    last_pushed_display = ""

    def _enqueue_sentence_tts(sentence_text: str):
        nonlocal seq, primary_motion, primary_expr
        if cancel_event.is_set():
            return
        _, s_motion = extract_motion_tag(sentence_text)
        if s_motion != "talk":
            primary_motion = s_motion
        eff_motion = s_motion if s_motion != "talk" else primary_motion
        s_expr = detect_expression(sentence_text)
        if s_expr and s_expr != "relaxed":
            primary_expr = s_expr
        eff_expr = s_expr if s_expr != "relaxed" else primary_expr

        voice_chunk = prepare_voice_text(sentence_text, motion_tag=eff_motion)
        if not voice_chunk:
            return
        tts_task = asyncio.create_task(
            generate_speech_fish_audio(voice_chunk, motion_tag=eff_motion)
        )
        tts_queue.put_nowait((seq, tts_task, eff_motion, eff_expr))
        seq += 1

    try:
        while True:
            token = await token_queue.get()
            if token is None:
                break
            if cancel_event.is_set():
                break

            raw_chunks.append(token)
            sentences = splitter.feed(token)
            for sent in sentences:
                _enqueue_sentence_tts(sent)

            now = time.monotonic()
            if sentences or (now - last_text_push) >= 0.075:
                partial_raw = "".join(raw_chunks)
                # Hindari tag setengah jadi ("[motion: play") berkedip di balon chat
                safe_partial = re.sub(r"\[[^\]]*$", "", partial_raw)
                _, cur_motion = extract_motion_tag(safe_partial)
                if cur_motion != "talk":
                    primary_motion = cur_motion
                cur_expr = detect_expression(safe_partial)
                if cur_expr != "relaxed":
                    primary_expr = cur_expr
                partial_display = clean_for_display(safe_partial)
                if partial_display and partial_display != last_pushed_display:
                    last_pushed_display = partial_display
                    last_text_push = now
                    await websocket.send(json.dumps({
                        "type": "stream_text",
                        "stream_id": stream_id,
                        "text": partial_display,
                        "expression": primary_expr,
                        "motion": primary_motion,
                    }))

        # Flush sisa buffer kalimat terakhir untuk TTS
        if not cancel_event.is_set():
            tail = splitter.flush()
            if tail:
                _enqueue_sentence_tts(tail)

        await tts_queue.put(None)

        if cancel_event.is_set():
            await audio_sender_task
            return

        ai_response_text = "".join(raw_chunks).strip()
        if not ai_response_text:
            ai_response_text = "Maaf, serverku lagi agak padat nih... Boleh coba tanya sekali lagi ya?"

        # Cek apakah user juga meminta hasil ini disusun/disimpan ke file (HANYA di mesin lokal)
        save_target = detect_composite_save_intent(user_text_lower) if is_local else ""
        if save_target == "word":
            try:
                await asyncio.to_thread(save_and_open_word, "dokumen_waifu.docx", ai_response_text)
                ai_response_text += "\n\n*(Jadwal/dokumen ini juga sudah otomatis aku susun dan buka di Microsoft Word)*"
            except Exception as e:
                print(f"Gagal menyimpan ke word: {e}")
        elif save_target == "notepad":
            try:
                await asyncio.to_thread(save_and_open_notepad, "catatan_waifu.txt", ai_response_text)
                ai_response_text += "\n\n*(Catatan ini juga sudah otomatis aku buatkan dan buka di Notepad ya!)*"
            except Exception as e:
                print(f"Gagal menyimpan ke notepad: {e}")

        _, motion_tag = extract_motion_tag(ai_response_text)
        clean_display_text = clean_for_display(ai_response_text)
        expression = detect_expression(ai_response_text)

        # Jalankan translasi bahasa Inggris paralel saat audio chunk terakhir masih dikirim
        translate_task = asyncio.create_task(asyncio.to_thread(translate_to_english, clean_display_text))
        await audio_sender_task
        english_text = await translate_task

        if cancel_event.is_set():
            return

        print("=" * 65)
        print(f"[Mooie] [Web Stream Lengkap & Semua Tag]:\n{ai_response_text}")
        print(f"-> Tag Gerakan (Avatar): [{motion_tag}]")
        print(f"-> Ekspresi Wajah (VRM) : [{expression}]")
        print(f"-> Audio Stream Chunks : {sent_audio_chunks} chunk ({total_audio_chars} b64 chars)")
        print("=" * 65, flush=True)

        await websocket.send(json.dumps({
            "type": "stream_end",
            "stream_id": stream_id,
            "text": clean_display_text,
            "english_text": english_text,
            "expression": expression,
            "motion": motion_tag,
        }))

        # Catat interaksi pengguna ke Affection Meter & Journal
        try:
            record_interaction(user_id="web_user", platform="web", amount=1)
            if len(user_text) >= 10:
                add_journal_entry(
                    summary=f"Membahas: {user_text[:80]} -> {clean_display_text[:120]}",
                    topics="obrolan web",
                    mood=expression or "relaxed",
                )
                maybe_consolidate_memory()
        except Exception:
            pass
    except asyncio.CancelledError:
        cancel_event.set()
        await tts_queue.put(None)
        audio_sender_task.cancel()
        try:
            await audio_sender_task
        except (asyncio.CancelledError, Exception):
            pass
        raise


async def handle_client(websocket, is_local: bool = True):
    global desktop_pet_is_speaking
    print(f"Client terhubung ke server WebSocket! (is_local={is_local})")
    active_turn_task = None
    active_cancel_event = None

    async def _cancel_active_turn(notify_client: bool = False):
        nonlocal active_turn_task, active_cancel_event
        was_running = active_turn_task is not None and not active_turn_task.done()
        if active_cancel_event is not None:
            active_cancel_event.set()
        if was_running:
            active_turn_task.cancel()
            try:
                await active_turn_task
            except (asyncio.CancelledError, Exception):
                pass
        active_turn_task = None
        active_cancel_event = None
        if notify_client and was_running:
            try:
                await websocket.send(json.dumps({"type": "stop"}))
            except Exception:
                pass

    async def _run_turn(data: dict, cancel_event: threading.Event):
        try:
            voice_audio = data.get("voice_audio")
            user_text = data.get("text", "").strip()
            file_payload = data.get("file")

            # Perbarui penanda waktu interaksi aktif
            global last_interaction_timestamp, idle_thought_burst_count
            last_interaction_timestamp = time.time()
            idle_thought_burst_count = 0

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
                        # Beritahu HANYA client yang bertanya hasil transkripsi suaranya
                        await websocket.send(json.dumps({
                            "type": "stt_result",
                            "text": user_text,
                        }))
                except Exception as stt_err:
                    print(f"Error transkripsi voice_audio: {stt_err}")

            if not user_text and not file_payload:
                return

            # Batas keamanan panjang teks pesan
            if len(user_text) > MAX_TEXT_CHARS:
                user_text = user_text[:MAX_TEXT_CHARS] + " ...[pesan dipotong]"

            user_text_lower = user_text.lower()
            print(f"\nPesan dari user: {user_text}" + (f" [File: {file_payload.get('name')}]" if file_payload else ""), flush=True)

            download_payload = None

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
                    if len(file_bytes) > MAX_DECODED_UPLOAD_BYTES:
                        raise ValueError(
                            f"Ukuran berkas melebihi batas aman ({MAX_DECODED_UPLOAD_BYTES // (1024 * 1024)} MB)."
                        )
                    file_info = detect_file_info(file_name, file_mime)
                    saved_path = save_uploaded_file(
                        file_name,
                        file_bytes,
                        mime_type=file_mime,
                        uploader_id="web_user",
                        platform="web",
                    )
                    file_size_kb = max(1, len(file_bytes) // 1024)

                    print(f"File diterima: {file_name} ({file_info['description']}, {file_size_kb} KB) -> {saved_path}")

                    extracted_for_memory = ""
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
                            "web_default",
                            "web",
                            "web_user",
                            "User",
                        )
                    else:
                        extracted = extract_file_content(saved_path, file_name, file_bytes, file_info["category"])
                        extracted_for_memory = extracted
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
                        ai_response_text = await asyncio.to_thread(
                            get_llm_response,
                            prompt_file,
                            "web_default",
                            "web",
                            "web_user",
                            "User",
                        )

                    # Simpan informasi berkas ke memori cache persisten & files.db
                    add_file_memory(
                        file_name,
                        file_info["description"],
                        ai_response_text,
                        extracted_text=extracted_for_memory,
                    )
                    refresh_system_prompt("web_default")

                    # Simpan konteks rangkuman sesi untuk fitur download on-demand jika sewaktu-waktu diminta
                    set_session_state("web_default", "last_summary_text", ai_response_text)
                    set_session_state("web_default", "last_summary_source", file_name)

                except Exception as file_err:
                    print(f"Gagal memproses file upload: {file_err}")
                    ai_response_text = f"Aduh, maaf ... Mooie mengalami kendala saat membaca file '{file_name}': {file_err}"

            # -------------------------------------------------
            # 1. Fitur Request Session Token Fish Audio Agent (Hanya Lokal)
            # -------------------------------------------------
            elif user_text_lower in {"/get_voice_session", "/fish_session"}:
                if not is_local:
                    await websocket.send(json.dumps({
                        "type": "fish_session",
                        "status": "error",
                        "message": "Akses sesi suara hanya tersedia di mesin lokal.",
                        "text": "Maaf ya, sesi suara Fish Audio hanya bisa dibuat langsung dari komputer lokal.",
                    }))
                    return
                try:
                    session_data = await asyncio.to_thread(create_fish_voice_session)
                    await websocket.send(json.dumps({
                        "type": "fish_session",
                        "status": "success",
                        "session_data": session_data,
                        "text": "Session Fish Audio Agent berhasil dibuat!",
                    }))
                    return
                except Exception as err:
                    print(f"Error Fish Audio Session: {err}")
                    await websocket.send(json.dumps({
                        "type": "fish_session",
                        "status": "error",
                        "message": str(err),
                        "text": "Gagal membuat session voice agent dari Fish Audio.",
                    }))
                    return

            # -------------------------------------------------
            # 2. Fitur Reset Memori & Clear Cache
            # -------------------------------------------------
            elif user_text_lower == "/reset":
                reset_conversation()
                ai_response_text = "Memori percakapan saat ini sudah direset ya!"

            elif user_text_lower == "/clear_cache":
                if not is_local:
                    ai_response_text = "Maaf ya, perintah pembersihan cache hanya bisa dijalankan dari komputer lokal."
                else:
                    clear_cache()
                    reset_conversation()
                    ai_response_text = "Seluruh ingatan file dan riwayat cache Mooie sudah dibersihkan ya!"

            elif user_text_lower == "/thought":
                thought_text = generate_subconscious_thought(session_id="web_default")
                thought_payload = {
                    "type": "thought",
                    "text": thought_text,
                    "duration": 5000,
                    "motion": "thinking",
                }
                await broadcast_thought(thought_payload)
                ai_response_text = f"💭 *Mooie melamun dalam hati:*\n\n\"{thought_text}\""

            # -------------------------------------------------
            # 2.2. Fitur Coding Agent & Review-First Flow (Hanya Lokal)
            # Contoh: /code buatkan aplikasi todo list
            # Atau bahasa alami: "Mooie buatkan saya codingan website portofolio di drive D folder testing vscode"
            # -------------------------------------------------
            elif (user_text_lower.startswith("/code ") or
                  user_text_lower.startswith("/project ") or
                  detect_coding_intent(user_text)):
                if not is_local:
                    ai_response_text = "Maaf ya, fitur Coding Agent hanya bisa dijalankan dari komputer lokal demi keamanan."
                else:
                    intent = detect_coding_intent(user_text) if not user_text_lower.startswith(("/", "project ")) else None
                    if intent:
                        coding_prompt = intent["prompt"]
                        project_name = intent["project_name"]
                        target_lang = intent["language"]
                        open_vscode = intent["open_vscode"]
                    else:
                        coding_prompt = user_text.split(" ", 1)[1].strip()
                        project_name = "default_project"
                        target_lang = None
                        open_vscode = False

                    cskill = skills_registry.get("coding")
                    if cskill:
                        plan_res = await asyncio.to_thread(
                            cskill.execute,
                            SkillContext(caller="chat", is_admin=True),
                            action="plan",
                            project_name=project_name,
                            prompt=coding_prompt,
                            language=target_lang,
                        )
                        if plan_res.success:
                            files_preview = ", ".join(f["rel_path"] for f in plan_res.data.get("staged_files", []))
                            proj_path = f"workspace/projects/{plan_res.data.get('project_name')}"
                            extra_hint = " (dan langsung aku bukakan di VS Code)" if open_vscode else ""
                            proj_abs_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), proj_path)
                            ai_response_text = (
                                f"[motion: explain] Aku sudah membuatkan rancangan proyek untukmu di `{proj_path}`!\n\n"
                                f"- **Proyek**: `{plan_res.data.get('project_name')}`\n"
                                f"- **Bahasa**: {plan_res.data.get('language')}\n"
                                f"- **Lokasi Aman**: `{proj_abs_path}`\n"
                                f"- **Berkas yang distage**: {files_preview}\n\n"
                                f"Ketik `/apply` untuk menyetujui penerapan berkas ke workspace{extra_hint}."
                            )
                            plan_data = dict(plan_res.data)
                            plan_data["open_vscode"] = open_vscode
                            set_session_state("web_default", "pending_coding_plan", plan_data)
                        else:
                            ai_response_text = f"[motion: shy] Gagal menyusun rancangan: {plan_res.error}"
                    else:
                        ai_response_text = "Skill coding belum aktif."

            # -------------------------------------------------
            # 2.3. Piano Virtual (Hanya Lokal)
            # -------------------------------------------------
            elif detect_piano_intent(user_text):
                if not is_local:
                    ai_response_text = "Maaf ya, kontrol piano virtual hanya bisa dijalankan dari komputer lokal."
                else:
                    # LLM transkripsi lagu bisa makan sampai 25s; jangan blokir event loop.
                    ai_response_text = await asyncio.to_thread(handle_piano_request, user_text) or ""

            elif user_text_lower in {"/apply", "/apply_plan", "terapkan proyek", "apply proyek"}:
                if not is_local:
                    ai_response_text = "Maaf ya, penerapan rancangan kode hanya bisa dilakukan dari komputer lokal."
                else:
                    pending_plan = get_session_state("web_default", "pending_coding_plan")
                    if pending_plan and pending_plan.get("staged_files"):
                        cskill = skills_registry.get("coding")
                        proj_name = pending_plan.get("project_name", "default_project")
                        apply_res = await asyncio.to_thread(
                            cskill.execute,
                            SkillContext(caller="chat", is_admin=True),
                            action="apply",
                            project_name=proj_name,
                            staged_files=pending_plan.get("staged_files", []),
                            approve_risky=False,
                        )
                        if apply_res.success:
                            val_msg = apply_res.data.get("validation", {}).get("message", "Validasi sukses.")
                            from skills.coding.workspace import ProjectWorkspace
                            ws_obj = ProjectWorkspace(proj_name, root_dir=cskill.workspace_root)
                            ws_root_real = os.path.realpath(cskill.workspace_root)
                            proj_dir_real = os.path.realpath(ws_obj.root_path)
                            vscode_msg = ""
                            if pending_plan.get("open_vscode"):
                                try:
                                    in_jail = os.path.commonpath([ws_root_real, proj_dir_real]) == ws_root_real
                                except ValueError:
                                    in_jail = False
                                if in_jail:
                                    opened = open_folder_in_vscode(proj_dir_real)
                                    vscode_msg = "\n\n📂 Folder proyek sudah aku buka langsung di VS Code ya!" if opened else ""
                            ai_response_text = (
                                f"[motion: yay] Berkas berhasil diterapkan ke `workspace/projects/{ws_obj.project_name}`!\n"
                                f"Hasil validasi otomatis: {val_msg}{vscode_msg}"
                            )
                            set_session_state("web_default", "pending_coding_plan", None)
                        else:
                            ai_response_text = f"[motion: pout] Gagal menerapkan berkas: {apply_res.error}"
                    else:
                        ai_response_text = "Tidak ada rancangan kode yang sedang menunggu persetujuan (/code <permintaan>)."

            # -------------------------------------------------
            # 2.5. Permintaan Dokumen Rangkuman On-Demand (Download .docx)
            # Contoh: "iya buatkan ringkasannya", "buatkan ringkasannya", "iya tolong"
            # -------------------------------------------------
            elif get_session_state("web_default", "last_summary_text") and detect_summary_document_request(user_text_lower):
                last_summary = get_session_state("web_default", "last_summary_text")
                source_name = get_session_state("web_default", "last_summary_source") or "Dokumen"
                try:
                    out_path, dl_name, dl_url = await asyncio.to_thread(
                        generate_summary_download_file,
                        last_summary,
                        source_name,
                    )
                    ai_response_text = (
                        f"Siap! Berkas Word untuk rangkuman **{source_name}** sudah selesai aku buatkan. "
                        f"Kamu bisa langsung mengunduhnya lewat tombol di bawah ini ya! 🌸"
                    )
                    download_payload = {
                        "url": dl_url,
                        "filename": dl_name,
                    }
                except Exception as dl_err:
                    print(f"Error generate summary docx: {dl_err}")
                    ai_response_text = f"Aduh, maaf... Ada kendala saat menyusun berkas Word: {dl_err}"

            # -------------------------------------------------
            # 2.7. Permintaan Ekspor Jurnal / Catatan Harian (Folder Terpisah)
            # Contoh: "buatkan catatan harian minggu ini", "ekspor jurnal bulanan"
            # -------------------------------------------------
            elif detect_journal_export_request(user_text_lower):
                period = detect_journal_export_request(user_text_lower)
                try:
                    content, label = build_journal_content(period)
                    # Simpan berkas Word (.docx) di folder terpisah storage/journals/{YYYY-MM}/
                    fp, fn = await asyncio.to_thread(export_journal_file, content, label, "docx")
                    # Buatkan juga versi .txt pendamping
                    await asyncio.to_thread(export_journal_file, content, label, "txt")
                    ai_response_text = (
                        f"Aku sudah rangkumkan buku harian kita ke berkas **{fn}** di folder khusus "
                        f"`storage/journals/` ya! Catatan ini berisi rekap momen dan topik yang kita lewati bersama~ 📖✨"
                    )
                except Exception as je:
                    print(f"Error ekspor jurnal: {je}")
                    ai_response_text = f"Aduh, ada kendala saat menyusun jurnal harian: {je}"

            # -------------------------------------------------
            # 2.8. Buka Website / Link (Brave atau browser default - Hanya Lokal)
            # Contoh: "buka website google", "buka situs github.com"
            # -------------------------------------------------
            elif len(user_text_lower) <= 200 and detect_web_open_request(user_text):
                if not is_local:
                    ai_response_text = "Maaf ya, membuka browser di komputer host hanya tersedia untuk akses lokal."
                else:
                    web_url = detect_web_open_request(user_text)
                    ai_response_text = await asyncio.to_thread(open_url_in_default_browser, web_url)

            # -------------------------------------------------
            # 3. Fitur Perintah Langsung (hanya perintah pendek <= 80 karakter & Hanya Lokal)
            # -------------------------------------------------
            elif len(user_text_lower) <= 80 and re.search(r"\bkalkulator\b", user_text_lower) and re.search(r"\b(buka|jalankan|tunjukkan|start|open)\b", user_text_lower):
                if not is_local:
                    ai_response_text = "Maaf ya, perintah aplikasi sistem hanya bisa dijalankan dari komputer lokal."
                else:
                    ai_response_text = execute_system_command("kalkulator")

            elif len(user_text_lower) <= 80 and re.search(r"\b(cmd|terminal|command prompt)\b", user_text_lower) and re.search(r"\b(buka|jalankan|tunjukkan|start|open)\b", user_text_lower):
                if not is_local:
                    ai_response_text = "Maaf ya, perintah aplikasi sistem hanya bisa dijalankan dari komputer lokal."
                else:
                    ai_response_text = execute_system_command("cmd")

            elif len(user_text_lower) <= 80 and re.search(r"\byoutube\b", user_text_lower) and re.search(r"\b(buka|cari|tunjukkan|search|carikan|play)\b", user_text_lower):
                if not is_local:
                    ai_response_text = "Maaf ya, membuka YouTube di komputer host hanya bisa dilakukan dari akses lokal."
                else:
                    q = re.sub(r"\b(buka youtube|cari di youtube|cari|carikan|di youtube|youtube|tunjukkan|play)\b", "", user_text_lower).strip()
                    ai_response_text = execute_system_command("youtube", q)

            elif len(user_text_lower) <= 80 and (re.search(r"\bgoogle\b", user_text_lower) or re.search(r"\bsearch\b|\bpencarian\b", user_text_lower)) and re.search(r"\b(buka|cari|tunjukkan|carikan|search di|go)\b", user_text_lower):
                if not is_local:
                    ai_response_text = "Maaf ya, membuka Google di komputer host hanya bisa dilakukan dari akses lokal."
                else:
                    q = re.sub(r"\b(buka google|cari di google|search di google|search|go|google|carikan|cari)\b", "", user_text_lower).strip()
                    ai_response_text = execute_system_command("google", q)

            elif len(user_text_lower) <= 80 and re.search(r"\b(vscode|visual studio code)\b", user_text_lower) and re.search(r"\b(buka|open|start)\b", user_text_lower):
                if not is_local:
                    ai_response_text = "Maaf ya, membuka VS Code hanya bisa dijalankan dari komputer lokal."
                else:
                    save_and_open_vscode("script_waifu.py", "# Siap ngoding bersama Mooie!\n")
                    ai_response_text = "VS Code sudah aku buka ya~!"

            # -------------------------------------------------
            # 4. Percakapan Utama dengan AI Vibe-Combos (Streaming LLM -> Parallel FIFO TTS)
            #    Mendukung permintaan panjang komposit (misal analisis perjalanan lalu simpan)
            # -------------------------------------------------
            else:
                await _stream_web_chat_response(websocket, user_text, user_text_lower, cancel_event, is_local=is_local)
                return

            # -------------------------------------------------
            # Ekstraksi Tag Motion, Translasi & Penyiapan Audio (Non-blocking)
            # Tag [motion: ...] dipisahkan agar subtitle & suara bersih
            # -------------------------------------------------
            _, motion_tag = extract_motion_tag(ai_response_text)
            clean_display_text = clean_for_display(ai_response_text)
            english_text = await asyncio.to_thread(translate_to_english, clean_display_text)
            clean_voice = prepare_voice_text(clean_display_text, motion_tag=motion_tag)
            expression = detect_expression(ai_response_text)

            print("=" * 65)
            print(f"[Mooie] [Respon Lengkap & Semua Tag]:\n{ai_response_text}")
            print(f"-> Tag Gerakan (Avatar): [{motion_tag}]")
            print(f"-> Ekspresi Wajah (VRM) : [{expression}]")
            print(f"-> Tag Suara (TTS)     : {clean_voice.split()[0] if clean_voice.startswith('[') else '[auto]'}")
            print("=" * 65, flush=True)

            # Sintesis audio Fish Audio MP3 (dengan prosody dinamis)
            audio_base64 = await generate_speech_fish_audio(clean_voice, motion_tag=motion_tag)

            if cancel_event.is_set():
                return

            response_payload = {
                "type": "chat_response",
                "text": clean_display_text,
                "english_text": english_text,
                "expression": expression,
                "motion": motion_tag,
                "audio": audio_base64,
            }
            if download_payload:
                response_payload["download_file"] = download_payload

            # Catat interaksi pengguna ke Affection Meter & Journal
            try:
                record_interaction(user_id="web_user", platform="web", amount=1)
                # Catat rangkuman topik singkat ke daily journal jika teks bermakna
                if len(user_text) >= 10:
                    add_journal_entry(
                        summary=f"Membahas: {user_text[:80]} -> {clean_display_text[:120]}",
                        topics="obrolan web",
                        mood=expression or "relaxed",
                    )
                    maybe_consolidate_memory()
            except Exception:
                pass

            # PERMINTAAN DARI WEB -> Respon (audio, teks, motion) HANYA dikirim ke web client yang bertanya!
            # TIDAK dikirim ke Desktop Pet agar tidak muncul caption/suara yang tidak diinginkan di desktop pet.
            await websocket.send(json.dumps(response_payload))
            print(f"Respon terkirim ke Web client (ekspresi: {expression}, motion: {motion_tag}, audio: {len(audio_base64)} b64 chars)\n", flush=True)
        except asyncio.CancelledError:
            cancel_event.set()
            raise
        except Exception as turn_err:
            print(f"Error _run_turn: {turn_err}")

    try:
        async for message in websocket:
            data = json.loads(message)

            # Registrasi jenis client (Web vs Desktop Pet)
            msg_type = data.get("type")
            if msg_type == "pet_status":
                if is_local:
                    desktop_pet_is_speaking = bool(data.get("is_speaking", False))
                continue

            if msg_type == "register":
                client_id = data.get("client")
                if client_id == "desktop_pet":
                    if not is_local:
                        try:
                            await websocket.send(json.dumps({
                                "type": "error",
                                "message": "Registrasi desktop_pet hanya diizinkan dari mesin lokal.",
                            }))
                        except Exception:
                            pass
                        continue
                    desktop_pet_clients.add(websocket)
                    web_clients.discard(websocket)
                    print("Pendaftaran: DESKTOP PET (Electron) siap menerima reaksi GameWatcher.")
                else:
                    web_clients.add(websocket)
                    desktop_pet_clients.discard(websocket)
                    print("Pendaftaran: WEB BROWSER siap berinteraksi langsung.")
                continue

            # Sinyal barge-in / hentikan ucapan aktif dari Web Client
            if msg_type == "stop":
                await _cancel_active_turn(notify_client=False)
                try:
                    await websocket.send(json.dumps({"type": "stop"}))
                except Exception:
                    pass
                continue

            # Jika client belum terdaftar tetapi mengirim chat, masukkan ke web_clients
            if websocket not in desktop_pet_clients:
                web_clients.add(websocket)

            # Hentikan giliran streaming sebelumnya (instant barge-in) sebelum memproses pesan baru
            await _cancel_active_turn(notify_client=True)
            active_cancel_event = threading.Event()
            active_turn_task = asyncio.create_task(_run_turn(data, active_cancel_event))

    except websockets.exceptions.ConnectionClosedError:
        print("Client terputus.")
    except Exception as e:
        print(f"Error handler: {e}")
    finally:
        await _cancel_active_turn(notify_client=False)
        desktop_pet_clients.discard(websocket)
        web_clients.discard(websocket)
        print(f"Koneksi WebSocket ditutup. Sisa Desktop Pet: {len(desktop_pet_clients)}, Web: {len(web_clients)}")


class AiohttpWsAdapter:
    """Adapter agar handler websocket yang sama bisa berjalan di aiohttp (port 8000)."""
    def __init__(self, ws):
        self._ws = ws

    async def send(self, data):
        if not self._ws.closed:
            await self._ws.send_str(data)

    def __aiter__(self):
        return self

    async def __anext__(self):
        while True:
            msg = await self._ws.receive()
            if msg.type == web.WSMsgType.TEXT:
                return msg.data
            elif msg.type in (web.WSMsgType.CLOSE, web.WSMsgType.CLOSED, web.WSMsgType.CLOSING, web.WSMsgType.ERROR):
                raise StopAsyncIteration
            # Abaikan ping/pong/binary lain dan tunggu teks berikutnya


async def aiohttp_ws_route(request):
    """Endpoint WebSocket pada port 8000 (/ws) yang kompatibel dengan Cloudflare Tunnel."""
    is_local = _is_local_request(request)
    ws = web.WebSocketResponse(max_msg_size=MAX_UPLOAD_BYTES, heartbeat=30.0)
    await ws.prepare(request)
    adapter = AiohttpWsAdapter(ws)
    await handle_client(adapter, is_local=is_local)
    return ws


STATIC_DIR = os.path.dirname(os.path.abspath(__file__))


def _make_public_file_handler(filename: str):
    """Handler berkas statis tunggal eksplisit (mengembalikan 404 jika tidak ada di disk)."""
    target_path = os.path.realpath(os.path.join(STATIC_DIR, filename))
    static_root = os.path.realpath(STATIC_DIR)

    async def _file_handler(request):
        try:
            in_root = os.path.commonpath([static_root, target_path]) == static_root
        except ValueError:
            in_root = False
        if not in_root or not os.path.isfile(target_path):
            return web.Response(status=404, text="Not Found")
        return web.FileResponse(target_path)

    return _file_handler


index_handler = _make_public_file_handler("index.html")


async def download_handler(request):
    """Menyajikan berkas unduhan rangkuman dokumen (.docx) secara aman dari storage/documents/."""
    filename = request.match_info.get("filename", "") or ""
    if (
        not filename
        or "/" in filename
        or "\\" in filename
        or ".." in filename
        or "\x00" in filename
        or filename.startswith(".")
    ):
        return web.Response(text="Nama berkas tidak valid.", status=400)

    safe_name = os.path.basename(filename)
    if not safe_name or safe_name in {".", ".."} or safe_name.startswith("."):
        return web.Response(text="Nama berkas tidak valid.", status=400)

    docs_dir_real = os.path.realpath(STORAGE_SUBDIRS["documents"])
    filepath_real = os.path.realpath(os.path.join(docs_dir_real, safe_name))
    try:
        inside_docs = os.path.commonpath([docs_dir_real, filepath_real]) == docs_dir_real and filepath_real != docs_dir_real
    except ValueError:
        inside_docs = False

    if not inside_docs or not os.path.isfile(filepath_real):
        return web.Response(text="Berkas unduhan tidak ditemukan atau telah kedaluwarsa.", status=404)

    header_safe_name = re.sub(r'[\r\n"\\;\x00-\x1f\x7f]', "_", safe_name) or "download.bin"
    return web.FileResponse(
        filepath_real,
        headers={
            "Content-Disposition": f'attachment; filename="{header_safe_name}"'
        },
    )


async def gamewatcher_speak_handler(request):
    """Endpoint HTTP POST lokal untuk menerima respon dari GameWatcher dan meneruskannya khusus ke Desktop Pet."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        global last_interaction_timestamp, idle_thought_burst_count, desktop_pet_is_speaking
        last_interaction_timestamp = time.time()
        idle_thought_burst_count = 0
        data = await request.json()
        payload = {
            "type": "chat_response",
            "text": data.get("text", ""),
            "english_text": data.get("english_text", ""),
            "expression": data.get("expression", "relaxed"),
            "motion": data.get("motion", "talk"),
            "audio": data.get("audio", ""),
        }
        if "pose" in data:
            payload["pose"] = data["pose"]
        if "bones" in data:
            payload["bones"] = data["bones"]
        if "duration" in data:
            payload["duration"] = data["duration"]
        if "weight" in data:
            payload["weight"] = data["weight"]

        if payload.get("audio"):
            desktop_pet_is_speaking = True

        await send_to_desktop_pets(payload)
        delivered_count = len(desktop_pet_clients)
        print(f"[GameWatcher -> Desktop Pet] Respon diteruskan ke {delivered_count} pet (motion: {payload['motion']}, audio: {len(payload['audio'])} b64 chars)")
        return web.json_response({"status": "ok", "delivered_to": delivered_count})
    except Exception as e:
        print(f"Error gamewatcher_speak_handler: {e}")
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def gamewatcher_stop_handler(request):
    """Endpoint HTTP POST lokal untuk interupsi instan (Instant Barge-in) pada Desktop Pet."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        global desktop_pet_is_speaking
        desktop_pet_is_speaking = False
        await send_to_desktop_pets({"type": "stop"})
        return web.json_response({"status": "ok", "action": "stopped"})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def pet_status_handler(request):
    """Endpoint HTTP GET lokal untuk memeriksa status apakah Desktop Pet sedang memutar audio."""
    if not _is_local_request(request):
        return _forbidden_response()
    return web.json_response({
        "status": "ok",
        "is_speaking": desktop_pet_is_speaking,
        "clients": len(desktop_pet_clients),
    })


async def pet_avatar_handler(request):
    """Endpoint HTTP POST lokal untuk mengganti kostum avatar Desktop Pet."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        data = await request.json()
        avatar = data.get("avatar", "main")
        payload = {"type": "switch_avatar", "avatar": avatar}
        await send_to_desktop_pets(payload)
        return web.json_response({"status": "ok", "avatar": avatar, "delivered_to": len(desktop_pet_clients)})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def pet_clickthrough_handler(request):
    """Endpoint HTTP POST lokal untuk toggle mode tembus pandang Desktop Pet."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        data = await request.json() if request.can_read_body else {}
        action = data.get("action", "toggle")
        payload = {"type": "toggle_clickthrough", "action": action}
        await send_to_desktop_pets(payload)
        return web.json_response({"status": "ok", "action": action, "delivered_to": len(desktop_pet_clients)})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def pet_pose_handler(request):
    """Endpoint HTTP POST lokal untuk manipulasi langsung tulang 3D VRM Desktop Pet."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        data = await request.json()
        pose = data.get("pose") or data.get("bones")
        duration = data.get("duration", 3.0)
        weight = data.get("weight", 1.0)
        payload = {
            "type": "set_pose",
            "pose": pose,
            "duration": duration,
            "weight": weight,
        }
        await send_to_desktop_pets(payload)
        return web.json_response({"status": "ok", "delivered_to": len(desktop_pet_clients)})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def pet_thought_handler(request):
    """Endpoint HTTP POST lokal untuk memicu balon pikiran (thought bubble 💭) pada Desktop Pet & Web."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        data = await request.json() if request.can_read_body else {}
        text = data.get("text") or generate_subconscious_thought(session_id="web_default")
        duration = data.get("duration", 5000)
        motion = data.get("motion", "thinking")
        expression = data.get("expression", "relaxed")
        payload = {
            "type": "thought",
            "text": text,
            "duration": duration,
            "motion": motion,
            "expression": expression,
        }
        await broadcast_thought(payload)
        return web.json_response({
            "status": "ok",
            "text": text,
            "delivered_to": len(desktop_pet_clients) + len(web_clients),
        })
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def health_handler(request):
    """Endpoint healthcheck untuk GameWatcher dan script launcher."""
    return web.json_response({
        "status": "ok",
        "app": "Mooie Server",
        "port": 8000,
        "pet_clients": len(desktop_pet_clients),
    })


_PROXY_REJECT_HEADERS = (
    "cf-connecting-ip",
    "cf-ray",
    "x-forwarded-for",
    "x-real-ip",
    "forwarded",
    "true-client-ip",
    "via",
    "x-forwarded-host",
    "x-forwarded-proto",
)
_LOCAL_HOSTNAMES = {"127.0.0.1", "localhost", "::1"}
_TAURI_ALLOWED_ORIGINS = {
    "http://tauri.localhost",
    "https://tauri.localhost",
    "tauri://localhost",
}
_DISALLOWED_SIMPLE_CSRF_CT = (
    "text/plain",
    "application/x-www-form-urlencoded",
    "multipart/form-data",
)


def _extract_host_hostname(host_val: str):
    """Ekstrak hostname bersih (tanpa port/kurung siku IPv6); kembalikan None jika tidak valid."""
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


def _get_lower_headers(request) -> dict:
    raw_headers = getattr(request, "headers", None) or {}
    lower_headers = {}
    if hasattr(raw_headers, "items"):
        for k, v in raw_headers.items():
            kl = str(k).lower()
            # Jangan timpa jika sudah terisi; gabungkan secara aman untuk deteksi proxy
            if kl in lower_headers and lower_headers[kl]:
                lower_headers[kl] = f"{lower_headers[kl]}, {v}"
            else:
                lower_headers[kl] = str(v) if v is not None else ""
    return lower_headers


def _is_local_request(request) -> bool:
    """Hanya izinkan request dari mesin lokal; tolak proxy/tunnel, DNS rebinding, & cross-origin CSRF."""
    try:
        headers = _get_lower_headers(request)

        # 1. Tolak semua header proxy/Cloudflare Tunnel
        if any(headers.get(h, "").strip() for h in _PROXY_REJECT_HEADERS):
            return False

        # 2. Pastikan koneksi TCP benar-benar berasal dari loopback
        remote = (getattr(request, "remote", "") or "").strip()
        if remote not in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}:
            return False

        # 3. Validasi Host header bila ada (anti DNS-rebinding)
        if "host" in headers:
            hostname = _extract_host_hostname(headers["host"])
            if hostname not in _LOCAL_HOSTNAMES:
                return False

        # 4. Validasi Origin header bila ada (strict loopback/Tauri allowlist)
        allowed_origins = {
            f"http://localhost:{PORT}",
            f"http://127.0.0.1:{PORT}",
            *_TAURI_ALLOWED_ORIGINS,
        }
        origin_val = None
        if "origin" in headers:
            origin_val = headers["origin"].strip().lower()
            if origin_val not in allowed_origins:
                return False

        # 5. Validasi Sec-Fetch-Site bila ada (anti cross-site browser CSRF)
        if "sec-fetch-site" in headers:
            sfs = headers["sec-fetch-site"].strip().lower()
            if sfs not in {"same-origin", "none"}:
                # WebView2 Tauri mengirim Origin: http://tauri.localhost dengan Sec-Fetch-Site: cross-site/same-site
                if not (origin_val and origin_val in _TAURI_ALLOWED_ORIGINS):
                    return False

        return True
    except Exception:
        return False


def _reject_simple_csrf_post(request):
    """Tolak Content-Type CORS simple-request pada endpoint POST JSON admin lokal (HTTP 415)."""
    headers = _get_lower_headers(request)
    ct = headers.get("content-type", "").strip().lower()
    if ct and any(ct.startswith(prefix) for prefix in _DISALLOWED_SIMPLE_CSRF_CT):
        return web.json_response(
            {
                "status": "error",
                "message": "Unsupported Media Type: gunakan Content-Type application/json.",
            },
            status=415,
        )
    return None


def _forbidden_response():
    return web.json_response(
        {"status": "error", "message": "Akses ditolak: endpoint ini hanya untuk mesin lokal."},
        status=403,
    )


def _sync_runtime_config_globals() -> None:
    """Sinkronkan konstanta global server.py dan atribut skill aktif dari modules.config."""
    global AUTO_DELETE_DAYS
    global ENABLE_SUBCONSCIOUS_IDLE, SUBCONSCIOUS_IDLE_MINUTES, SUBCONSCIOUS_MAX_BURST
    global WEEKLY_BACKUP_ENABLED, BACKUP_INTERVAL_DAYS, BACKUP_MAX_KEEP, BACKUP_DEST_DIR
    global BROWSER_EPHEMERAL, BROWSER_HEADLESS, BROWSER_ENGINE

    AUTO_DELETE_DAYS = _config_mod.AUTO_DELETE_DAYS
    ENABLE_SUBCONSCIOUS_IDLE = _config_mod.ENABLE_SUBCONSCIOUS_IDLE
    SUBCONSCIOUS_IDLE_MINUTES = _config_mod.SUBCONSCIOUS_IDLE_MINUTES
    SUBCONSCIOUS_MAX_BURST = _config_mod.SUBCONSCIOUS_MAX_BURST
    WEEKLY_BACKUP_ENABLED = _config_mod.WEEKLY_BACKUP_ENABLED
    BACKUP_INTERVAL_DAYS = _config_mod.BACKUP_INTERVAL_DAYS
    BACKUP_MAX_KEEP = _config_mod.BACKUP_MAX_KEEP
    BACKUP_DEST_DIR = _config_mod.BACKUP_DEST_DIR
    BROWSER_EPHEMERAL = _config_mod.BROWSER_EPHEMERAL
    BROWSER_HEADLESS = _config_mod.BROWSER_HEADLESS
    BROWSER_ENGINE = _config_mod.BROWSER_ENGINE

    bskill = skills_registry.get("backup")
    if bskill is not None:
        bskill.backup_dir = os.path.abspath(BACKUP_DEST_DIR)
        bskill.interval_seconds = BACKUP_INTERVAL_DAYS * 86400
        bskill.max_keep = BACKUP_MAX_KEEP

    brskill = skills_registry.get("browser")
    if brskill is not None:
        brskill.ephemeral = BROWSER_EPHEMERAL
        brskill.headless = BROWSER_HEADLESS
        brskill.engine = BROWSER_ENGINE


async def config_reload_handler(request):
    """Endpoint HTTP POST lokal untuk memuat ulang konfigurasi runtime dari .env."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        result = reload_runtime_config()
        _sync_runtime_config_globals()
        return web.json_response({
            "status": "ok",
            "reloaded": result.get("reloaded", []),
        })
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def browser_abort_handler(request):
    """Endpoint untuk killswitch darurat browser automasi (Pilar No. 5)."""
    if not _is_local_request(request):
        return _forbidden_response()
    if getattr(request, "method", "POST") == "POST":
        csrf_err = _reject_simple_csrf_post(request)
        if csrf_err is not None:
            return csrf_err
    try:
        ks = get_browser_killswitch()
        ks.trigger_abort()
        return web.json_response({
            "status": "aborted",
            "message": "Browser emergency abort dipicu.",
            "timestamp": time.time(),
        })
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def skills_list_handler(request):
    """Endpoint untuk melihat daftar skill aktif (Pilar No. 8)."""
    if not _is_local_request(request):
        return _forbidden_response()
    try:
        skills = skills_registry.list_skills()
        return web.json_response({"status": "ok", "skills": skills})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def skills_execute_handler(request):
    """Endpoint untuk menjalankan skill dinamis melalui API HTTP (khusus lokal)."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        body = await request.json()
        skill_name = body.get("skill")
        if not skill_name:
            return web.json_response({"status": "error", "message": "Field 'skill' wajib diisi."}, status=400)

        caller = body.get("caller", "api")
        platform = body.get("platform", "web")
        # Hak admin TIDAK boleh ditentukan oleh body request.
        # Hanya request dari mesin lokal yang dianggap admin.
        is_admin = True
        params = body.get("params", {})

        ctx = SkillContext(
            caller=caller,
            platform=platform,
            is_admin=is_admin,
            parameters=params,
        )

        res = await asyncio.to_thread(skills_registry.execute, skill_name, ctx, **params)
        return web.json_response({
            "status": "ok" if res.success else "fail",
            "result": res.to_dict(),
        })
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def browser_open_handler(request):
    """Membuka URL menggunakan BrowserSkill (Playwright + Brave) dari mesin lokal."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        body = await request.json()
        url = (body.get("url") or body.get("query") or "").strip()
        if not url:
            return web.json_response({"status": "error", "message": "Field 'url' wajib diisi."}, status=400)

        bskill = skills_registry.get("browser")
        if not bskill:
            return web.json_response({"status": "error", "message": "Skill browser tidak aktif."}, status=503)

        ctx = SkillContext(caller="api", platform="web", is_admin=True)
        res = await asyncio.to_thread(skills_registry.execute, "browser", ctx, action="navigate", url=url)
        return web.json_response({
            "status": "ok" if res.success else "fail",
            "result": res.to_dict(),
        })
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def browser_reset_handler(request):
    """Menutup browser dan mereset killswitch agar automasi bisa dipakai lagi."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        bskill = skills_registry.get("browser")
        if not bskill:
            return web.json_response({"status": "error", "message": "Skill browser tidak aktif."}, status=503)
        res = await asyncio.to_thread(bskill.reset)
        return web.json_response({"status": "ok" if res.success else "fail", "result": res.to_dict()})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def browser_status_handler(request):
    """Menampilkan status browser automasi saat ini."""
    if not _is_local_request(request):
        return _forbidden_response()
    try:
        bskill = skills_registry.get("browser")
        if not bskill:
            return web.json_response({"status": "error", "message": "Skill browser tidak aktif."}, status=503)
        res = await asyncio.to_thread(bskill.status)
        return web.json_response({"status": "ok" if res.success else "fail", "result": res.to_dict()})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def coding_projects_handler(request):
    """Mendaftar atau menginisialisasi proyek coding."""
    if not _is_local_request(request):
        return _forbidden_response()
    if request.method == "POST":
        csrf_err = _reject_simple_csrf_post(request)
        if csrf_err is not None:
            return csrf_err
    try:
        cskill = skills_registry.get("coding")
        if not cskill:
            return web.json_response({"status": "error", "message": "Skill coding tidak aktif."}, status=503)
        if request.method == "POST":
            body = await request.json()
            p_name = body.get("name", "default_project")
            lang = body.get("language")
            res = await asyncio.to_thread(
                cskill.execute,
                SkillContext(caller="api", is_admin=True),
                action="list_files",
                project_name=p_name,
                language=lang,
            )
            return web.json_response({"status": "ok", "result": res.to_dict()})
        else:
            res = await asyncio.to_thread(
                cskill.execute,
                SkillContext(caller="api", is_admin=True),
                action="list_projects",
            )
            return web.json_response({"status": "ok", "result": res.to_dict()})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def coding_plan_handler(request):
    """Menghasilkan rancangan berkas dan diff sebelum penerapan (review-first)."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        body = await request.json()
        cskill = skills_registry.get("coding")
        if not cskill:
            return web.json_response({"status": "error", "message": "Skill coding tidak aktif."}, status=503)
        res = await asyncio.to_thread(
            cskill.execute,
            SkillContext(caller="api", is_admin=True),
            action="plan",
            project_name=body.get("project_name", "default_project"),
            prompt=body.get("prompt", ""),
            language=body.get("language"),
        )
        return web.json_response({"status": "ok" if res.success else "fail", "result": res.to_dict()})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def coding_apply_handler(request):
    """Menerapkan file yang sudah disetujui pengguna (otomatis validasi/build)."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        body = await request.json()
        cskill = skills_registry.get("coding")
        if not cskill:
            return web.json_response({"status": "error", "message": "Skill coding tidak aktif."}, status=503)
        res = await asyncio.to_thread(
            cskill.execute,
            SkillContext(caller="api", is_admin=True),
            action="apply",
            project_name=body.get("project_name", "default_project"),
            staged_files=body.get("staged_files", []),
            approve_risky=bool(body.get("approve_risky", False)),
        )
        return web.json_response({"status": "ok" if res.success else "fail", "result": res.to_dict()})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def coding_validate_handler(request):
    """Menjalankan validasi sintaks atau build proyek."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        body = await request.json()
        cskill = skills_registry.get("coding")
        if not cskill:
            return web.json_response({"status": "error", "message": "Skill coding tidak aktif."}, status=503)
        res = await asyncio.to_thread(
            cskill.execute,
            SkillContext(caller="api", is_admin=True),
            action="validate",
            project_name=body.get("project_name", "default_project"),
            language=body.get("language"),
        )
        return web.json_response({"status": "ok" if res.success else "fail", "result": res.to_dict()})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def coding_test_handler(request):
    """Menjalankan test dan self-fix loop secara otonom dengan budget iterasi."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        body = await request.json()
        cskill = skills_registry.get("coding")
        if not cskill:
            return web.json_response({"status": "error", "message": "Skill coding tidak aktif."}, status=503)
        res = await asyncio.to_thread(
            cskill.execute,
            SkillContext(caller="api", is_admin=True),
            action="test",
            project_name=body.get("project_name", "default_project"),
            approve_test_run=bool(body.get("approve_test_run", False)),
            max_iterations=int(body.get("max_iterations", 5)),
            language=body.get("language"),
        )
        return web.json_response({"status": "ok" if res.success else "fail", "result": res.to_dict()})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def coding_rollback_handler(request):
    """Melakukan rollback commit git atau snapshot proyek."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        body = await request.json()
        cskill = skills_registry.get("coding")
        if not cskill:
            return web.json_response({"status": "error", "message": "Skill coding tidak aktif."}, status=503)
        res = await asyncio.to_thread(
            cskill.execute,
            SkillContext(caller="api", is_admin=True),
            action="rollback",
            project_name=body.get("project_name", "default_project"),
            commit_ref=body.get("commit_ref", "HEAD~1"),
        )
        return web.json_response({"status": "ok" if res.success else "fail", "result": res.to_dict()})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def coding_preview_handler(request):
    """Mengelola preview server loopback untuk proyek web (terkunci dalam workspace_root)."""
    if not _is_local_request(request):
        return _forbidden_response()
    csrf_err = _reject_simple_csrf_post(request)
    if csrf_err is not None:
        return csrf_err
    try:
        body = await request.json()
        action = body.get("action", "start")
        raw_pname = str(body.get("project_name", "default_project") or "").strip()
        if (
            not raw_pname
            or "/" in raw_pname
            or "\\" in raw_pname
            or ".." in raw_pname
            or ":" in raw_pname
            or "\x00" in raw_pname
        ):
            return web.json_response({"status": "fail", "error": "Nama proyek tidak valid."}, status=400)

        mgr = get_preview_manager()
        cskill = skills_registry.get("coding")
        if not cskill:
            return web.json_response({"status": "error", "message": "Skill coding tidak aktif."}, status=503)

        from skills.coding.workspace import ProjectWorkspace

        if action == "stop":
            safe_pname = ProjectWorkspace._sanitize_project_name(raw_pname)
            stopped = mgr.stop_preview(safe_pname)
            return web.json_response({"status": "ok", "stopped": stopped})

        ws_root_real = os.path.realpath(cskill.workspace_root)
        ws_obj = ProjectWorkspace(raw_pname, root_dir=cskill.workspace_root)
        safe_pname = ws_obj.project_name
        p_dir = ws_obj.root_path
        p_dir_real = os.path.realpath(p_dir)
        try:
            in_jail = os.path.commonpath([ws_root_real, p_dir_real]) == ws_root_real and p_dir_real != ws_root_real
        except ValueError:
            in_jail = False
        if not in_jail:
            return web.json_response(
                {"status": "fail", "error": "Direktori proyek berada di luar workspace yang diizinkan."},
                status=403,
            )

        ok, origin, err = mgr.start_preview(safe_pname, p_dir_real)
        if not ok:
            return web.json_response({"status": "fail", "error": err}, status=400)
        return web.json_response({"status": "ok", "origin": origin, "project_name": safe_pname})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def coding_toolchains_handler(request):
    """Mendaftar status ketersediaan toolchain bahasa yang didukung."""
    if not _is_local_request(request):
        return _forbidden_response()
    try:
        cskill = skills_registry.get("coding")
        if not cskill:
            return web.json_response({"status": "error", "message": "Skill coding tidak aktif."}, status=503)
        res = await asyncio.to_thread(
            cskill.execute,
            SkillContext(caller="api", is_admin=True),
            action="toolchains",
        )
        return web.json_response({"status": "ok", "result": res.to_dict()})
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


async def companion_overview_handler(request):
    """Mengembalikan ringkasan riwayat obrolan, tingkat kedekatan, topik favorit, dan jurnal terbaru
    untuk Companion Drawer di Web/PWA. Flag is_local menentukan apakah tab kontrol lokal ditampilkan.
    """
    is_local = _is_local_request(request)

    def _collect_overview():
        aff = get_affection(user_id="web_user", platform="web")
        if aff.get("interaction_count", 0) == 0:
            fallback_aff = get_affection(user_id="default", platform="web")
            if fallback_aff.get("interaction_count", 0) > 0:
                aff = fallback_aff

        history = []
        topics = []
        journals = []
        pending_plan = None

        # Lindungi riwayat chat, jurnal, preferensi pribadi, dan pending coding plan untuk akses lokal saja
        if is_local:
            raw_history = get_chat_history("web_default", limit=24)
            for msg in raw_history:
                role = msg.get("role", "user")
                content = msg.get("content", "")
                if role == "assistant":
                    content = clean_for_display(content)
                if content:
                    history.append({"role": role, "content": content})

            topics = get_top_preferences(limit=8)

            end_date = time.strftime("%Y-%m-%d")
            start_date = time.strftime("%Y-%m-%d", time.localtime(time.time() - 7 * 86400))
            journals_all = get_journal_entries(start_date, end_date)
            journals = list(reversed(journals_all[-8:]))

            plan_raw = get_session_state("web_default", "pending_coding_plan")
            if isinstance(plan_raw, dict) and plan_raw.get("staged_files"):
                pending_plan = {
                    "project_name": plan_raw.get("project_name", "default_project"),
                    "language": plan_raw.get("language", ""),
                    "staged_files": [f.get("rel_path", "") for f in plan_raw.get("staged_files", [])],
                }

        return {
            "status": "ok",
            "is_local": is_local,
            "affection": aff,
            "topics": topics,
            "journals": journals,
            "history": history,
            "pending_coding_plan": pending_plan,
        }

    try:
        payload = await asyncio.to_thread(_collect_overview)
        return web.json_response(payload)
    except Exception as e:
        return web.json_response({"status": "error", "message": str(e)}, status=500)


_PRIVATE_STATIC_PREFIXES = (
    "/database",
    "/storage",
    "/uploads",
    "/modules",
    "/skills",
    "/game_watcher",
    "/desktop_pet",
    "/desktop_pet_unity",
    "/control_center",
    "/tests",
    "/workspace",
    "/data",
    "/dataset",
    "/berisi backup file",
)
_PRIVATE_STATIC_EXTS = (
    ".py", ".pyc", ".db", ".sqlite", ".sqlite3", ".env", ".bat", ".cmd",
    ".ps1", ".sh", ".log", ".jsonl", ".toml", ".rs", ".sql", ".zip", ".exe", ".dll",
)
_PRIVATE_STATIC_FILENAMES = (
    "memory_cache",
    "requirements.txt",
    "package.json",
    "render.yaml",
    "readme.md",
)

_ALLOWED_PUBLIC_DESKTOP_PET_PREFIXES = (
    "/desktop_pet/node_modules/three/",
    "/desktop_pet/node_modules/@pixiv/three-vrm/",
)

_PUBLIC_STATIC_DIR_MOUNTS = (
    ("/web", ("web",)),
    ("/assets", ("assets",)),
    ("/backgrounds", ("backgrounds",)),
    ("/desktop_pet/node_modules/three", ("desktop_pet", "node_modules", "three")),
    ("/desktop_pet/node_modules/@pixiv/three-vrm", ("desktop_pet", "node_modules", "@pixiv", "three-vrm")),
)

_PUBLIC_SINGLE_FILE_ROUTES = (
    "/index.html",
    "/manifest.json",
    "/sw.js",
    "/icon-192.png",
    "/icon-512.png",
    "/icon-Mooie.png",
    "/Mooie_Avatar.vrm",
    "/Mooie_Hangout_Avatar.vrm",
)


def _has_forbidden_path_syntax(raw_path: str, decoded_path: str) -> bool:
    """Deteksi karakter traversal, backslash, percent-encoded separator/dot, NUL, atau trailing dot/spasi."""
    raw_only = (raw_path or "").split("?", 1)[0]
    decoded_only = decoded_path or ""
    candidates = [raw_only, decoded_only, unquote(raw_only), unquote(decoded_only)]
    for cand in candidates:
        low = cand.lower()
        if (
            "\\" in cand
            or "%5c" in low
            or "%2f" in low
            or ".." in cand
            or "%2e" in low
            or "\x00" in cand
            or "%00" in low
        ):
            return True
        for seg in cand.split("/"):
            if not seg:
                continue
            if seg in (".", "..") or seg.endswith(".") or seg.endswith(" "):
                return True
    return False


@web.middleware
async def static_security_middleware(request, handler):
    """Blokir traversal, bypass Windows, serta akses HTTP publik ke berkas konfigurasi sensitif & source backend."""
    raw_path = getattr(request, "raw_path", "") or ""
    decoded_path = getattr(request, "path", "") or ""

    # 1. Periksa SEBELUM pengecualian prefix apa pun (menutup bypass /api/%2e%2e/, %5c, trailing dot, dll.)
    if _has_forbidden_path_syntax(raw_path, decoded_path):
        return web.Response(status=403, text="Forbidden")

    path = decoded_path.lower()
    if path.startswith("/api/") or path == "/ws" or path.startswith("/download/"):
        return await handler(request)

    segments = [seg for seg in path.split("/") if seg]
    if any(seg.startswith(".") for seg in segments):
        return web.Response(status=403, text="Forbidden")

    if any(path.startswith(pub) for pub in _ALLOWED_PUBLIC_DESKTOP_PET_PREFIXES):
        if path.endswith(_PRIVATE_STATIC_EXTS):
            return web.Response(status=403, text="Forbidden")
        return await handler(request)

    if any(path == pref or path.startswith(pref + "/") for pref in _PRIVATE_STATIC_PREFIXES):
        return web.Response(status=403, text="Forbidden")

    basename = segments[-1] if segments else ""
    if any(fn in basename for fn in _PRIVATE_STATIC_FILENAMES) or "memory_cache" in path or path.endswith(_PRIVATE_STATIC_EXTS):
        return web.Response(status=403, text="Forbidden")

    return await handler(request)


def build_aiohttp_app() -> web.Application:
    """Membangun aplikasi aiohttp lengkap dengan middleware keamanan dan mount statis eksplisit."""
    app = web.Application(middlewares=[static_security_middleware])
    app.router.add_get('/api/health', health_handler)
    app.router.add_get('/api/memory', health_handler)
    app.router.add_post('/api/config/reload', config_reload_handler)
    app.router.add_get('/api/companion/overview', companion_overview_handler)
    app.router.add_get('/ws', aiohttp_ws_route)
    app.router.add_post('/api/gamewatcher/speak', gamewatcher_speak_handler)
    app.router.add_post('/api/gamewatcher/stop', gamewatcher_stop_handler)
    app.router.add_post('/api/pet/avatar', pet_avatar_handler)
    app.router.add_post('/api/pet/clickthrough', pet_clickthrough_handler)
    app.router.add_post('/api/pet/pose', pet_pose_handler)
    app.router.add_post('/api/pet/thought', pet_thought_handler)
    app.router.add_get('/api/pet/status', pet_status_handler)
    app.router.add_get('/api/browser_abort', browser_abort_handler)
    app.router.add_post('/api/browser_abort', browser_abort_handler)
    app.router.add_post('/api/browser/open', browser_open_handler)
    app.router.add_post('/api/browser/reset', browser_reset_handler)
    app.router.add_get('/api/browser/status', browser_status_handler)
    app.router.add_get('/api/skills/list', skills_list_handler)
    app.router.add_post('/api/skills/execute', skills_execute_handler)
    app.router.add_get('/api/coding/projects', coding_projects_handler)
    app.router.add_post('/api/coding/projects', coding_projects_handler)
    app.router.add_post('/api/coding/plan', coding_plan_handler)
    app.router.add_post('/api/coding/apply', coding_apply_handler)
    app.router.add_post('/api/coding/validate', coding_validate_handler)
    app.router.add_post('/api/coding/test', coding_test_handler)
    app.router.add_post('/api/coding/rollback', coding_rollback_handler)
    app.router.add_post('/api/coding/preview', coding_preview_handler)
    app.router.add_get('/api/coding/toolchains', coding_toolchains_handler)
    app.router.add_get('/download/{filename}', download_handler)

    # Rute berkas statis tunggal eksplisit (TANPA catch-all add_static('/'))
    app.router.add_get('/', index_handler)
    for route_path in _PUBLIC_SINGLE_FILE_ROUTES:
        fname = route_path.lstrip("/")
        app.router.add_get(route_path, _make_public_file_handler(fname))

    # Direktori statis publik eksplisit (hanya mount bila folder tersedia di disk)
    for prefix, rel_parts in _PUBLIC_STATIC_DIR_MOUNTS:
        dir_path = os.path.join(STATIC_DIR, *rel_parts)
        if os.path.isdir(dir_path):
            app.router.add_static(prefix, path=dir_path, show_index=False)

    return app


async def start_aiohttp_server(port=8000):
    """Menjalankan server web HTTP + WebSocket terpadu di port 8000."""
    app = build_aiohttp_app()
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


async def periodic_retention_task(interval_hours: int = 12):
    """Tugas latar belakang untuk membersihkan data database & berkas yang lebih dari 7 hari secara berkala."""
    while True:
        await asyncio.sleep(interval_hours * 3600)
        try:
            await asyncio.to_thread(cleanup_old_database_data, AUTO_DELETE_DAYS)
        except Exception as e:
            print(f"Error pembersihan retensi berkala: {e}")


async def subconscious_idle_task():
    """Tugas latar belakang kognitif untuk memicu lamunan santai (thought bubble 💭) secara tenang dan anti-spam."""
    global last_thought_timestamp, idle_thought_burst_count
    if not ENABLE_SUBCONSCIOUS_IDLE:
        print("[Subconscious Idle] Fitur monolog batin dinonaktifkan via .env.")

    while True:
        await asyncio.sleep(30)
        if not ENABLE_SUBCONSCIOUS_IDLE:
            continue
        try:
            idle_seconds_needed = max(120, int(SUBCONSCIOUS_IDLE_MINUTES * 60))
            min_cooldown = max(180, int(SUBCONSCIOUS_IDLE_MINUTES * 45))
            now = time.time()
            # Hanya picu jika ada client yang aktif (Desktop Pet atau Web)
            if desktop_pet_clients or web_clients:
                # Cek batas burst agar tidak spamming terus-menerus saat pengguna fokus/AFK
                if idle_thought_burst_count >= SUBCONSCIOUS_MAX_BURST:
                    continue

                if (now - last_interaction_timestamp) >= idle_seconds_needed and (now - last_thought_timestamp) >= min_cooldown:
                    thought_text = generate_subconscious_thought(session_id="web_default")
                    if thought_text:
                        payload = {
                            "type": "thought",
                            "text": thought_text,
                            "duration": 5500,
                            "motion": "thinking",
                        }
                        await broadcast_thought(payload)
                        last_thought_timestamp = now
                        idle_thought_burst_count += 1
                        print(f"[Subconscious Idle] Balon pikiran terpicu ({idle_thought_burst_count}/{SUBCONSCIOUS_MAX_BURST}): {thought_text}")
        except Exception as e:
            print(f"Error subconscious_idle_task: {e}")


async def periodic_weekly_backup_task():
    """Tugas latar belakang untuk memeriksa dan menjalankan backup mingguan otomatis (Pilar No. 1)."""
    if not WEEKLY_BACKUP_ENABLED:
        print("[Backup Scheduler] Backup mingguan otomatis dinonaktifkan via config.")

    # Delay 10 detik saat boot agar startup server tidak tertunda
    await asyncio.sleep(10)
    while True:
        if WEEKLY_BACKUP_ENABLED:
            try:
                bskill = skills_registry.get("backup")
                if bskill and bskill.should_run_backup():
                    print("[Backup Scheduler] Interval 7 hari tercapai. Menjalankan backup otomatis...")
                    ctx = SkillContext(caller="scheduler", is_admin=True)
                    res = await asyncio.to_thread(bskill.execute, ctx)
                    if res.success:
                        print(f"[Backup Scheduler] Sukses: {res.message}")
                    else:
                        print(f"[Backup Scheduler] Gagal: {res.error}")
            except Exception as e:
                print(f"[Backup Scheduler] Catatan error task: {e}")

        # Periksa ulang setiap 6 jam
        await asyncio.sleep(6 * 3600)


async def main():
    # Jalankan retensi database otomatis (7 hari) saat startup (kebal error lock jika dijalankan paralel)
    try:
        cleanup_old_database_data(days=AUTO_DELETE_DAYS)
    except Exception as e:
        print(f"[Server Startup] Catatan retensi database awal: {e}")

    asyncio.create_task(periodic_retention_task())
    asyncio.create_task(subconscious_idle_task())
    asyncio.create_task(periodic_weekly_backup_task())

    # Port HTTP / WebSocket utama dibaca terpusat dari .env (default: 8000)
    http_port = PORT
    await start_aiohttp_server(http_port)
    local_ip = get_local_ip()
    print("=" * 65)
    print("Mooie Virtual AI siap digunakan!")
    print(f"Server Port          : {http_port}")
    print(f"Browser PC lokal     : http://localhost:{http_port}")
    print(f"Browser HP (WiFi)    : http://{local_ip}:{http_port}")
    print(f"Cloudflare Tunnel    : cloudflared tunnel --url http://localhost:{http_port}")
    print("=" * 65)

    # Dedicated port 8765 khusus loopback lokal untuk Desktop Pet fallback
    ws_port = WS_PORT
    if ws_port != http_port:
        try:
            async with websockets.serve(
                handle_client,
                "127.0.0.1",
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
