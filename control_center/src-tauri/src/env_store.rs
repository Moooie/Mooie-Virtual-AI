//! Line-preserving atomic `.env` parser and writer for Mooie Control Center.
//!
//! Security rule: Secret keys are NEVER returned by `load_config` (their `value` is always `""`),
//! and secret values are NEVER logged or printed anywhere in this module.

use std::collections::{HashMap, HashSet};
use std::fs::{self, File};
use std::io::Write;
use std::path::Path;
use std::sync::atomic::{AtomicU64, Ordering};
use std::thread;
use std::time::Duration;

use serde::Serialize;

static ENV_TMP_COUNTER: AtomicU64 = AtomicU64::new(1);

/// Exact set of secret environment keys masked by `load_config`.
pub const SECRET_KEYS: &[&str] = &[
    "NINEROUTER_API_KEY",
    "GROQ_API_KEY",
    "FISH_API_KEY",
    "FISH_MODEL_ID",
    "DISCORD_BOT_TOKEN",
];

/// Explicit static allowlist of known Mooie configuration keys (merged with keys parsed from `.env.example`).
/// Prevents writing arbitrary Python/OS runtime injection variables such as `PYTHONPATH` or `PYTHONSTARTUP`.
const KNOWN_ALLOWED_ENV_KEYS: &[&str] = &[
    // Server & ports
    "PORT",
    "WS_PORT",
    "GAMEWATCHER_PORT",
    // LLM & 9router
    "NINEROUTER_BASE_URL",
    "NINEROUTER_API_KEY",
    "LLM_MODEL",
    "LLM_TEMPERATURE",
    "LLM_MAX_TOKENS",
    "VLM_MODEL",
    "VLM_MAX_TOKENS",
    // STT (Groq Whisper)
    "GROQ_API_KEY",
    "STT_MODEL",
    "STT_LANGUAGE",
    "STT_PROMPT",
    "STT_NOISE_GATE_BAND",
    "STT_HIGHPASS_HZ",
    "STT_MIN_AUDIO_SECONDS",
    "STT_MIN_VOICED_RATIO",
    "STT_NO_SPEECH_MAX",
    "STT_HALLUCINATION_BLOCKLIST",
    "STT_HALLUCINATION_MAX_SECONDS",
    // TTS (Fish Audio)
    "FISH_API_KEY",
    "FISH_MODEL_ID",
    "FISH_TTS_ENGINE",
    "TTS_SPEED",
    "FISH_TEMPERATURE",
    "FISH_TOP_P",
    "FISH_REPETITION_PENALTY",
    // Privacy & retention
    "ALLOW_USER_NAME_MENTION",
    "USER_NAME",
    "USER_FILTER_NAMES",
    "AUTO_DELETE_DAYS",
    // Discord & access control
    "DISCORD_BOT_TOKEN",
    "DISCORD_OWNER_IDS",
    "DISCORD_ALLOWED_GUILD_IDS",
    // Game Watcher & screen capture
    "TARGET_MONITOR",
    "CAPTURE_WIDTH",
    "CAPTURE_HEIGHT",
    "CAPTURE_QUALITY",
    "GAMEWATCHER_REALTIME_SPEAK",
    "STATIC_DIFF_THRESHOLD",
    "AFK_CYCLES_TRIGGER",
    // YouTube Live Chat
    "YOUTUBE_LIVE_URL",
    "YOUTUBE_CHAT_ENABLED",
    "YOUTUBE_CHAT_INTERVAL",
    "YOUTUBE_CHAT_ONLY_MENTION",
    // Subconscious idle
    "ENABLE_SUBCONSCIOUS_IDLE",
    "SUBCONSCIOUS_IDLE_MINUTES",
    "SUBCONSCIOUS_MAX_BURST",
    // Backup
    "WEEKLY_BACKUP_ENABLED",
    "BACKUP_INTERVAL_DAYS",
    "BACKUP_MAX_KEEP",
    "BACKUP_DEST_DIR",
    // Browser & Piano
    "PLAYWRIGHT_BROWSERS_PATH",
    "BROWSER_PROFILE_DIR",
    "BROWSER_ENGINE",
    "BROWSER_HEADLESS",
    "BROWSER_EPHEMERAL",
    "BROWSER_KILLSWITCH_KEY",
    "PIANO_ENABLED",
    "PIANO_URL",
    "PIANO_BPM",
    // Voice & VAD
    "VOICE_MODE",
    "VOICE_DUPLEX_PREFETCH",
    "VOICE_DUPLEX_ENERGY_RATIO",
    "VOICE_DUPLEX_MAX_FALSE_BARGEINS",
    "MIC_MODE",
    "VAD_SILENCE_TIMEOUT",
    "VAD_ENERGY_THRESHOLD",
    "VAD_MAX_SPEECH_TIMEOUT",
    "VAD_NOISE_RATIO",
    "VAD_BAND_RATIO",
    "VAD_THRESHOLD_MAX",
    "VAD_SPECTRAL_BAND",
    "VAD_SPECTRAL_FLOOR_RATIO",
    "VAD_SEGMENT_BAND_MIN",
    "MIC_FAN_FILTER",
    "MIC_AUTO_GAIN",
    "AUDIO_INPUT_DEVICE",
    "VAD_VOICE_GAP_TIMEOUT",
    "VAD_HARMONY_MIN",
    "VAD_VOICED_BAND_MIN",
    "VAD_MIN_VOICED_RATIO",
    "VAD_BREATH_BAND",
    "VAD_BREATH_FLOOR_RATIO",
    "VAD_BREATH_MAX_GAP",
    // Sleep schedule
    "SLEEP_ENABLED",
    "SLEEP_START",
    "SLEEP_END",
    "SLEEP_REPLY_COOLDOWN_MINUTES",
    "SLEEP_RETURN_IDLE_MINUTES",
];

fn build_allowed_env_keys(workspace_root: &Path) -> HashSet<String> {
    let mut allowed: HashSet<String> = KNOWN_ALLOWED_ENV_KEYS
        .iter()
        .map(|k| (*k).to_string())
        .collect();
    let example_path = workspace_root.join(".env.example");
    if let Ok((example_keys, _)) = parse_file_to_map(&example_path) {
        for key in example_keys {
            allowed.insert(key);
        }
    }
    allowed
}

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct EnvEntry {
    pub key: String,
    pub value: String,
    pub secret: bool,
    pub has_value: bool,
    pub in_file: bool,
}

#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
pub struct LoadConfigResponse {
    pub entries: Vec<EnvEntry>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum QuoteStyle {
    None,
    Double,
    Single,
}

#[derive(Debug, Clone)]
struct ParsedLine {
    key: String,
    value: String,
    quote: QuoteStyle,
    prefix: String,
}

pub fn is_secret_key(key: &str) -> bool {
    SECRET_KEYS
        .iter()
        .any(|secret| secret.eq_ignore_ascii_case(key.trim()))
}

fn is_valid_env_key(key: &str) -> bool {
    !key.is_empty()
        && key
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_')
}

fn parse_env_line(line: &str) -> Option<ParsedLine> {
    let trimmed_start = line.trim_start();
    if trimmed_start.is_empty() || trimmed_start.starts_with('#') {
        return None;
    }

    let eq_idx = line.find('=')?;
    let raw_left = &line[..eq_idx];
    let key_trimmed = raw_left.trim();
    if !is_valid_env_key(key_trimmed) {
        return None;
    }

    let leading_ws_len = raw_left.len() - raw_left.trim_start().len();
    let prefix = raw_left[..leading_ws_len].to_string();

    let raw_right = line[eq_idx + 1..].trim();
    let (value, quote) = if raw_right.len() >= 2
        && raw_right.starts_with('"')
        && raw_right.ends_with('"')
    {
        (
            raw_right[1..raw_right.len() - 1].to_string(),
            QuoteStyle::Double,
        )
    } else if raw_right.len() >= 2 && raw_right.starts_with('\'') && raw_right.ends_with('\'') {
        (
            raw_right[1..raw_right.len() - 1].to_string(),
            QuoteStyle::Single,
        )
    } else {
        (raw_right.to_string(), QuoteStyle::None)
    };

    Some(ParsedLine {
        key: key_trimmed.to_string(),
        value,
        quote,
        prefix,
    })
}

fn sanitize_value(raw: &str) -> String {
    raw.chars()
        .filter(|&c| c != '\r' && c != '\n' && c != '\0' && (!c.is_control() || c == '\t'))
        .collect()
}

fn escape_double_quoted(clean: &str) -> String {
    clean.replace('\\', "\\\\").replace('"', "\\\"")
}

fn format_env_value(value: &str, preferred_quote: QuoteStyle) -> String {
    let clean = sanitize_value(value);
    match preferred_quote {
        QuoteStyle::Double => format!("\"{}\"", escape_double_quoted(&clean)),
        QuoteStyle::Single => {
            if !clean.contains('\'') {
                format!("'{}'", clean)
            } else {
                format!("\"{}\"", escape_double_quoted(&clean))
            }
        }
        QuoteStyle::None => {
            let needs_quotes = clean.starts_with(char::is_whitespace)
                || clean.ends_with(char::is_whitespace)
                || clean.contains('#')
                || clean.contains('"')
                || clean.contains('\'');
            if needs_quotes {
                format!("\"{}\"", escape_double_quoted(&clean))
            } else {
                clean
            }
        }
    }
}

/// Parses an env file into an ordered list of unique keys (preserving first-seen order)
/// and a map of key -> effective value (last occurrence wins, matching Python `load_env_file`).
fn parse_file_to_map(path: &Path) -> Result<(Vec<String>, HashMap<String, String>), String> {
    if !path.is_file() {
        return Ok((Vec::new(), HashMap::new()));
    }

    let content =
        fs::read_to_string(path).map_err(|e| format!("Gagal membaca {}: {}", path.display(), e))?;

    let mut order = Vec::new();
    let mut seen = HashSet::new();
    let mut map = HashMap::new();

    for raw_line in content.lines() {
        if let Some(parsed) = parse_env_line(raw_line) {
            if seen.insert(parsed.key.clone()) {
                order.push(parsed.key.clone());
            }
            map.insert(parsed.key, parsed.value);
        }
    }

    Ok((order, map))
}

/// Loads `.env` merged with defaults from `.env.example` for keys absent in `.env`.
/// Secret entries ALWAYS return `value: ""` to prevent leaking credentials over IPC.
pub fn load_config_from_dir(workspace_root: &Path) -> Result<LoadConfigResponse, String> {
    let example_path = workspace_root.join(".env.example");
    let env_path = workspace_root.join(".env");

    let (example_order, example_map) = parse_file_to_map(&example_path)?;
    let (env_order, env_map) = parse_file_to_map(&env_path)?;

    let mut entries = Vec::new();
    let mut emitted = HashSet::new();

    for key in example_order {
        emitted.insert(key.clone());
        let secret = is_secret_key(&key);
        if let Some(actual) = env_map.get(&key) {
            entries.push(EnvEntry {
                key,
                value: if secret {
                    String::new()
                } else {
                    actual.clone()
                },
                secret,
                has_value: !actual.trim().is_empty(),
                in_file: true,
            });
        } else {
            let default_val = example_map.get(&key).cloned().unwrap_or_default();
            entries.push(EnvEntry {
                key,
                value: if secret {
                    String::new()
                } else {
                    default_val.clone()
                },
                secret,
                // Do not treat placeholder strings from .env.example as configured secrets
                has_value: if secret {
                    false
                } else {
                    !default_val.trim().is_empty()
                },
                in_file: false,
            });
        }
    }

    for key in env_order {
        if emitted.insert(key.clone()) {
            let secret = is_secret_key(&key);
            let actual = env_map.get(&key).cloned().unwrap_or_default();
            entries.push(EnvEntry {
                key,
                value: if secret {
                    String::new()
                } else {
                    actual.clone()
                },
                secret,
                has_value: !actual.trim().is_empty(),
                in_file: true,
            });
        }
    }

    Ok(LoadConfigResponse { entries })
}

/// Reveals a single secret key directly from `.env` (never from `.env.example` placeholders).
pub fn reveal_secret_from_dir(workspace_root: &Path, key: &str) -> Result<String, String> {
    let trimmed = key.trim();
    if !is_secret_key(trimmed) {
        return Err(format!("Kunci '{}' bukan kunci rahasia yang terdaftar.", trimmed));
    }
    let env_path = workspace_root.join(".env");
    let (_, env_map) = parse_file_to_map(&env_path)?;
    Ok(env_map.get(trimmed).cloned().unwrap_or_default())
}

/// Internal helper to read a raw value from `.env` (falling back to `.env.example` only for non-secret keys).
pub fn read_effective_value(workspace_root: &Path, key: &str) -> Option<String> {
    let trimmed = key.trim();
    let env_path = workspace_root.join(".env");
    if let Ok((_, env_map)) = parse_file_to_map(&env_path) {
        if let Some(v) = env_map.get(trimmed) {
            return Some(v.clone());
        }
    }
    if !is_secret_key(trimmed) {
        let example_path = workspace_root.join(".env.example");
        if let Ok((_, example_map)) = parse_file_to_map(&example_path) {
            if let Some(v) = example_map.get(trimmed) {
                return Some(v.clone());
            }
        }
    }
    None
}

/// Atomically updates `.env` in `workspace_root` while preserving comments, blank lines,
/// ordering, and quoting style. Returns the sorted list of keys written.
pub fn save_env_updates(
    workspace_root: &Path,
    updates: &HashMap<String, String>,
) -> Result<Vec<String>, String> {
    if updates.is_empty() {
        return Ok(Vec::new());
    }

    let allowed_keys = build_allowed_env_keys(workspace_root);
    for key in updates.keys() {
        if !is_valid_env_key(key) {
            return Err(format!("Nama kunci environment tidak valid: '{}'", key));
        }
        if !allowed_keys.contains(key) {
            return Err(format!(
                "Kunci environment '{}' tidak termasuk dalam daftar kunci Mooie yang diizinkan.",
                key
            ));
        }
    }

    let env_path = workspace_root.join(".env");
    let existing = if env_path.is_file() {
        fs::read_to_string(&env_path)
            .map_err(|e| format!("Gagal membaca .env: {}", e))?
    } else {
        String::new()
    };

    let line_ending = if existing.contains("\r\n") {
        "\r\n"
    } else if existing.is_empty() && cfg!(windows) {
        "\r\n"
    } else {
        "\n"
    };
    let had_trailing_newline = existing.ends_with('\n');

    let mut out_lines: Vec<String> = Vec::new();
    let mut matched_keys: HashSet<String> = HashSet::new();

    if !existing.is_empty() {
        for raw_line in existing.split('\n') {
            let line = raw_line.strip_suffix('\r').unwrap_or(raw_line);
            if let Some(parsed) = parse_env_line(line) {
                if let Some(new_val) = updates.get(&parsed.key) {
                    matched_keys.insert(parsed.key.clone());
                    let formatted = format_env_value(new_val, parsed.quote);
                    out_lines.push(format!("{}{}={}", parsed.prefix, parsed.key, formatted));
                    continue;
                }
            }
            out_lines.push(line.to_string());
        }
    }

    // Remove the artificial trailing empty slot created by split('\n') when file ended with newline
    if had_trailing_newline && out_lines.last().map(|s| s.is_empty()).unwrap_or(false) {
        out_lines.pop();
    }

    // Append keys not yet present in `.env` in deterministic sorted order
    let mut to_append: Vec<(&String, &String)> = updates
        .iter()
        .filter(|(k, _)| !matched_keys.contains(*k))
        .collect();
    to_append.sort_by(|a, b| a.0.cmp(b.0));

    for (key, val) in to_append {
        let formatted = format_env_value(val, QuoteStyle::None);
        out_lines.push(format!("{}={}", key, formatted));
    }

    let mut final_content = out_lines.join(line_ending);
    if had_trailing_newline || existing.is_empty() {
        final_content.push_str(line_ending);
    }

    // Atomic write: write + sync to unique `.env.<pid>.<counter>.tmp` in the same directory, then rename onto `.env`
    let tmp_counter = ENV_TMP_COUNTER.fetch_add(1, Ordering::Relaxed);
    let tmp_name = format!(".env.{}.{}.tmp", std::process::id(), tmp_counter);
    let tmp_path = workspace_root.join(&tmp_name);
    {
        let mut f = File::create(&tmp_path)
            .map_err(|e| format!("Gagal membuat file sementara {}: {}", tmp_name, e))?;
        f.write_all(final_content.as_bytes())
            .map_err(|e| format!("Gagal menulis {}: {}", tmp_name, e))?;
        f.sync_all()
            .map_err(|e| format!("Gagal sinkronisasi {} ke disk: {}", tmp_name, e))?;
    }

    let mut last_err = None;
    for attempt in 0..3 {
        match fs::rename(&tmp_path, &env_path) {
            Ok(()) => {
                last_err = None;
                break;
            }
            Err(e) => {
                last_err = Some(e);
                if attempt < 2 {
                    thread::sleep(Duration::from_millis(30));
                }
            }
        }
    }

    if let Some(err) = last_err {
        let _ = fs::remove_file(&tmp_path);
        return Err(format!("Gagal menyimpan .env secara atomik: {}", err));
    }

    let mut written: Vec<String> = updates.keys().cloned().collect();
    written.sort();
    Ok(written)
}

/// Computes the ordered, deduplicated list of service IDs that require a restart
/// when any boot-only configuration key is modified.
pub fn compute_restart_required(updated_keys: &[String]) -> Vec<String> {
    let mut needs_server = false;
    let mut needs_desktop_pet = false;
    let mut needs_game_watcher = false;
    let mut needs_discord_bot = false;

    for key in updated_keys {
        match key.as_str() {
            "PORT" => {
                needs_server = true;
            }
            "WS_PORT" => {
                needs_server = true;
                needs_desktop_pet = true;
            }
            "GAMEWATCHER_PORT" => {
                needs_game_watcher = true;
            }
            "DISCORD_BOT_TOKEN" => {
                needs_discord_bot = true;
            }
            "NINEROUTER_BASE_URL"
            | "NINEROUTER_API_KEY"
            | "GROQ_API_KEY"
            | "FISH_API_KEY" => {
                needs_server = true;
                needs_game_watcher = true;
                needs_discord_bot = true;
            }
            _ => {}
        }
    }

    let mut res = Vec::new();
    if needs_server {
        res.push("server".to_string());
    }
    if needs_desktop_pet {
        res.push("desktop_pet".to_string());
    }
    if needs_game_watcher {
        res.push("game_watcher".to_string());
    }
    if needs_discord_bot {
        res.push("discord_bot".to_string());
    }
    res
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicU64, Ordering};

    static TEST_COUNTER: AtomicU64 = AtomicU64::new(1);

    struct TempDirGuard {
        path: PathBuf,
    }

    impl TempDirGuard {
        fn new(label: &str) -> Self {
            let id = TEST_COUNTER.fetch_add(1, Ordering::Relaxed);
            let dir = std::env::temp_dir().join(format!(
                "mooie_cc_env_test_{}_{}_{}",
                std::process::id(),
                label,
                id
            ));
            let _ = fs::remove_dir_all(&dir);
            fs::create_dir_all(&dir).expect("create temp test dir");
            Self { path: dir }
        }
    }

    impl Drop for TempDirGuard {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.path);
        }
    }

    #[test]
    fn preserves_comments_blank_lines_order_and_quotes() {
        let dir = TempDirGuard::new("preserve");
        let original = concat!(
            "# Header comment\r\n",
            "\r\n",
            "USER_NAME=OldUser\r\n",
            "# Quoted prompt\r\n",
            "STT_PROMPT=\"Prompt lama\"\r\n",
            "SINGLE_KEY='single_old'\r\n",
            "UNCHANGED=keep_me\r\n",
        );
        fs::write(dir.path.join(".env"), original).unwrap();
        fs::write(
            dir.path.join(".env.example"),
            "USER_NAME=\nSTT_PROMPT=\nSINGLE_KEY=\nAPPENDED_KEY=\n",
        )
        .unwrap();

        let mut updates = HashMap::new();
        updates.insert("USER_NAME".to_string(), "NewUser".to_string());
        updates.insert(
            "STT_PROMPT".to_string(),
            "Prompt baru bersama Mooie.".to_string(),
        );
        updates.insert("SINGLE_KEY".to_string(), "single_new".to_string());
        updates.insert("APPENDED_KEY".to_string(), "added_val".to_string());

        let written = save_env_updates(&dir.path, &updates).unwrap();
        assert_eq!(
            written,
            vec!["APPENDED_KEY", "SINGLE_KEY", "STT_PROMPT", "USER_NAME"]
        );
        let remaining_tmps: Vec<String> = fs::read_dir(&dir.path)
            .unwrap()
            .flatten()
            .map(|e| e.file_name().to_string_lossy().into_owned())
            .filter(|n| n.ends_with(".tmp"))
            .collect();
        assert!(
            remaining_tmps.is_empty(),
            "temporary .env.*.tmp files must be cleaned up by atomic rename, found: {:?}",
            remaining_tmps
        );

        let updated = fs::read_to_string(dir.path.join(".env")).unwrap();
        let expected = concat!(
            "# Header comment\r\n",
            "\r\n",
            "USER_NAME=NewUser\r\n",
            "# Quoted prompt\r\n",
            "STT_PROMPT=\"Prompt baru bersama Mooie.\"\r\n",
            "SINGLE_KEY='single_new'\r\n",
            "UNCHANGED=keep_me\r\n",
            "APPENDED_KEY=added_val\r\n",
        );
        assert_eq!(updated, expected);
    }

    #[test]
    fn load_config_masks_secrets_and_merges_example_defaults() {
        let dir = TempDirGuard::new("mask");
        let example = concat!(
            "NINEROUTER_BASE_URL=http://localhost:20128/v1\n",
            "NINEROUTER_API_KEY=placeholder_9router\n",
            "GROQ_API_KEY=placeholder_groq\n",
            "FISH_API_KEY=placeholder_fish\n",
            "FISH_MODEL_ID=placeholder_model\n",
            "DISCORD_BOT_TOKEN=placeholder_discord\n",
            "VOICE_MODE=turn_based\n",
        );
        let actual_env = concat!(
            "NINEROUTER_API_KEY=dummy_test_secret_alpha\n",
            "GROQ_API_KEY=\n",
            "VOICE_MODE=duplex\n",
            "EXTRA_LOCAL_KEY=hello\n",
        );
        fs::write(dir.path.join(".env.example"), example).unwrap();
        fs::write(dir.path.join(".env"), actual_env).unwrap();

        let cfg = load_config_from_dir(&dir.path).unwrap();
        let by_key: HashMap<&str, &EnvEntry> =
            cfg.entries.iter().map(|e| (e.key.as_str(), e)).collect();

        // Secret present in .env: masked value "", has_value = true, in_file = true
        let nr = by_key["NINEROUTER_API_KEY"];
        assert!(nr.secret);
        assert_eq!(nr.value, "");
        assert!(nr.has_value);
        assert!(nr.in_file);

        // Secret present in .env but empty: masked "", has_value = false, in_file = true
        let groq = by_key["GROQ_API_KEY"];
        assert!(groq.secret);
        assert_eq!(groq.value, "");
        assert!(!groq.has_value);
        assert!(groq.in_file);

        // Secret absent from .env (only in .env.example): NOT leaked and has_value = false
        for missing_secret in ["FISH_API_KEY", "FISH_MODEL_ID", "DISCORD_BOT_TOKEN"] {
            let entry = by_key[missing_secret];
            assert!(entry.secret);
            assert_eq!(entry.value, "");
            assert!(!entry.has_value);
            assert!(!entry.in_file);
        }

        // Non-secret overridden by .env
        let vm = by_key["VOICE_MODE"];
        assert!(!vm.secret);
        assert_eq!(vm.value, "duplex");
        assert!(vm.has_value);
        assert!(vm.in_file);

        // Non-secret absent from .env uses .env.example default
        let base_url = by_key["NINEROUTER_BASE_URL"];
        assert!(!base_url.secret);
        assert_eq!(base_url.value, "http://localhost:20128/v1");
        assert!(base_url.has_value);
        assert!(!base_url.in_file);

        // Extra key only in .env is included
        let extra = by_key["EXTRA_LOCAL_KEY"];
        assert!(!extra.secret);
        assert_eq!(extra.value, "hello");
        assert!(extra.in_file);
    }

    #[test]
    fn reveal_secret_only_returns_secret_keys_from_real_env() {
        let dir = TempDirGuard::new("reveal");
        fs::write(
            dir.path.join(".env.example"),
            "DISCORD_BOT_TOKEN=placeholder_only\nVOICE_MODE=turn_based\n",
        )
        .unwrap();
        fs::write(
            dir.path.join(".env"),
            "NINEROUTER_API_KEY=dummy_secret_beta\nVOICE_MODE=duplex\n",
        )
        .unwrap();

        assert_eq!(
            reveal_secret_from_dir(&dir.path, "NINEROUTER_API_KEY").unwrap(),
            "dummy_secret_beta"
        );
        // Absent from .env -> empty string (never returns .env.example placeholder)
        assert_eq!(
            reveal_secret_from_dir(&dir.path, "DISCORD_BOT_TOKEN").unwrap(),
            ""
        );
        // Non-secret key rejected
        assert!(reveal_secret_from_dir(&dir.path, "VOICE_MODE").is_err());
    }

    #[test]
    fn rejects_invalid_key_and_strips_newline_injection() {
        let dir = TempDirGuard::new("sanitize");
        let mut bad = HashMap::new();
        bad.insert("BAD KEY!".to_string(), "123".to_string());
        assert!(save_env_updates(&dir.path, &bad).is_err());

        let mut updates = HashMap::new();
        updates.insert("USER_NAME".to_string(), "Safe\nINJECTED=1".to_string());
        save_env_updates(&dir.path, &updates).unwrap();

        let cfg = load_config_from_dir(&dir.path).unwrap();
        assert_eq!(cfg.entries.len(), 1);
        assert_eq!(cfg.entries[0].key, "USER_NAME");
        assert_eq!(cfg.entries[0].value, "SafeINJECTED=1");
    }

    #[test]
    fn restart_required_mapping_matches_boot_only_keys() {
        assert!(compute_restart_required(&["USER_NAME".to_string(), "VOICE_MODE".to_string()]).is_empty());
        assert_eq!(
            compute_restart_required(&["PORT".to_string()]),
            vec!["server"]
        );
        assert_eq!(
            compute_restart_required(&["WS_PORT".to_string()]),
            vec!["server", "desktop_pet"]
        );
        assert_eq!(
            compute_restart_required(&["GAMEWATCHER_PORT".to_string()]),
            vec!["game_watcher"]
        );
        assert_eq!(
            compute_restart_required(&["DISCORD_BOT_TOKEN".to_string()]),
            vec!["discord_bot"]
        );
        assert_eq!(
            compute_restart_required(&["NINEROUTER_API_KEY".to_string(), "GROQ_API_KEY".to_string()]),
            vec!["server", "game_watcher", "discord_bot"]
        );
    }

    #[test]
    fn rejects_non_allowlisted_injection_keys() {
        let dir = TempDirGuard::new("allowlist");
        for dangerous in ["PYTHONPATH", "PYTHONSTARTUP", "LD_PRELOAD", "NODE_OPTIONS"] {
            let mut updates = HashMap::new();
            updates.insert(dangerous.to_string(), "/tmp/evil".to_string());
            assert!(
                save_env_updates(&dir.path, &updates).is_err(),
                "expected '{}' to be rejected by allowlist",
                dangerous
            );
        }

        let mut valid = HashMap::new();
        valid.insert("PORT".to_string(), "8000".to_string());
        valid.insert("VLM_MODEL".to_string(), "vision-model".to_string());
        valid.insert("DISCORD_OWNER_IDS".to_string(), "123456".to_string());
        assert!(save_env_updates(&dir.path, &valid).is_ok());
    }

    #[test]
    fn strips_nul_bytes_and_escapes_trailing_backslash() {
        let dir = TempDirGuard::new("nul_bs");
        fs::write(dir.path.join(".env"), "STT_PROMPT=\"old\"\n").unwrap();

        let mut updates = HashMap::new();
        updates.insert("USER_NAME".to_string(), "Ari\0Hidden".to_string());
        updates.insert("STT_PROMPT".to_string(), r#"path\with "quote"\"#.to_string());
        save_env_updates(&dir.path, &updates).unwrap();

        let raw = fs::read_to_string(dir.path.join(".env")).unwrap();
        assert!(!raw.contains('\0'), "NUL bytes must never be written to .env");
        assert!(
            raw.contains("USER_NAME=AriHidden"),
            "NUL byte should be stripped from USER_NAME: {}",
            raw
        );
        assert!(
            raw.contains(r#"STT_PROMPT="path\\with \"quote\"\\""#),
            "Backslashes must be escaped before quotes so trailing backslash does not break quoting: {}",
            raw
        );
        assert_eq!(
            format_env_value(r"trailing\", QuoteStyle::Double),
            r#""trailing\\""#
        );
    }
}
