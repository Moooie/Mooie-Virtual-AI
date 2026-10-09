"""Sistem memori & cache persisten Mooie (memory_cache.json)."""
import json
import os
import re
import time

MEMORY_CACHE_FILE = os.path.abspath("memory_cache.json")


def load_memory_cache() -> dict:
    """Memuat cache ingatan file & fakta dari disk."""
    if os.path.exists(MEMORY_CACHE_FILE):
        try:
            with open(MEMORY_CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"Error membaca memory_cache.json: {e}")
    return {"files": [], "facts": []}


def save_memory_cache(cache_data: dict):
    """Menyimpan ingatan terbaru ke file memory_cache.json."""
    try:
        with open(MEMORY_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error menyimpan memory_cache.json: {e}")


def build_system_prompt_with_memory(base_prompt: str) -> str:
    """Membangun system prompt dinamis lengkap dengan ingatan berkas & fakta."""
    prompt = base_prompt.strip()
    cache = load_memory_cache()
    files = cache.get("files", [])
    if files:
        prompt += "\n\nIngatan Berkas yang Pernah Kamu Pelajari Sebelumnya (Ingat dan rujuk jika pengguna bertanya):\n"
        for idx, item in enumerate(files[-12:], 1):
            prompt += f"{idx}. '{item.get('name')}' ({item.get('category')}, {item.get('timestamp')}): {item.get('summary')}\n"
    return prompt


def add_file_memory(file_name: str, category: str, full_response: str):
    """Mencatat berkas ke memori permanen agar selalu diingat oleh Mooie."""
    cache = load_memory_cache()
    # Bersihkan markdown untuk ringkasan memori
    clean_summary = re.sub(r"```[\s\S]*?```", "", full_response)
    clean_summary = re.sub(r"[*_#`]", "", clean_summary)
    clean_summary = re.sub(r"\s+", " ", clean_summary).strip()[:260]

    files = [f for f in cache.get("files", []) if f.get("name") != file_name]
    files.append({
        "name": file_name,
        "category": category,
        "summary": clean_summary,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    cache["files"] = files[-30:]
    save_memory_cache(cache)
    print(f"Memori berkas '{file_name}' berhasil disimpan ke memory_cache.json.")


def clear_cache():
    """Menghapus seluruh ingatan berkas."""
    save_memory_cache({"files": [], "facts": []})
