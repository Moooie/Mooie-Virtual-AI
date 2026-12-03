use std::fs;
use std::path::{Path, PathBuf};

fn collect_ui_dist_paths(dir: &Path, dirs: &mut Vec<PathBuf>, files: &mut Vec<PathBuf>) {
    dirs.push(dir.to_path_buf());
    let Ok(entries) = fs::read_dir(dir) else {
        return;
    };
    let mut children: Vec<PathBuf> = entries.flatten().map(|e| e.path()).collect();
    children.sort();
    for path in children {
        if path.is_dir() {
            collect_ui_dist_paths(&path, dirs, files);
        } else if path.is_file() {
            files.push(path);
        }
    }
}

fn fnv1a_update(mut hash: u64, bytes: &[u8]) -> u64 {
    const FNV_PRIME: u64 = 0x1000_0000_01b3;
    for &b in bytes {
        hash ^= b as u64;
        hash = hash.wrapping_mul(FNV_PRIME);
    }
    hash
}

fn emit_ui_dist_rerun_directives() {
    let ui_dist_dir = Path::new("ui_dist");
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=tauri.conf.json");
    println!("cargo:rerun-if-changed=icons/icon.ico");
    println!("cargo:rerun-if-changed=icons/32x32.png");
    println!("cargo:rerun-if-changed=icons/128x128.png");
    println!("cargo:rerun-if-changed=../tray.png");
    println!("cargo:rerun-if-changed={}", ui_dist_dir.display());

    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for asset in [
        "tauri.conf.json",
        "icons/icon.ico",
        "icons/32x32.png",
        "icons/128x128.png",
        "../tray.png",
    ] {
        hash = fnv1a_update(hash, asset.as_bytes());
        hash = fnv1a_update(hash, b"\0");
        if let Ok(bytes) = fs::read(asset) {
            hash = fnv1a_update(hash, &bytes);
        }
        hash = fnv1a_update(hash, b"\n");
    }

    if ui_dist_dir.is_dir() {
        let mut dirs = Vec::new();
        let mut files = Vec::new();
        collect_ui_dist_paths(ui_dist_dir, &mut dirs, &mut files);

        for d in &dirs {
            println!("cargo:rerun-if-changed={}", d.display());
        }
        for f in &files {
            println!("cargo:rerun-if-changed={}", f.display());
            hash = fnv1a_update(hash, f.to_string_lossy().as_bytes());
            hash = fnv1a_update(hash, b"\0");
            if let Ok(bytes) = fs::read(f) {
                hash = fnv1a_update(hash, &bytes);
            }
            hash = fnv1a_update(hash, b"\n");
        }
    }

    // Changing this env fingerprint guarantees rustc re-expands tauri::generate_context!()
    // whenever any frontend asset in ui_dist or icon/tray asset changes.
    println!("cargo:rustc-env=MOOIE_UI_DIST_FINGERPRINT={:016x}", hash);
}

fn main() {
    emit_ui_dist_rerun_directives();
    tauri_build::build()
}
