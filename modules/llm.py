"""Panggilan LLM 9router (Vibe-Combos) dengan memori percakapan berbasis SQLite chat.db."""
import time
import re
from typing import Any, Dict, List, Optional

from modules.config import (
    router_client,
    LLM_MODEL,
    LLM_TEMPERATURE,
    LLM_MAX_TOKENS,
    SYSTEM_PROMPT,
)
from modules.memory import (
    _is_private_platform,
    build_system_prompt_with_memory,
    schedule_post_chat_extraction,
)
from modules.db import save_chat_message, get_chat_history, clear_chat_history

# Cache memori percakapan aktif di RAM (per session_id)
# Format: session_id -> List[dict]
_session_memories: Dict[str, List[Dict[str, Any]]] = {}


def get_session_history(
    session_id: str = "web_default",
    user_query: str = "",
    platform: str = "web",
) -> List[Dict[str, Any]]:
    """Mengambil atau menginisialisasi riwayat pesan aktif untuk session_id tertentu.
    Jika belum ada di RAM, pulihkan 20 pesan terakhir dari SQLite chat.db.
    """
    global _session_memories

    if session_id not in _session_memories:
        system_content = build_system_prompt_with_memory(
            SYSTEM_PROMPT, user_query=user_query, platform=platform, session_id=session_id
        )
        history: List[Dict[str, Any]] = [{"role": "system", "content": system_content}]

        # Pulihkan hingga 20 pesan terakhir dari chat.db
        try:
            db_messages = get_chat_history(session_id, limit=20)
            for msg in db_messages:
                history.append({"role": msg["role"], "content": msg["content"]})
        except Exception as e:
            print(f"Error memulihkan riwayat sesi '{session_id}' dari chat.db: {e}")

        _session_memories[session_id] = history

    return _session_memories[session_id]


def reset_conversation(session_id: Optional[str] = "web_default", platform: str = "web"):
    """Reset riwayat percakapan untuk session_id tertentu (atau semua jika None)."""
    global _session_memories

    if session_id:
        _session_memories[session_id] = [
            {"role": "system", "content": build_system_prompt_with_memory(SYSTEM_PROMPT, platform=platform, session_id=session_id)}
        ]
        try:
            clear_chat_history(session_id)
        except Exception:
            pass
    else:
        _session_memories.clear()
        try:
            clear_chat_history(None)
        except Exception:
            pass


def refresh_system_prompt(session_id: str = "web_default", user_query: str = "", platform: str = "web"):
    """Perbarui prompt sistem di riwayat yang sedang berjalan."""
    global _session_memories
    if session_id in _session_memories and _session_memories[session_id]:
        if _session_memories[session_id][0].get("role") == "system":
            _session_memories[session_id][0]["content"] = build_system_prompt_with_memory(
                SYSTEM_PROMPT, user_query=user_query, platform=platform, session_id=session_id
            )


def _trim_history(history: List[Dict[str, Any]], max_messages: int = 21):
    """Jaga agar riwayat sesi aktif menyimpan hingga 20 pesan (10 percakapan timbal balik) + 1 system prompt."""
    if len(history) > max_messages:
        history[:] = [history[0]] + history[-(max_messages - 1):]


def get_llm_response(
    user_input: str,
    session_id: str = "web_default",
    platform: str = "web",
    user_id: str = "default",
    user_name: str = "User",
) -> str:
    """Mengambil respon dari 9router menggunakan Vibe-Combos (teks biasa),
    sekaligus mencatat interaksi ke SQLite chat.db dan memperbarui konteks ingatan.
    """
    history = get_session_history(session_id, user_query=user_input, platform=platform)

    # Perbarui system prompt dengan ingatan berkas & riwayat chat yang relevan (terisolasi per platform)
    history[0]["content"] = build_system_prompt_with_memory(
        SYSTEM_PROMPT, user_query=user_input, platform=platform, session_id=session_id
    )

    # Catat pesan user ke memori sesi aktif
    history.append({"role": "user", "content": user_input})
    _trim_history(history)

    # Catat ke SQLite chat.db
    try:
        save_chat_message(
            session_id=session_id,
            role="user",
            content=user_input,
            platform=platform,
            user_id=user_id,
            user_name=user_name,
        )
    except Exception as e:
        print(f"Error mencatat pesan user ke chat.db: {e}")

    max_retries = 3
    ai_reply = "Maaf, serverku lagi agak padat nih... Boleh coba tanya sekali lagi ya?"

    for attempt in range(max_retries):
        try:
            completion = router_client.chat.completions.create(
                model=LLM_MODEL,
                messages=history,
                temperature=LLM_TEMPERATURE,
                max_tokens=4000,
            )
            ai_reply = completion.choices[0].message.content
            history.append({"role": "assistant", "content": ai_reply})
            _trim_history(history)

            # Catat respon asisten ke SQLite chat.db
            try:
                save_chat_message(
                    session_id=session_id,
                    role="assistant",
                    content=ai_reply,
                    platform=platform,
                    user_id="mooie",
                    user_name="Mooie",
                )
            except Exception as e:
                print(f"Error mencatat respon asisten ke chat.db: {e}")

            # Fase 2: Background Semantic Micro-Extractor pasca-chat (0 ms dampak latensi, khusus platform privat PC)
            if _is_private_platform(platform):
                schedule_post_chat_extraction(
                    user_text=user_input,
                    ai_reply=ai_reply,
                    session_id=session_id,
                    platform=platform,
                )

            return ai_reply
        except Exception as e:
            print(f"Percobaan {attempt + 1} gagal (9router): {e}")
            if attempt < max_retries - 1:
                time.sleep(2)

    return ai_reply


def get_multimodal_response(
    user_text: str,
    image_base64: str = None,
    mime_type: str = "image/jpeg",
    session_id: str = "web_default",
    platform: str = "web",
    user_id: str = "default",
    user_name: str = "User",
    max_tokens: Optional[int] = None,
) -> str:
    """Mengambil respon dari 9router dengan dukungan input gambar (Vision),
    sekaligus mencatat interaksi ke SQLite chat.db dan memperbarui konteks ingatan.
    """
    effective_max_tokens = max_tokens if max_tokens is not None else LLM_MAX_TOKENS
    history = get_session_history(session_id, user_query=user_text, platform=platform)

    # Perbarui system prompt dengan ingatan berkas & riwayat chat yang relevan (terisolasi per platform)
    history[0]["content"] = build_system_prompt_with_memory(
        SYSTEM_PROMPT, user_query=user_text, platform=platform, session_id=session_id
    )

    if image_base64:
        content_payload = [
            {"type": "text", "text": user_text},
            {
                "type": "image_url",
                "image_url": {"url": f"data:{mime_type};base64,{image_base64}"},
            },
        ]
    else:
        content_payload = user_text

    history.append({"role": "user", "content": content_payload})
    _trim_history(history)

    # Catat ke SQLite chat.db (teks saja untuk DB)
    try:
        save_chat_message(
            session_id=session_id,
            role="user",
            content=user_text,
            platform=platform,
            user_id=user_id,
            user_name=user_name,
            metadata={"has_image": True, "mime": mime_type},
        )
    except Exception as e:
        print(f"Error mencatat pesan multimodal ke chat.db: {e}")

    max_retries = 3
    ai_reply = "Maaf, Mooie belum bisa memproses berkas ini sekarang... Coba tanyakan lagi ya~"

    for attempt in range(max_retries):
        try:
            completion = router_client.chat.completions.create(
                model=LLM_MODEL,
                messages=history,
                temperature=LLM_TEMPERATURE,
                max_tokens=effective_max_tokens,
            )
            choice = completion.choices[0]
            ai_reply = choice.message.content or ""
            if not ai_reply.strip():
                reasoning_chars = len(getattr(choice.message, "reasoning_content", "") or "")
                print(
                    f"[LLM] Balasan multimodal kosong | model={LLM_MODEL} "
                    f"finish={choice.finish_reason} reasoning={reasoning_chars}ch "
                    f"max_tokens={effective_max_tokens}"
                )
                if attempt < max_retries - 1:
                    time.sleep(2)
                continue
            history.append({"role": "assistant", "content": ai_reply})
            _trim_history(history)

            try:
                save_chat_message(
                    session_id=session_id,
                    role="assistant",
                    content=ai_reply,
                    platform=platform,
                    user_id="mooie",
                    user_name="Mooie",
                )
            except Exception as e:
                print(f"Error mencatat respon multimodal ke chat.db: {e}")

            if _is_private_platform(platform) and user_text:
                schedule_post_chat_extraction(
                    user_text=user_text,
                    ai_reply=ai_reply,
                    session_id=session_id,
                    platform=platform,
                )

            return ai_reply
        except Exception as e:
            print(f"Percobaan {attempt + 1} gagal (9router Multimodal): {e}")
            if attempt < max_retries - 1:
                time.sleep(2)

    return ai_reply


def stream_multimodal_response(
    user_text: str,
    image_base64: Optional[str] = None,
    mime_type: str = "image/jpeg",
    session_id: str = "web_default",
    platform: str = "web",
    user_id: str = "default",
    user_name: str = "User",
    max_tokens: Optional[int] = None,
    extra_system_prompt: str = "",
    cancel_event: Any = None,
):
    """Mengalirkan respon token-by-token dari 9router secara streaming,
    sekaligus mencatat riwayat obrolan ke SQLite chat.db setelah streaming tuntas.
    Mendukung pembatalan dini via cancel_event (barge-in) serta pembelajaran preferensi & tension.
    """
    effective_max_tokens = max_tokens if max_tokens is not None else LLM_MAX_TOKENS
    history = get_session_history(session_id, user_query=user_text, platform=platform)

    sys_content = build_system_prompt_with_memory(
        SYSTEM_PROMPT, user_query=user_text, platform=platform, session_id=session_id
    )
    if extra_system_prompt:
        sys_content += f"\n\n[Instruksi Khusus]: {extra_system_prompt}"
    history[0]["content"] = sys_content

    if image_base64:
        content_payload = [
            {"type": "text", "text": user_text},
            {
                "type": "image_url",
                "image_url": {"url": f"data:{mime_type};base64,{image_base64}"},
            },
        ]
    else:
        content_payload = user_text

    history.append({"role": "user", "content": content_payload})
    _trim_history(history)

    # Catat pertanyaan ke chat.db
    try:
        save_chat_message(
            session_id=session_id,
            role="user",
            content=user_text,
            platform=platform,
            user_id=user_id,
            user_name=user_name,
            metadata={"has_image": bool(image_base64), "mime": mime_type},
        )
    except Exception as e:
        print(f"Error mencatat pesan user ke chat.db: {e}")

    full_chunks = []
    reasoning_chars = 0
    finish_reason = None
    cancelled = False
    try:
        stream = router_client.chat.completions.create(
            model=LLM_MODEL,
            messages=history,
            temperature=LLM_TEMPERATURE,
            max_tokens=effective_max_tokens,
            stream=True,
            timeout=25.0,
        )
        for chunk in stream:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                try:
                    stream.close()
                except Exception:
                    pass
                break
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            if choice.finish_reason:
                finish_reason = choice.finish_reason
            delta = choice.delta if choice.delta else None
            if delta is None:
                continue
            reasoning_chars += len(getattr(delta, "reasoning_content", "") or "")
            text = delta.content or ""
            if text:
                full_chunks.append(text)
                yield text

        complete_text = "".join(full_chunks).strip()
        if not complete_text and not cancelled:
            print(
                f"[LLM] Balasan kosong | model={LLM_MODEL} finish={finish_reason} "
                f"reasoning={reasoning_chars}ch max_tokens={effective_max_tokens}"
            )
        elif complete_text:
            history.append({"role": "assistant", "content": complete_text})
            _trim_history(history)
            try:
                save_chat_message(
                    session_id=session_id,
                    role="assistant",
                    content=complete_text,
                    platform=platform,
                    user_id="mooie",
                    user_name="Mooie",
                )
            except Exception as e:
                print(f"Error mencatat respon asisten streaming ke chat.db: {e}")

            if _is_private_platform(platform) and not cancelled:
                schedule_post_chat_extraction(
                    user_text=user_text,
                    ai_reply=complete_text,
                    session_id=session_id,
                    platform=platform,
                )

    except Exception as e:
        if not cancelled:
            print(f"Error streaming dari 9router: {e}")
            fallback = "Maaf, ada kendala koneksi ke 9router saat ini."
            yield fallback


def strip_markdown_code_blocks(code_text: str) -> str:
    """Menghapus pembungkus ```kode``` dari hasil LLM."""
    code_text = re.sub(r"^```\w*\n", "", code_text, flags=re.MULTILINE)
    code_text = re.sub(r"```$", "", code_text, flags=re.MULTILINE)
    return code_text
