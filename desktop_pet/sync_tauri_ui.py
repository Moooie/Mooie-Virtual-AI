"""Sinkronisasi aset frontend ramping ke desktop_pet/src-tauri/ui_dist.

Menjaga satu sumber kebenaran (desktop_pet/index.html, styles.css, renderer.js,
js/*.js, tauri_bridge.js) tanpa membungkus file .vrm atau node_modules/electron
ke dalam binary Rust. File .vrm dibaca on-demand dari disk lewat protokol `mooieasset://`.
"""

import glob
import os
import shutil

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(SCRIPT_DIR, "src-tauri", "ui_dist")

STATIC_FILES = [
    "index.html",
    "styles.css",
    "renderer.js",
    "tauri_bridge.js",
    os.path.join("node_modules", "three", "build", "three.module.js"),
    os.path.join("node_modules", "three", "examples", "jsm", "loaders", "GLTFLoader.js"),
    os.path.join("node_modules", "three", "examples", "jsm", "utils", "BufferGeometryUtils.js"),
    os.path.join("node_modules", "@pixiv", "three-vrm", "lib", "three-vrm.module.js"),
]


def _collect_files():
    files = list(STATIC_FILES)
    js_dir = os.path.join(SCRIPT_DIR, "js")
    if os.path.isdir(js_dir):
        for full_path in sorted(glob.glob(os.path.join(js_dir, "*.js"))):
            files.append(os.path.relpath(full_path, SCRIPT_DIR))
    return files


def sync_ui():
    if os.path.exists(DIST_DIR):
        shutil.rmtree(DIST_DIR)
    os.makedirs(DIST_DIR, exist_ok=True)

    files_to_copy = _collect_files()
    total_bytes = 0
    for rel_path in files_to_copy:
        src = os.path.join(SCRIPT_DIR, rel_path)
        dst = os.path.join(DIST_DIR, rel_path)
        if not os.path.isfile(src):
            raise FileNotFoundError(f"File frontend tidak ditemukan: {src}")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        total_bytes += os.path.getsize(dst)

    print(f"[sync_tauri_ui] Tersinkronisasi {len(files_to_copy)} file ({total_bytes / 1024 / 1024:.2f} MB) -> {DIST_DIR}")


if __name__ == "__main__":
    sync_ui()
