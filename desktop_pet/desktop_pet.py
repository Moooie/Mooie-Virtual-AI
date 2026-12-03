"""Mooie Desktop Mascot - Launcher (Tauri v2 Utama + Fallback Electron)

Meluncurkan aplikasi desktop mascot:
1. Default Utama: Tauri v2 (`desktop_pet/src-tauri/target/release/mooie-desktop-pet.exe`) —
   Rust + Windows Native WebView2 DirectComposition, ringan & hemat CPU/GPU.
2. Fallback Darurat (`--electron`): Electron runtime jika binary Tauri belum dibuild atau diminta manual.
"""

import os
import subprocess
import sys
import time


def get_runtime_paths(script_dir):
    """Mengembalikan path binary untuk Tauri v2 dan fallback Electron."""
    return {
        "tauri": os.path.join(script_dir, "src-tauri", "target", "release", "mooie-desktop-pet.exe"),
        "electron": os.path.join(script_dir, "node_modules", "electron", "dist", "electron.exe"),
    }


def resolve_runtime(script_dir, argv=None):
    """Menentukan runtime Desktop Pet berdasarkan argumen CLI dan ketersediaan binary.

    Returns:
        tuple: (runtime_key, runtime_name, cmd_list, working_dir)
    Raises:
        FileNotFoundError: jika `--tauri` diminta paksa tetapi binary belum dibuild.
    """
    args = list(argv) if argv is not None else sys.argv[1:]
    force_tauri = "--tauri" in args
    force_electron = "--electron" in args

    paths = get_runtime_paths(script_dir)
    tauri_exe = paths["tauri"]
    local_electron_exe = paths["electron"]

    if force_tauri:
        if not os.path.isfile(tauri_exe):
            raise FileNotFoundError(
                f"Binary Tauri belum ditemukan: {tauri_exe}. "
                "Jalankan `desktop_pet\\build_tauri.bat` terlebih dahulu."
            )
        return ("tauri", "TAURI v2 (RUST + WEBVIEW2)", [tauri_exe], script_dir)

    if force_electron:
        cmd = [local_electron_exe, script_dir] if os.path.exists(local_electron_exe) else ["npx", "electron", script_dir]
        return ("electron", "ELECTRON (FALLBACK)", cmd, script_dir)

    if os.path.isfile(tauri_exe):
        return ("tauri", "TAURI v2 (RUST + WEBVIEW2)", [tauri_exe], script_dir)

    cmd = [local_electron_exe, script_dir] if os.path.exists(local_electron_exe) else ["npx", "electron", script_dir]
    return ("electron", "ELECTRON (FALLBACK)", cmd, script_dir)


def cleanup_stale_processes(target_exes):
    """Menutup sisa proses mascot lama agar tidak mengunci cache atau membuat instance ganda."""
    try:
        norm_targets = {os.path.normpath(p).lower() for p in target_exes if p}
        import psutil
        for proc in psutil.process_iter(["pid", "name", "exe"]):
            try:
                exe = proc.info.get("exe")
                if exe and os.path.normpath(exe).lower() in norm_targets:
                    proc.kill()
            except Exception:
                pass
    except Exception:
        pass


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    paths = get_runtime_paths(script_dir)

    try:
        _, runtime_name, cmd, run_cwd = resolve_runtime(script_dir, sys.argv[1:])
    except FileNotFoundError as exc:
        print(f"[Launcher Error] {exc}")
        sys.exit(1)

    print("=" * 65)
    print(f"  MOOIE DESKTOP MASCOT ({runtime_name})")
    print("=" * 65)
    print("Meluncurkan aplikasi mascot desktop...")

    restart_history = []
    max_restarts_in_window = 5
    window_seconds = 60

    # Bersihkan env warisan IDE/AppCompat agar WebView2 & Electron berjalan bersih
    clean_env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in ("__COMPAT_LAYER", "ELECTRON_RUN_AS_NODE")
    }

    while True:
        cleanup_stale_processes([paths["tauri"], paths["electron"]])

        try:
            res = subprocess.run(cmd, cwd=run_cwd, env=clean_env)
            if res.returncode == 0:
                print("\n[Mascot] Ditutup secara normal.")
                break

            now = time.time()
            restart_history = [t for t in restart_history if now - t < window_seconds]
            restart_history.append(now)

            if len(restart_history) > max_restarts_in_window:
                print(
                    f"\n[Launcher Error] Terlalu banyak crash beruntun ({len(restart_history)}x dalam {window_seconds}s)."
                )
                break

            print(f"\n[Launcher] {runtime_name} keluar tak terduga (exit code: {res.returncode}).")
            print("[Launcher] Menghidupkan ulang Mooie dalam 2.5 detik...")
            time.sleep(2.5)

        except KeyboardInterrupt:
            print("\n[Mascot] Ditutup oleh pengguna (Ctrl+C). Sampai jumpa!")
            break
        except Exception as e:
            print(f"Gagal meluncurkan {runtime_name}: {e}")
            break


if __name__ == "__main__":
    main()
