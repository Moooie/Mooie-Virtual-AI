//! Local HTTP bridge client restricted to `127.0.0.1` (ports 8000 & 8001)
//! plus 9router connectivity test helper.

use std::path::Path;
use std::time::Duration;

use serde::Serialize;

use crate::env_store;

const LOCAL_PROXY_TIMEOUT: Duration = Duration::from_secs(3);
const HEALTH_CHECK_TIMEOUT: Duration = Duration::from_millis(1000);
const NINEROUTER_TIMEOUT: Duration = Duration::from_secs(5);

#[derive(Debug, Clone, Serialize)]
pub struct ProxyResponse {
    pub status: u16,
    pub body: serde_json::Value,
}

#[derive(Debug, Clone, Serialize)]
pub struct TestConnectionResult {
    pub ok: bool,
    pub status: u16,
    pub message: String,
}

pub fn resolve_proxy_port(target: &str) -> Result<u16, String> {
    match target {
        "server" => Ok(8000),
        "game_watcher" => Ok(8001),
        _ => Err(format!(
            "Target proxy tidak valid '{}': hanya 'server' atau 'game_watcher' yang diizinkan.",
            target
        )),
    }
}

pub fn validate_proxy_path(path: &str) -> Result<(), String> {
    if !path.starts_with("/api/") {
        return Err("Path proxy harus dimulai dengan '/api/'.".to_string());
    }
    let lower = path.to_ascii_lowercase();
    if path.contains("..")
        || path.contains('\\')
        || path.contains("//")
        || path.contains('@')
        || path.contains('#')
        || lower.contains("%00")
        || lower.contains("%2e")
        || lower.contains("%2f")
        || lower.contains("%5c")
        || path.chars().any(|c| c.is_whitespace() || c.is_control())
    {
        return Err("Path proxy mengandung karakter atau pola yang tidak diizinkan.".to_string());
    }
    Ok(())
}

/// Validates `NINEROUTER_BASE_URL` strictly against SSRF, credential injection, and plaintext non-loopback leaks.
/// Returns `(normalized_base_url, safe_origin)` without userinfo/query/fragment.
pub fn validate_ninerouter_base_url(raw: &str) -> Result<(String, String), String> {
    let trimmed = raw.trim().trim_end_matches('/');
    if trimmed.is_empty() {
        return Err("NINEROUTER_BASE_URL tidak boleh kosong.".to_string());
    }
    if trimmed
        .chars()
        .any(|c| c.is_whitespace() || c.is_control())
    {
        return Err("NINEROUTER_BASE_URL mengandung karakter tidak valid.".to_string());
    }
    if trimmed.contains('?') || trimmed.contains('#') || trimmed.contains('\\') {
        return Err("NINEROUTER_BASE_URL tidak boleh mengandung query, fragment, atau backslash.".to_string());
    }

    let (scheme, after_scheme) = if let Some(rest) = trimmed.strip_prefix("https://") {
        ("https", rest)
    } else if let Some(rest) = trimmed.strip_prefix("http://") {
        ("http", rest)
    } else {
        return Err("NINEROUTER_BASE_URL harus diawali http:// atau https://.".to_string());
    };

    let authority = after_scheme.split('/').next().unwrap_or("");
    if authority.is_empty() {
        return Err("NINEROUTER_BASE_URL harus memiliki host yang valid.".to_string());
    }
    if authority.contains('@') {
        return Err("NINEROUTER_BASE_URL tidak boleh mengandung userinfo (@).".to_string());
    }

    let host = if let Some(rest) = authority.strip_prefix('[') {
        let Some(end_bracket) = rest.find(']') else {
            return Err("Format host IPv6 pada NINEROUTER_BASE_URL tidak valid.".to_string());
        };
        let ipv6_host = &rest[..end_bracket];
        let after_bracket = &rest[end_bracket + 1..];
        if !after_bracket.is_empty() {
            let Some(port_str) = after_bracket.strip_prefix(':') else {
                return Err("Format port pada NINEROUTER_BASE_URL tidak valid.".to_string());
            };
            let port: u16 = port_str
                .parse()
                .map_err(|_| "Nomor port NINEROUTER_BASE_URL tidak valid.".to_string())?;
            if port == 0 {
                return Err("Nomor port NINEROUTER_BASE_URL tidak valid.".to_string());
            }
        }
        ipv6_host
    } else {
        let mut parts = authority.split(':');
        let host_part = parts.next().unwrap_or("");
        if let Some(port_str) = parts.next() {
            if parts.next().is_some() {
                return Err("Format host:port pada NINEROUTER_BASE_URL tidak valid.".to_string());
            }
            let port: u16 = port_str
                .parse()
                .map_err(|_| "Nomor port NINEROUTER_BASE_URL tidak valid.".to_string())?;
            if port == 0 {
                return Err("Nomor port NINEROUTER_BASE_URL tidak valid.".to_string());
            }
        }
        host_part
    };

    if host.is_empty() {
        return Err("Host pada NINEROUTER_BASE_URL tidak boleh kosong.".to_string());
    }

    let is_loopback = host.eq_ignore_ascii_case("localhost")
        || host
            .parse::<std::net::Ipv4Addr>()
            .map(|ip| ip.is_loopback())
            .unwrap_or(false)
        || host
            .parse::<std::net::Ipv6Addr>()
            .map(|ip| ip.is_loopback())
            .unwrap_or(false);

    if scheme == "http" && !is_loopback {
        return Err(
            "NINEROUTER_BASE_URL untuk host non-lokal wajib menggunakan https://.".to_string(),
        );
    }

    let safe_origin = format!("{}://{}", scheme, authority);
    Ok((trimmed.to_string(), safe_origin))
}

fn parse_response_body(status: u16, raw: String) -> serde_json::Value {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return serde_json::Value::Null;
    }
    match serde_json::from_str::<serde_json::Value>(trimmed) {
        Ok(json) => json,
        Err(_) => serde_json::json!({
            "ok": (200..300).contains(&status),
            "text": trimmed,
        }),
    }
}

/// Forwards a validated GET or POST request strictly to `127.0.0.1:8000` (`server`)
/// or `127.0.0.1:8001` (`game_watcher`).
pub fn proxy_mooie_request(
    target: &str,
    method: &str,
    path: &str,
    body: Option<serde_json::Value>,
) -> Result<ProxyResponse, String> {
    let port = resolve_proxy_port(target)?;
    validate_proxy_path(path)?;

    let upper_method = method.trim().to_ascii_uppercase();
    if upper_method != "GET" && upper_method != "POST" {
        return Err(format!(
            "Metode HTTP tidak didukung '{}': hanya GET atau POST.",
            method
        ));
    }

    let url = format!("http://127.0.0.1:{}{}", port, path);
    let agent = ureq::AgentBuilder::new()
        .timeout(LOCAL_PROXY_TIMEOUT)
        .redirects(0)
        .build();

    let result = if upper_method == "GET" {
        agent.get(&url).call()
    } else {
        let payload = body.unwrap_or_else(|| serde_json::json!({}));
        agent.post(&url).send_json(payload)
    };

    match result {
        Ok(resp) => {
            let status = resp.status();
            let raw = resp.into_string().unwrap_or_default();
            Ok(ProxyResponse {
                status,
                body: parse_response_body(status, raw),
            })
        }
        Err(ureq::Error::Status(status, resp)) => {
            let raw = resp.into_string().unwrap_or_default();
            Ok(ProxyResponse {
                status,
                body: parse_response_body(status, raw),
            })
        }
        Err(ureq::Error::Transport(err)) => Err(format!(
            "Layanan '{}' (127.0.0.1:{}) tidak merespons: {}",
            target, port, err
        )),
    }
}

/// Performs a single fast health probe to `http://127.0.0.1:8000/api/health`.
pub fn check_server_health_once() -> bool {
    let agent = ureq::AgentBuilder::new()
        .timeout(HEALTH_CHECK_TIMEOUT)
        .redirects(0)
        .build();
    match agent.get("http://127.0.0.1:8000/api/health").call() {
        Ok(resp) => (200..300).contains(&resp.status()),
        Err(_) => false,
    }
}

/// Calls `POST /api/config/reload` on a running local Mooie service (`server` or `game_watcher`).
pub fn trigger_config_reload(target: &str) -> bool {
    match proxy_mooie_request(target, "POST", "/api/config/reload", Some(serde_json::json!({}))) {
        Ok(resp) => (200..300).contains(&resp.status),
        Err(_) => false,
    }
}

/// Tests connectivity to the configured 9router endpoint (`GET {NINEROUTER_BASE_URL}/models`).
/// Never includes the API key in returned error/status messages.
pub fn test_ninerouter_connection(workspace_root: &Path) -> TestConnectionResult {
    let base_url = env_store::read_effective_value(workspace_root, "NINEROUTER_BASE_URL")
        .filter(|s| !s.trim().is_empty())
        .unwrap_or_else(|| "http://localhost:20128/v1".to_string());

    let (trimmed_base, safe_origin) = match validate_ninerouter_base_url(&base_url) {
        Ok(valid) => valid,
        Err(msg) => {
            return TestConnectionResult {
                ok: false,
                status: 0,
                message: msg,
            };
        }
    };

    let api_key = env_store::reveal_secret_from_dir(workspace_root, "NINEROUTER_API_KEY")
        .unwrap_or_default();

    let url = format!("{}/models", trimmed_base);
    let agent = ureq::AgentBuilder::new()
        .timeout(NINEROUTER_TIMEOUT)
        .redirects(0)
        .build();

    let mut req = agent.get(&url);
    if !api_key.trim().is_empty() {
        req = req.set("Authorization", &format!("Bearer {}", api_key.trim()));
    }

    match req.call() {
        Ok(resp) => {
            let status = resp.status();
            let raw = resp.into_string().unwrap_or_default();
            let model_count = serde_json::from_str::<serde_json::Value>(&raw)
                .ok()
                .and_then(|v| v.get("data").and_then(|d| d.as_array()).map(|a| a.len()));

            let message = match model_count {
                Some(n) => format!("Terhubung ke 9router ({} model tersedia).", n),
                None => format!("Terhubung ke 9router (HTTP {}).", status),
            };
            TestConnectionResult {
                ok: true,
                status,
                message,
            }
        }
        Err(ureq::Error::Status(status, _)) => TestConnectionResult {
            ok: false,
            status,
            message: format!("9router merespons HTTP {}. Periksa API key atau URL.", status),
        },
        Err(ureq::Error::Transport(err)) => TestConnectionResult {
            ok: false,
            status: 0,
            message: format!("Gagal terhubung ke {}: {:?}", safe_origin, err.kind()),
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_proxy_target_strictly() {
        assert_eq!(resolve_proxy_port("server").unwrap(), 8000);
        assert_eq!(resolve_proxy_port("game_watcher").unwrap(), 8001);
        assert!(resolve_proxy_port("discord_bot").is_err());
        assert!(resolve_proxy_port("127.0.0.1:8000").is_err());
        assert!(resolve_proxy_port("").is_err());
    }

    #[test]
    fn validates_proxy_path_strictly() {
        assert!(validate_proxy_path("/api/health").is_ok());
        assert!(validate_proxy_path("/api/youtube/status").is_ok());
        assert!(validate_proxy_path("/api/pet/status?v=1").is_ok());

        assert!(validate_proxy_path("/").is_err());
        assert!(validate_proxy_path("/.env").is_err());
        assert!(validate_proxy_path("/api/../.env").is_err());
        assert!(validate_proxy_path("/api/foo bar").is_err());
        assert!(validate_proxy_path("/api/foo\r\nHost: evil").is_err());
        assert!(validate_proxy_path("http://evil.example/api/health").is_err());
        assert!(validate_proxy_path("/api//double").is_err());
        assert!(validate_proxy_path("/api/health#fragment").is_err());
        assert!(validate_proxy_path("/api/%00null").is_err());
        assert!(validate_proxy_path("/api/%2e%2e/.env").is_err());
        assert!(validate_proxy_path("/api/%2E%2E/secret").is_err());
        assert!(validate_proxy_path("/api/foo%2fbar").is_err());
        assert!(validate_proxy_path("/api/foo%2Fbar").is_err());
        assert!(validate_proxy_path("/api/foo%5cbar").is_err());
        assert!(validate_proxy_path("/api/foo%5Cbar").is_err());
        assert!(validate_proxy_path("/api/foo\\bar").is_err());
    }

    #[test]
    fn validates_ninerouter_base_url_strictly() {
        assert!(validate_ninerouter_base_url("http://localhost:20128/v1").is_ok());
        assert!(validate_ninerouter_base_url("http://127.0.0.1:20128/v1/").is_ok());
        assert!(validate_ninerouter_base_url("http://[::1]:20128/v1").is_ok());
        assert!(validate_ninerouter_base_url("https://router.example.com/v1").is_ok());

        // Plaintext HTTP for non-loopback rejected
        assert!(validate_ninerouter_base_url("http://router.example.com/v1").is_err());
        assert!(validate_ninerouter_base_url("http://169.254.169.254/latest").is_err());
        // Userinfo (@), query (?), and fragment (#) rejected
        assert!(validate_ninerouter_base_url("https://user:pass@router.example.com/v1").is_err());
        assert!(validate_ninerouter_base_url("http://user:pass@localhost:20128/v1").is_err());
        assert!(validate_ninerouter_base_url("http://localhost:20128/v1?foo=bar").is_err());
        assert!(validate_ninerouter_base_url("http://localhost:20128/v1#frag").is_err());
        assert!(validate_ninerouter_base_url("ftp://localhost:20128/v1").is_err());
    }
}
