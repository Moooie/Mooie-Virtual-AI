"""Panggilan LLM 9router (Vibe-Combos) dengan memori percakapan."""
import time
import re

from modules.config import router_client, LLM_MODEL, SYSTEM_PROMPT
from modules.memory import build_system_prompt_with_memory

# Memori percakapan global
conversation_history = []


def init_conversation():
    """Membuat riwayat percakapan baru dengan system prompt + ingatan."""
    return [{"role": "system", "content": build_system_prompt_with_memory(SYSTEM_PROMPT)}]


conversation_history = init_conversation()


def reset_conversation():
    """Reset riwayat percakapan ke awal (memori tetap ada)."""
    global conversation_history
    conversation_history = init_conversation()


def refresh_system_prompt():
    """Perbarui prompt sistem di riwayat yang sedang berjalan."""
    global conversation_history
    if conversation_history and conversation_history[0].get("role") == "system":
        conversation_history[0]["content"] = build_system_prompt_with_memory(SYSTEM_PROMPT)


def _trim_history():
    """Jaga agar riwayat tidak lebih dari 10 pesan + 1 system prompt."""
    global conversation_history
    if len(conversation_history) > 11:
        conversation_history = [conversation_history[0]] + conversation_history[-10:]


def get_llm_response(user_input: str) -> str:
    """Mengambil respon dari 9router menggunakan Vibe-Combos (teks biasa)."""
    global conversation_history

    conversation_history.append({"role": "user", "content": user_input})
    _trim_history()

    max_retries = 3
    for attempt in range(max_retries):
        try:
            completion = router_client.chat.completions.create(
                model=LLM_MODEL,
                messages=conversation_history,
                temperature=1,
                max_tokens=4000,
            )
            ai_reply = completion.choices[0].message.content
            conversation_history.append({"role": "assistant", "content": ai_reply})
            return ai_reply
        except Exception as e:
            print(f"Percobaan {attempt + 1} gagal (9router): {e}")
            if attempt < max_retries - 1:
                time.sleep(2)

    return "Maaf ya Kak, serverku lagi agak padat nih... Boleh coba tanya sekali lagi?"


def get_multimodal_response(user_text: str, image_base64: str = None, mime_type: str = "image/jpeg") -> str:
    """Mengambil respon dari 9router dengan dukungan input gambar (Vision)."""
    global conversation_history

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

    conversation_history.append({"role": "user", "content": content_payload})
    _trim_history()

    max_retries = 3
    for attempt in range(max_retries):
        try:
            completion = router_client.chat.completions.create(
                model=LLM_MODEL,
                messages=conversation_history,
                temperature=1,
                max_tokens=4000,
            )
            ai_reply = completion.choices[0].message.content
            conversation_history.append({"role": "assistant", "content": ai_reply})
            return ai_reply
        except Exception as e:
            print(f"Percobaan {attempt + 1} gagal (9router Multimodal): {e}")
            if attempt < max_retries - 1:
                time.sleep(2)

    return "Maaf ya Kak, Mooie belum bisa memproses berkas ini sekarang... Coba tanyakan lagi ya~"


def strip_markdown_code_blocks(code_text: str) -> str:
    """Menghapus pembungkus ```kode``` dari hasil LLM."""
    code_text = re.sub(r"^```\w*\n", "", code_text, flags=re.MULTILINE)
    code_text = re.sub(r"```$", "", code_text, flags=re.MULTILINE)
    return code_text
