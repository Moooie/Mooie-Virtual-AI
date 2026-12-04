"""Discord Bot Mooie Virtual AI.

Fitur:
1. Obrolan Teks & Lampiran File:
   - Membaca pertanyaan teks dan berkas lampiran (PDF, Word, Excel, PPTX, Kode, Gambar).
   - Membalas dengan teks + voice note audio MP3 (Fish Audio) langsung di chat.
2. Voice Channel (VC):
   - Perintah !join / /join untuk masuk ke Voice Channel.
   - Mendengarkan suara pengguna di VC secara real-time via Groq Whisper.
   - Membalas langsung di dalam Voice Channel menggunakan suara Fish Audio.
   - Perintah !leave / /leave untuk keluar dari Voice Channel.
"""
import asyncio
import base64
import io
import os
import re
import secrets
import tempfile
import time
from typing import Dict, List, Optional
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import logging
import discord
from discord.ext import commands, voice_recv
import imageio_ffmpeg

# Redam log RTCP berulang dari library voice_recv agar konsol bersih
logging.getLogger("discord.ext.voice_recv.reader").setLevel(logging.WARNING)

from modules.automation import (
    create_styled_summary_docx,
    detect_composite_save_intent,
    detect_summary_document_request,
    generate_summary_download_file,
)
from modules.cleaner import prepare_voice_text, extract_motion_tag, clean_for_display
from modules.expressions import detect_expression
from modules.config import DISCORD_BOT_TOKEN, LLM_MODEL, AUTO_DELETE_DAYS
from modules.db import STORAGE_SUBDIRS, set_session_state, get_session_state, cleanup_old_database_data
from modules.files import (
    detect_file_info,
    extract_file_content,
    save_uploaded_file,
)
from modules.llm import (
    get_llm_response,
    get_multimodal_response,
    reset_conversation,
    refresh_system_prompt,
)
from modules.memory import add_file_memory
from modules.stt import transcribe_audio_bytes
from modules.tts import generate_speech_fish_audio

# -------------------------------------------------------------
# DISCORD VOICE FIX: DAVE E2EE Payload Decryption & Resilient Decoder
# -------------------------------------------------------------
# Menangani enkripsi DAVE pada voice channel dan mencegah error
# 'OpusError: corrupted stream' tanpa memicu error 4017.
try:
    import davey as _davey
except ImportError:
    _davey = None

from discord.ext.voice_recv.opus import PacketDecoder as _PacketDecoder
from discord.ext.voice_recv.router import PacketRouter as _PacketRouter
from discord.opus import OpusError as _OpusError

_orig_decode_packet = _PacketDecoder._decode_packet


def _safe_decode_packet(self, packet):
    assert self._decoder is not None
    if not packet:
        try:
            return _orig_decode_packet(self, packet)
        except Exception:
            return packet, b""

    data = packet.decrypted_data
    # Jika channel menggunakan DAVE E2EE, dekripsi paket MLS terlebih dahulu
    if _davey and data:
        try:
            vc = getattr(self.sink, "voice_client", None)
            if vc and hasattr(vc, "_connection"):
                conn = vc._connection
                ds = getattr(conn, "dave_session", None)
                if ds and ds.ready and getattr(conn, "dave_protocol_version", 0) > 0:
                    uid = vc._get_id_from_ssrc(self.ssrc)
                    if uid:
                        data = ds.decrypt(uid, _davey.MediaType.audio, data)
        except Exception:
            pass

    try:
        pcm = self._decoder.decode(data, fec=False)
        return packet, pcm
    except (_OpusError, Exception):
        return packet, b""


_PacketDecoder._decode_packet = _safe_decode_packet

_orig_do_run = _PacketRouter._do_run


def _safe_do_run(self):
    while not self._end_thread.is_set():
        self.waiter.wait()
        with self._lock:
            for decoder in self.waiter.items:
                try:
                    data = decoder.pop_data()
                    if data is not None:
                        self.sink.write(data.source, data)
                except Exception:
                    pass


_PacketRouter._do_run = _safe_do_run

# Inisialisasi Intent Discord
intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

# FFmpeg binary path dari package imageio-ffmpeg
FFMPEG_EXE = imageio_ffmpeg.get_ffmpeg_exe()

# Buffer audio untuk Voice Channel
# Format: user_id -> List[pcm_bytes]
voice_buffers: Dict[int, List[bytes]] = {}
voice_last_packet: Dict[int, float] = {}
voice_active_client: Optional[voice_recv.VoiceRecvClient] = None
voice_text_channel: Optional[discord.TextChannel] = None
is_processing_vc_speech = False


def split_discord_message(content: str, max_len: int = 1950) -> List[str]:
    """Memecah teks panjang menjadi potongan yang aman untuk batas 2000 karakter Discord."""
    if len(content) <= max_len:
        return [content]

    parts = []
    paragraphs = content.split("\n\n")
    current = ""

    for p in paragraphs:
        if len(current) + len(p) + 2 <= max_len:
            current += p + "\n\n"
        else:
            if current.strip():
                parts.append(current.strip())
                current = ""
            if len(p) <= max_len:
                current = p + "\n\n"
            else:
                # Jika 1 paragraf lebih panjang dari max_len, pecah per kata
                words = p.split(" ")
                for w in words:
                    if len(current) + len(w) + 1 <= max_len:
                        current += w + " "
                    else:
                        if current.strip():
                            parts.append(current.strip())
                        current = w + " "

    if current.strip():
        parts.append(current.strip())

    return parts or [content[:max_len]]


async def play_audio_in_vc(vc: voice_recv.VoiceRecvClient, audio_bytes: bytes):
    """Memutar audio MP3 di dalam Voice Channel Discord."""
    if not vc or not vc.is_connected() or not audio_bytes:
        return

    # Tulis ke berkas sementara
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
        f.write(audio_bytes)
        temp_file = f.name

    def after_play(error):
        if error:
            print(f"Error pemutaran audio VC: {error}")
        try:
            if os.path.exists(temp_file):
                os.remove(temp_file)
        except Exception:
            pass

    source = discord.FFmpegPCMAudio(temp_file, executable=FFMPEG_EXE)
    vc.play(source, after=after_play)


async def generate_voice_file(text: str, motion_tag: str = "talk") -> Optional[discord.File]:
    """Menghasilkan file audio MP3 dari teks jawaban Mooie dengan tag vokal resmi Fish Audio [...]."""
    try:
        clean_voice = prepare_voice_text(text, motion_tag=motion_tag)
        audio_b64 = await generate_speech_fish_audio(clean_voice, motion_tag=motion_tag)
        if audio_b64:
            audio_bytes = base64.b64decode(audio_b64)
            return discord.File(io.BytesIO(audio_bytes), filename="mooie_voice.mp3")
    except Exception as e:
        print(f"Gagal generate file audio TTS: {e}")
    return None


# Batas ukuran lampiran Discord (15 MB)
MAX_DISCORD_ATTACHMENT_BYTES = 15 * 1024 * 1024


def _parse_discord_id_set(env_name: str) -> set:
    """Parse daftar ID Discord dipisah koma dari environment variable."""
    raw = os.getenv(env_name, "") or ""
    ids = set()
    for part in raw.split(","):
        tok = part.strip()
        if tok.isdigit():
            ids.add(int(tok))
    return ids


def _is_guild_allowed(guild_id: Optional[int]) -> bool:
    """Jika DISCORD_ALLOWED_GUILD_IDS diisi, hanya izinkan guild dalam daftar tersebut."""
    allowed = _parse_discord_id_set("DISCORD_ALLOWED_GUILD_IDS")
    if not allowed:
        return True
    return guild_id is not None and int(guild_id) in allowed


def _is_owner_allowed(user_id: Optional[int]) -> bool:
    """Jika DISCORD_OWNER_IDS diisi, hanya izinkan owner untuk aksi sensitif/DM."""
    owners = _parse_discord_id_set("DISCORD_OWNER_IDS")
    if not owners:
        return True
    return user_id is not None and int(user_id) in owners


def _is_discord_request_authorized(
    user_id: Optional[int],
    guild_id: Optional[int],
    require_owner: bool = False,
) -> bool:
    """Validasi otorisasi berbasis DISCORD_ALLOWED_GUILD_IDS & DISCORD_OWNER_IDS (opsional, backward-compatible)."""
    if guild_id is not None:
        if not _is_guild_allowed(guild_id):
            return False
    else:
        if not _is_owner_allowed(user_id):
            return False
    if require_owner and not _is_owner_allowed(user_id):
        return False
    return True


async def _process_discord_attachment(
    attachment: discord.Attachment,
    prompt_text: str,
    session_id: str,
    user_id: str,
    user_name: str,
) -> str:
    """Membaca lampiran Discord (gambar/dokumen/kode) dengan batas 15 MB dan isolasi platform."""
    try:
        reported_size = getattr(attachment, "size", None)
        if isinstance(reported_size, int) and reported_size > MAX_DISCORD_ATTACHMENT_BYTES:
            limit_mb = MAX_DISCORD_ATTACHMENT_BYTES // (1024 * 1024)
            return f"Maaf ya, berkas '{attachment.filename}' terlalu besar (batas maksimal {limit_mb} MB)."

        file_bytes = await attachment.read()
        if len(file_bytes) > MAX_DISCORD_ATTACHMENT_BYTES:
            limit_mb = MAX_DISCORD_ATTACHMENT_BYTES // (1024 * 1024)
            return f"Maaf ya, berkas '{attachment.filename}' melebihi batas ukuran aman ({limit_mb} MB)."

        file_info = detect_file_info(attachment.filename, attachment.content_type or "")
        saved_path = save_uploaded_file(
            attachment.filename,
            file_bytes,
            mime_type=attachment.content_type or "",
            uploader_id=user_id,
            platform="discord",
        )
        file_size_kb = max(1, len(file_bytes) // 1024)
        print(f"[Discord] Menerima berkas: {attachment.filename} ({file_info['description']}, {file_size_kb} KB)")

        extracted_for_memory = ""
        if file_info["category"] == "image":
            caption = prompt_text or "Jelaskan apa yang ada pada gambar ini ya Mooie~"
            raw_b64 = base64.b64encode(file_bytes).decode("utf-8")
            prompt_multi = (
                f"Pengguna Discord mengunggah gambar bernama '{attachment.filename}'.\n"
                f"Pesan pengguna: {caption}\n\n"
                "Instruksi:\n"
                "1. Deteksi dan jelaskan apa yang terlihat pada gambar dengan gaya manismu sebagai Mooie.\n"
                "2. Jawab pertanyaan pengguna jika ada."
            )
            ai_reply = await asyncio.to_thread(
                get_multimodal_response,
                prompt_multi,
                raw_b64,
                attachment.content_type or "image/jpeg",
                session_id,
                "discord",
                user_id,
                user_name,
            )
        else:
            extracted = extract_file_content(saved_path, attachment.filename, file_bytes, file_info["category"])
            extracted_for_memory = extracted
            caption = prompt_text or "Tolong baca, pahami, dan rangkum isi berkas ini untukku ya Mooie~"
            prompt_file = (
                f"Pengguna Discord mengunggah berkas '{attachment.filename}' ({file_info['description']}, {file_size_kb} KB).\n"
                f"Pesan pengguna: {caption}\n\n"
                f"--- ISI BERKAS ---\n{extracted}\n--- AKHIR ISI BERKAS ---\n\n"
                "Instruksi untuk Mooie:\n"
                "1. Sebutkan jenis berkas apa ini kepada pengguna dengan ramah dan manis.\n"
                "2. Buatkan rangkuman yang jelas, runtut, dan mudah dimengerti sesuai karakter manismu.\n"
                "3. Jika pengguna menyertakan pertanyaan khusus tentang berkas tersebut, berikan jawabannya."
            )
            ai_reply = await asyncio.to_thread(
                get_llm_response,
                prompt_file,
                session_id,
                "discord",
                user_id,
                user_name,
            )

        add_file_memory(
            attachment.filename,
            file_info["description"],
            ai_reply,
            extracted_text=extracted_for_memory,
            platform="discord",
        )
        refresh_system_prompt(session_id, platform="discord")
        set_session_state(session_id, "last_summary_text", ai_reply)
        set_session_state(session_id, "last_summary_source", attachment.filename)
        return ai_reply
    except Exception as ex:
        print(f"Error memproses lampiran Discord: {ex}")
        return f"Mooie mengalami kendala saat membaca file '{attachment.filename}': {ex}"


async def _process_discord_text_query(
    prompt_text: str,
    session_id: str,
    user_id: str,
    user_name: str,
):
    """Memproses pesan teks Discord termasuk pembuatan ringkasan .docx dan lampiran dokumen aman (tanpa eksekusi aplikasi host)."""
    doc_file_to_send = None
    last_summary = get_session_state(session_id, "last_summary_text")
    if last_summary and detect_summary_document_request(prompt_text.lower()):
        source_name = get_session_state(session_id, "last_summary_source") or "Dokumen"
        try:
            out_path, dl_name, _ = await asyncio.to_thread(
                generate_summary_download_file,
                last_summary,
                source_name,
            )
            ai_reply = f"Siap! Berkas Word untuk rangkuman **{source_name}** sudah selesai aku buatkan ya! 🌸"
            doc_file_to_send = discord.File(out_path, filename=dl_name)
            return ai_reply, doc_file_to_send
        except Exception as dl_err:
            print(f"Error generate summary docx Discord: {dl_err}")
            return f"Aduh, maaf... Ada kendala saat menyusun berkas Word: {dl_err}", None

    ai_reply = await asyncio.to_thread(
        get_llm_response,
        prompt_text,
        session_id,
        "discord",
        user_id,
        user_name,
    )
    save_target = detect_composite_save_intent(prompt_text.lower())
    if save_target == "word":
        try:
            docs_dir = STORAGE_SUBDIRS.get("documents", os.path.join("storage", "documents"))
            os.makedirs(docs_dir, exist_ok=True)
            out_name = f"{int(time.time())}_{secrets.token_hex(8)}_discord_dokumen.docx"
            out_path = os.path.join(docs_dir, out_name)
            await asyncio.to_thread(
                create_styled_summary_docx,
                "Dokumen Mooie",
                clean_for_display(ai_reply),
                "Obrolan Discord",
                out_path,
            )
            doc_file_to_send = discord.File(out_path, filename="dokumen_mooie.docx")
            ai_reply += "\n\n📄 *(Dokumen Word ini sudah aku lampirkan langsung di chat ya!)*"
        except Exception as e:
            print(f"Gagal membuat lampiran word Discord: {e}")
    elif save_target == "notepad":
        try:
            txt_bytes = clean_for_display(ai_reply).encode("utf-8")
            doc_file_to_send = discord.File(io.BytesIO(txt_bytes), filename="catatan_mooie.txt")
            ai_reply += "\n\n📝 *(Catatan teks ini sudah aku lampirkan langsung di chat ya!)*"
        except Exception as e:
            print(f"Gagal membuat lampiran teks Discord: {e}")

    return ai_reply, doc_file_to_send


async def _dispatch_discord_reply(
    message: discord.Message,
    ai_reply: str,
    doc_file_to_send: Optional[discord.File] = None,
) -> None:
    """Membersihkan teks balasan, menghasilkan voice note MP3, dan mengirim balasan terpecah ke Discord."""
    clean_discord_reply, motion_tag = extract_motion_tag(ai_reply)
    expression = detect_expression(ai_reply)
    print(f"[Discord Text] motion=[{motion_tag}] expr=[{expression}]", flush=True)

    voice_file = await generate_voice_file(clean_discord_reply, motion_tag=motion_tag)
    clean_display_text = clean_for_display(ai_reply)
    parts = split_discord_message(clean_display_text)
    for idx, part in enumerate(parts):
        if idx == len(parts) - 1:
            files_to_send = [f for f in (voice_file, doc_file_to_send) if f]
            await (message.reply(content=part, files=files_to_send) if files_to_send else message.reply(content=part))
        else:
            await message.reply(content=part)


async def process_text_message(message: discord.Message, prompt_text: str):
    """Memproses pesan chat dan berkas lampiran di channel teks Discord."""
    async with message.channel.typing():
        session_id = f"discord_{message.channel.id}"
        user_id = str(message.author.id)
        user_name = message.author.display_name

        ai_reply = ""
        doc_file_to_send = None
        if message.attachments:
            ai_reply = await _process_discord_attachment(
                message.attachments[0], prompt_text, session_id, user_id, user_name
            )
        elif prompt_text:
            ai_reply, doc_file_to_send = await _process_discord_text_query(
                prompt_text, session_id, user_id, user_name
            )

        if ai_reply:
            await _dispatch_discord_reply(message, ai_reply, doc_file_to_send)


# -------------------------------------------------------------
# VOICE CHANNEL SINK & SPEECH PROCESSOR
# -------------------------------------------------------------
def on_voice_packet(user: Optional[discord.User], data: voice_recv.VoiceData):
    """Callback sink audio real-time dari Voice Channel."""
    global voice_buffers, voice_last_packet, voice_active_client, is_processing_vc_speech

    if user is None or user.bot:
        return

    # Jangan merekam saat bot sedang berbicara agar tidak feedback/echo
    if voice_active_client and voice_active_client.is_playing():
        return

    if is_processing_vc_speech:
        return

    if data.pcm:
        user_id = user.id
        if user_id not in voice_buffers:
            voice_buffers[user_id] = []
        voice_buffers[user_id].append(data.pcm)
        voice_last_packet[user_id] = time.time()


async def vc_silence_detector_loop():
    """Loop background untuk mendeteksi jeda hening dan memproses ucapan pengguna di VC."""
    global voice_buffers, voice_last_packet, voice_active_client, is_processing_vc_speech

    while True:
        await asyncio.sleep(0.25)

        if not voice_active_client or not voice_active_client.is_connected():
            continue

        if voice_active_client.is_playing() or is_processing_vc_speech:
            continue

        now = time.time()
        for user_id, last_time in list(voice_last_packet.items()):
            # Jika jeda diam sudah 1.2 detik setelah berbicara
            if now - last_time >= 1.2:
                chunks = voice_buffers.pop(user_id, [])
                voice_last_packet.pop(user_id, None)

                # Setidaknya ada 20 frame PCM (~400 ms suara)
                if len(chunks) >= 20:
                    asyncio.create_task(handle_vc_speech(user_id, chunks))


async def handle_vc_speech(user_id: int, pcm_chunks: List[bytes]):
    """Mengubah rekaman suara di VC -> teks Whisper -> respon AI -> putar audio di VC."""
    global is_processing_vc_speech, voice_active_client, voice_text_channel

    is_processing_vc_speech = True
    try:
        # 1. Konversi PCM Discord (48kHz, stereo, 16-bit) ke format WAV
        import wave
        full_pcm = b"".join(pcm_chunks)
        wav_buf = io.BytesIO()
        with wave.open(wav_buf, "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(48000)
            wf.writeframes(full_pcm)

        wav_bytes = wav_buf.getvalue()

        # 2. Transkripsi dengan Groq Whisper
        transcribed_text = await asyncio.to_thread(transcribe_audio_bytes, wav_bytes, "audio/wav")
        clean_user_text = transcribed_text.strip()

        # Abaikan noise / teks kosong
        if not clean_user_text or len(clean_user_text) < 2 or clean_user_text in {".", "Terima kasih."}:
            return

        user_obj = bot.get_user(user_id)
        user_name = user_obj.display_name if user_obj else f"User {user_id}"
        print(f"[Discord VC] {user_name} berbicara: \"{clean_user_text}\"")

        # Berikan status teks di text channel jika ada
        if voice_text_channel:
            await voice_text_channel.send(f"🗣️ **{user_name}**: \"{clean_user_text}\"")

        # 3. Minta jawaban AI Mooie (Vibe-Combos)
        session_id = f"discord_vc_{voice_text_channel.id if voice_text_channel else user_id}"
        ai_reply = await asyncio.to_thread(
            get_llm_response,
            clean_user_text,
            session_id,
            "discord",
            str(user_id),
            user_name,
        )
        clean_vc_reply, motion_tag = extract_motion_tag(ai_reply)
        expression = detect_expression(ai_reply)

        print("=" * 65)
        print(f"[Discord VC] [Respon Lengkap Mooie & Semua Tag]:\n{ai_reply}")
        print(f"-> Tag Gerakan (Avatar): [{motion_tag}]")
        print(f"-> Ekspresi Terdeteksi : [{expression}]")
        print("=" * 65, flush=True)

        # 4. Generate Suara Fish Audio
        clean_voice = prepare_voice_text(clean_vc_reply, motion_tag=motion_tag)
        audio_b64 = await generate_speech_fish_audio(clean_voice, motion_tag=motion_tag)

        if audio_b64 and voice_active_client and voice_active_client.is_connected():
            audio_bytes = base64.b64decode(audio_b64)
            await play_audio_in_vc(voice_active_client, audio_bytes)

            # Kirim rangkuman teks ke channel (bersih dari tag vokal/gerakan dengan emoji ekspresif dinamis)
            if voice_text_channel:
                clean_display_text = clean_for_display(ai_reply)
                expr_emoji = {"happy": "✨", "relaxed": "🌸", "surprised": "😲", "sad": "🥺", "angry": "😤"}.get(expression, "🌸")
                await voice_text_channel.send(f"{expr_emoji} **Mooie**: {clean_display_text}")

    except Exception as e:
        print(f"Error proses ucapan di VC: {e}")
    finally:
        is_processing_vc_speech = False


# -------------------------------------------------------------
# EVENT HANDLER BOT DISCORD
# -------------------------------------------------------------
@bot.event
async def on_ready():
    print("=" * 55)
    print(f"Bot Discord aktif sebagai: {bot.user} (ID: {bot.user.id})")
    print(f"Model LLM aktif: {LLM_MODEL}")
    print("Mooie siap mengobrol di channel teks & voice channel!")
    print("=" * 55)

    # Jalankan loop deteksi suara di Voice Channel
    bot.loop.create_task(vc_silence_detector_loop())

    # Beri sedikit jeda agar tidak berebut file lock SQLite dengan server.py saat startup bersamaan
    await asyncio.sleep(2)

    # Jalankan retensi database otomatis (7 hari) saat startup
    try:
        cleanup_old_database_data(days=AUTO_DELETE_DAYS)
    except Exception as e:
        print(f"Error retensi database Discord: {e}")

    # Sinkronisasi slash command
    try:
        synced = await bot.tree.sync()
        print(f"Slash command synced: {len(synced)} command(s)")
    except Exception as e:
        print(f"Gagal sync slash command: {e}")


async def _safe_send_message(channel: Optional[discord.abc.Messageable], content: str, interaction: Optional[discord.Interaction] = None):
    """Mengirim pesan teks secara aman tanpa crash jika izin channel ditolak."""
    if interaction and not interaction.is_expired():
        try:
            return await interaction.followup.send(content)
        except Exception:
            pass
    if channel:
        try:
            return await channel.send(content)
        except discord.Forbidden:
            print(f"[Discord Permission Warning] Bot tidak memiliki izin 'Send Messages' di channel teks ini.")
        except Exception as e:
            print(f"[Discord Send Error]: {e}")
    return None


async def handle_join_request(member: discord.Member, text_channel: discord.abc.Messageable, interaction: Optional[discord.Interaction] = None):
    """Menghubungkan bot ke Voice Channel tempat pengguna berada."""
    global voice_active_client, voice_text_channel

    if not member or not member.voice or not member.voice.channel:
        await _safe_send_message(text_channel, "Kamu harus masuk ke Voice Channel terlebih dahulu ya, biar Mooie bisa ikut masuk~!", interaction=interaction)
        return False

    vc_channel = member.voice.channel
    voice_text_channel = text_channel

    try:
        guild = member.guild
        if guild.voice_client:
            await guild.voice_client.move_to(vc_channel)
            vc = guild.voice_client
        else:
            vc = await vc_channel.connect(cls=voice_recv.VoiceRecvClient)

        voice_active_client = vc

        if not vc.is_listening():
            sink = voice_recv.BasicSink(on_voice_packet)
            vc.listen(sink)

        await _safe_send_message(text_channel, f"Mooie sudah bergabung ke voice channel **{vc_channel.name}**! ✨", interaction=interaction)

        # Sapaan suara masuk ke VC dengan tag kurung siku resmi Fish Audio
        greeting_text = "[happy] Halo!"
        clean_voice = prepare_voice_text(greeting_text, motion_tag="greeting")
        audio_b64 = await generate_speech_fish_audio(clean_voice, motion_tag="greeting")
        if audio_b64:
            await play_audio_in_vc(vc, base64.b64decode(audio_b64))
        return True

    except Exception as e:
        print(f"Error bergabung ke VC: {e}")
        await _safe_send_message(text_channel, f"Mooie gagal masuk ke voice channel: {e}", interaction=interaction)
        return False


async def handle_leave_request(guild: Optional[discord.Guild], text_channel: discord.abc.Messageable, interaction: Optional[discord.Interaction] = None):
    """Mengeluarkan bot dari Voice Channel."""
    global voice_active_client, voice_text_channel, voice_buffers, voice_last_packet

    if guild and guild.voice_client:
        voice_buffers.clear()
        voice_last_packet.clear()
        voice_active_client = None
        await guild.voice_client.disconnect()
        await _safe_send_message(text_channel, "Daaah~ 👋", interaction=interaction)
        return True
    else:
        await _safe_send_message(text_channel, "Mooie sedang tidak berada di voice channel.", interaction=interaction)
        return False


async def send_help_message(channel: discord.abc.Messageable):
    """Menampilkan pesan panduan."""
    help_text = (
        "🌸 **Panduan Mengobrol dengan Mooie** 🌸\n\n"
        "**1. Masuk / Keluar Voice Channel:**\n"
        "- Ketik `!join` atau tag `@Mooie join` (pastikan kamu sudah masuk ke VC terlebih dahulu).\n"
        "- Ketik `!leave` atau tag `@Mooie leave` untuk mengeluarkan Mooie dari VC.\n\n"
        "**2. Obrolan Teks & Lampiran Berkas:**\n"
        "- Mention `@Mooie <pesan>` atau ajak mengobrol apa saja.\n"
        "- Kirim file berkas (PDF, Word, Excel, PPT, Kode, Foto), Mooie akan membaca dan merangkumnya!\n"
        "- Setiap balasan dilengkapi pesan teks + **file suara voice note MP3**!\n\n"
        "**3. Kontrol:**\n"
        "- Ketik `!reset` untuk mereset memori percakapan."
    )
    await channel.send(help_text)


@bot.event
async def on_message(message: discord.Message):
    # Abaikan pesan dari bot sendiri
    if message.author.bot:
        return

    guild_id = message.guild.id if message.guild else None
    if not _is_discord_request_authorized(message.author.id, guild_id):
        return

    # Proses command berawalan ! (seperti !join, !leave, dll)
    if message.content.startswith("!"):
        await bot.process_commands(message)
        return

    # Bersihkan mention bot dari teks
    clean_content = re.sub(rf"<@!?{bot.user.id}>", "", message.content).strip()
    clean_lower = clean_content.lower()

    is_mentioned = bot.user in message.mentions
    is_dm = isinstance(message.channel, discord.DMChannel)
    ch_name = getattr(message.channel, "name", "").lower()
    is_ai_channel = any(k in ch_name for k in ["mooie", "waifu", "ai-chat"])

    # 1. Deteksi perintah JOIN (baik melalui @Mooie /join, @Mooie join, atau tanpa prefix)
    if clean_lower in ["/join", "!join", "join", "masuk", "masuk vc", "masuk voice", "join vc", "join voice"] or (
        is_mentioned and re.search(r"\b(join|masuk vc|masuk voice|ikut ngobrol|masuk room)\b", clean_lower)
    ):
        if not _is_discord_request_authorized(message.author.id, guild_id, require_owner=True):
            await message.reply("Maaf ya, perintah Voice Channel ini dibatasi untuk pemilik bot.")
            return
        member = message.author if isinstance(message.author, discord.Member) else (
            message.guild.get_member(message.author.id) if message.guild else None
        )
        if member:
            await handle_join_request(member, message.channel)
        else:
            await message.reply("Perintah ini hanya bisa dipakai di dalam server ya Kak!")
        return

    # 2. Deteksi perintah LEAVE
    if clean_lower in ["/leave", "!leave", "leave", "keluar", "keluar vc", "keluar voice", "leave vc", "dc", "disconnect"] or (
        is_mentioned and re.search(r"\b(leave|keluar vc|keluar voice|pamit|disconnect)\b", clean_lower)
    ):
        if not _is_discord_request_authorized(message.author.id, guild_id, require_owner=True):
            await message.reply("Maaf ya, perintah Voice Channel ini dibatasi untuk pemilik bot.")
            return
        await handle_leave_request(message.guild, message.channel)
        return

    # 3. Deteksi perintah RESET
    if clean_lower in ["/reset", "!reset", "reset"]:
        if not _is_discord_request_authorized(message.author.id, guild_id, require_owner=True):
            await message.reply("Maaf ya, perintah reset dibatasi untuk pemilik bot.")
            return
        reset_conversation(f"discord_{message.channel.id}", platform="discord")
        await message.reply("Memori percakapan obrolan sudah direset ke awal")
        return

    # 4. Deteksi perintah HELP
    if clean_lower in ["/help", "!help", "help", "bantuan"]:
        await send_help_message(message.channel)
        return

    # 5. Obrolan biasa / pemrosesan berkas (HANYA jika bot disebut, di DM, atau di channel AI khusus)
    if is_mentioned or is_dm or is_ai_channel:
        await process_text_message(message, clean_content)


# -------------------------------------------------------------
# COMMANDS: VOICE CHANNEL & KONTROL BOT
# -------------------------------------------------------------
@bot.command(name="join", aliases=["masuk", "j"])
async def join_cmd(ctx: commands.Context):
    """Menghubungkan bot ke Voice Channel tempat pengguna berada."""
    guild_id = ctx.guild.id if ctx.guild else None
    if not _is_discord_request_authorized(ctx.author.id, guild_id, require_owner=True):
        await ctx.reply("Maaf ya, perintah Voice Channel ini dibatasi untuk pemilik bot.")
        return
    member = ctx.author if isinstance(ctx.author, discord.Member) else (
        ctx.guild.get_member(ctx.author.id) if ctx.guild else None
    )
    if member:
        await handle_join_request(member, ctx.channel)
    else:
        await ctx.reply("Perintah ini hanya bisa dipakai di dalam server")


@bot.command(name="leave", aliases=["keluar", "dc"])
async def leave_cmd(ctx: commands.Context):
    """Mengeluarkan bot dari Voice Channel."""
    guild_id = ctx.guild.id if ctx.guild else None
    if not _is_discord_request_authorized(ctx.author.id, guild_id, require_owner=True):
        await ctx.reply("Maaf ya, perintah Voice Channel ini dibatasi untuk pemilik bot.")
        return
    await handle_leave_request(ctx.guild, ctx.channel)


@bot.command(name="reset")
async def reset_cmd(ctx: commands.Context):
    """Mereset riwayat ingatan percakapan bot."""
    guild_id = ctx.guild.id if ctx.guild else None
    if not _is_discord_request_authorized(ctx.author.id, guild_id, require_owner=True):
        await ctx.reply("Maaf ya, perintah reset dibatasi untuk pemilik bot.")
        return
    reset_conversation(f"discord_{ctx.channel.id}", platform="discord")
    await ctx.reply(" Memori percakapan obrolan sudah direset ke awal")


@bot.command(name="help")
async def help_cmd(ctx: commands.Context):
    """Menampilkan panduan penggunaan bot Mooie."""
    guild_id = ctx.guild.id if ctx.guild else None
    if not _is_discord_request_authorized(ctx.author.id, guild_id):
        return
    await send_help_message(ctx.channel)


# -------------------------------------------------------------
# SLASH COMMANDS (/join, /leave, /reset, /help)
# -------------------------------------------------------------
@bot.tree.command(name="join", description="Ajak Mooie bergabung ke Voice Channel Anda.")
async def slash_join(interaction: discord.Interaction):
    guild_id = interaction.guild.id if interaction.guild else None
    if not _is_discord_request_authorized(interaction.user.id, guild_id, require_owner=True):
        await interaction.response.send_message("Akses ditolak: perintah dibatasi untuk pemilik/server yang diizinkan.", ephemeral=True)
        return
    member = interaction.guild.get_member(interaction.user.id) if interaction.guild else None
    if not member:
        await interaction.response.send_message("Perintah ini hanya berlaku di server!", ephemeral=True)
        return

    await interaction.response.defer()
    await handle_join_request(member, interaction.channel, interaction=interaction)


@bot.tree.command(name="leave", description="Keluarkan Mooie dari Voice Channel.")
async def slash_leave(interaction: discord.Interaction):
    guild_id = interaction.guild.id if interaction.guild else None
    if not _is_discord_request_authorized(interaction.user.id, guild_id, require_owner=True):
        await interaction.response.send_message("Akses ditolak: perintah dibatasi untuk pemilik/server yang diizinkan.", ephemeral=True)
        return
    await interaction.response.defer()
    await handle_leave_request(interaction.guild, interaction.channel, interaction=interaction)


@bot.tree.command(name="reset", description="Reset memori percakapan Mooie.")
async def slash_reset(interaction: discord.Interaction):
    guild_id = interaction.guild.id if interaction.guild else None
    if not _is_discord_request_authorized(interaction.user.id, guild_id, require_owner=True):
        await interaction.response.send_message("Akses ditolak: perintah dibatasi untuk pemilik/server yang diizinkan.", ephemeral=True)
        return
    ch_id = interaction.channel.id if interaction.channel else "default"
    reset_conversation(f"discord_{ch_id}", platform="discord")
    await interaction.response.send_message(" Memori percakapan sudah direset ke awal")


# -------------------------------------------------------------
# MAIN RUNNER
# -------------------------------------------------------------
def run_discord_bot():
    if not DISCORD_BOT_TOKEN:
        print("=" * 60)
        print("PERINGATAN: DISCORD_BOT_TOKEN belum diisi di file .env!")
        print("Silakan buka file .env dan isi token bot Discord Anda:")
        print("DISCORD_BOT_TOKEN=token_bot_anda_di_sini")
        print("=" * 60)
        return

    print("Memulai bot Discord Mooie...")
    bot.run(DISCORD_BOT_TOKEN)


if __name__ == "__main__":
    run_discord_bot()
