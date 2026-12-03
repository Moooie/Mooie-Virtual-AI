"""Lapisan Keamanan & Privasi Otomasi Browser (Fitur No. 5).
Mencegah akses ke situs sensitif, menolak form password, dan menyensor PII (Personally Identifiable Information).
"""
import ipaddress
import re
from urllib.parse import urlparse, parse_qsl
from typing import Tuple, Optional, Set

# Pola domain yang DILARANG keras diakses oleh automasi browser Mooie demi privasi mutlak
FORBIDDEN_DOMAINS = [
    r"(?:^|\.)(?:bank)?(?:bca|mandiri|bni|bri|cimbniaga|danamon|permata|btn|bsi|jago|jenius|seabank)\.co\.id$",
    r"(?:^|\.)(?:klikbca|bankmandiri|bankbni|bankbri)\.com$",
    r"(?:^|\.)(?:paypal|stripe|wise|midtrans|xendit)\.com$",
    r"(?:^|\.)(?:binance|indodax|tokocrypto|coinbase|bybit|kraken)\.com$",
    r"(?:^|\.)(?:accounts\.google\.com|mail\.google\.com|myaccount\.google\.com)$",
    r"(?:^|\.)(?:login\.live\.com|outlook\.live\.com|outlook\.office\.com)$",
    r"(?:^|\.)(?:facebook\.com/login|instagram\.com/accounts/login)$",
    r"(?:^|\.)(?:pajak\.go\.id|dukcapil\.kemendagri\.go\.id|bpjs-kesehatan\.go\.id)$",
]

# Kata kunci terlarang pada URL (login perbankan / otentikasi kritis)
SENSITIVE_URL_KEYWORDS = [
    "banking", "ibanking", "m-banking", "netbanking", "two-factor", "2fa", "webmail", "recovery"
]

# Skema yang boleh dipakai untuk navigasi halaman utama
ALLOWED_NAVIGATION_SCHEMES = {"http", "https"}

# Skema aman untuk subresource halaman (gambar/font/script internal)
ALLOWED_SUBRESOURCE_SCHEMES = {"http", "https", "data", "blob", "about"}

# Allowlist dinamis untuk origin preview proyek lokal (http://127.0.0.1:<port>)
_ALLOWLISTED_PREVIEW_ORIGINS = set()


def register_preview_origin(origin: str):
    """Mendaftarkan origin web preview lokal (contoh: 'http://127.0.0.1:52134')."""
    raw = (origin or "").strip().lower().rstrip("/")
    if raw:
        _ALLOWLISTED_PREVIEW_ORIGINS.add(raw)


def unregister_preview_origin(origin: str):
    """Menghapus origin preview lokal dari allowlist saat server preview ditutup."""
    raw = (origin or "").strip().lower().rstrip("/")
    _ALLOWLISTED_PREVIEW_ORIGINS.discard(raw)


def is_preview_origin_allowed(scheme: str, host: str, port: Optional[int]) -> bool:
    """Memeriksa apakah target cocok dengan salah satu origin preview lokal yang aktif."""
    if not port:
        return False
    c1 = f"{scheme}://{host}:{port}".lower()
    c2 = f"{scheme}://127.0.0.1:{port}".lower() if host in ("localhost", "127.0.0.1") else c1
    return (c1 in _ALLOWLISTED_PREVIEW_ORIGINS) or (c2 in _ALLOWLISTED_PREVIEW_ORIGINS)

# Pola Regex untuk Redaksi PII (Data Pribadi)
RE_EMAIL = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
RE_PHONE_ID = re.compile(r"(\+62|62|08)[0-9]{8,12}")
RE_CREDIT_CARD = re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b")
RE_NIK = re.compile(r"\b\d{16}\b")
RE_NIK_LABELED = re.compile(
    r"(?i)(\bnik\b|\bktp\b|nomor induk kependudukan|nomer induk kependudukan|nomor ktp)(\s*[:=]?\s*)(\d{16})"
)
RE_API_KEY = re.compile(
    r"(?i)\b(api_key|token|secret|password|bearer)([\s:=]+)['\"]?([a-zA-Z0-9_-]{16,})['\"]?"
)


def _normalize_target(url: str) -> Tuple[str, str, str, Optional[int]]:
    """Mengembalikan (scheme, host, path_and_query, port) dari URL atau domain polos.

    Domain tanpa skema dianggap http. Skema eksplisit non-http/https tetap
    dipertahankan agar bisa ditolak oleh pemanggil.
    """
    raw = (url or "").strip()
    if not raw:
        return "", "", "", None

    # Deteksi skema eksplisit (mis. javascript:, file:, data:, ftp:)
    scheme_match = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*):", raw)
    if scheme_match and "://" not in raw:
        scheme = scheme_match.group(1).lower()
        return scheme, "", "", None

    candidate = raw if "://" in raw else f"http://{raw}"
    parsed = urlparse(candidate)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    port = parsed.port
    # Hanya path dan nama parameter query yang diperiksa. Nilai query acak
    # (mis. token internal Google) tidak boleh memicu false positive '2fa'.
    query_keys = " ".join(key for key, _ in parse_qsl(parsed.query, keep_blank_values=True))
    return scheme, host, f"{parsed.path} {query_keys}".lower(), port


def _is_private_or_local_host(host: str) -> bool:
    """Mendeteksi localhost, IP privat/link-local, dan domain internal."""
    if not host:
        return True

    h = host.strip("[]").lower().rstrip(".")
    if h in {"localhost", "localhost.localdomain", "0.0.0.0", "::", "::1"}:
        return True
    if h.endswith((".local", ".internal", ".localhost", ".home.arpa")):
        return True
    # Bentuk IP numerik/hex (mis. 2130706433 atau 0x7f000001) juga diblokir.
    if h.isdigit() or h.startswith("0x"):
        return True

    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False

    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def _check_forbidden_domain(host: str, path_and_query: str) -> Tuple[bool, str]:
    """Memeriksa daftar domain dan kata kunci sensitif untuk host yang valid."""
    for pattern in FORBIDDEN_DOMAINS:
        if re.search(pattern, host):
            return True, f"Domain '{host}' masuk dalam daftar terlarang (Perbankan/Finansial/Otentikasi Utama)."

    for kw in SENSITIVE_URL_KEYWORDS:
        if kw in host or kw in path_and_query:
            return True, f"URL mengandung kata kunci sensitif '{kw}'."

    return False, ""


def is_domain_forbidden(url: str, allow_preview_origin: bool = True) -> Tuple[bool, str]:
    """Memeriksa apakah URL aman untuk navigasi halaman utama.

    Aturan ketat:
    - Hanya skema http/https.
    - Menolak localhost, IP privat/link-local, dan domain internal (KECUALI origin preview terdaftar).
    - Menolak domain perbankan/finansial/otentikasi serta kata kunci sensitif.
    """
    if not url or not url.strip():
        return True, "URL kosong"

    scheme, host, path_and_query, port = _normalize_target(url)

    if scheme not in ALLOWED_NAVIGATION_SCHEMES:
        return True, f"Skema URL '{scheme or 'tidak dikenal'}' tidak diizinkan. Hanya http/https."

    if not host:
        return True, "URL tidak memiliki host yang valid."

    # Periksa apakah origin cocok dengan preview proyek lokal yang terdaftar
    if allow_preview_origin and is_preview_origin_allowed(scheme, host, port):
        return False, ""

    if _is_private_or_local_host(host):
        return True, f"Host '{host}' adalah alamat lokal/privat yang diblokir demi keamanan."

    return _check_forbidden_domain(host, path_and_query)


def is_subresource_forbidden(url: str, allow_preview_origin: bool = True) -> Tuple[bool, str]:
    """Memeriksa subresource/redirect halaman.

    Data/blob/about diizinkan karena tidak membuka jaringan atau berkas lokal.
    Skema file/ftp/javascript dan host privat tetap diblokir.
    """
    if not url or not url.strip():
        return False, ""

    scheme, host, path_and_query, port = _normalize_target(url)

    if scheme in ALLOWED_SUBRESOURCE_SCHEMES and scheme != "http" and scheme != "https":
        return False, ""

    if scheme not in ALLOWED_SUBRESOURCE_SCHEMES:
        return True, f"Subresource dengan skema '{scheme}' diblokir."

    if not host:
        return True, "Subresource tidak memiliki host valid."

    if allow_preview_origin and is_preview_origin_allowed(scheme, host, port):
        return False, ""

    if _is_private_or_local_host(host):
        return True, f"Subresource mengarah ke host lokal/privat '{host}'."

    return _check_forbidden_domain(host, path_and_query)


def is_safe_input_selector(selector: str, element_type: str = "") -> Tuple[bool, str]:
    """Menolak selektor atau tipe input yang berkaitan dengan password, pin, atau kartu kredit."""
    combined = f"{selector} {element_type}".lower()
    forbidden_terms = [
        "password", "passwd", "pin", "cvv", "cvc", "creditcard", "cardnumber",
        "token", "otp", "login", "auth", "secret", "credential"
    ]

    for term in forbidden_terms:
        if term in combined:
            return False, f"Input terdeteksi sebagai bidang rahasia/sensitif ('{term}'). Ditolak demi privasi."

    return True, ""


def redact_pii(text: str) -> str:
    """Menyensor informasi pribadi yang berpotensi sensitif sebelum dikonsumsi atau disimpan."""
    if not text:
        return ""

    # NIK berlabel diproses lebih dulu agar tidak salah diklasifikasikan sebagai kartu kredit.
    t = RE_NIK_LABELED.sub(r"\1\2[REDACTED_NIK]", text)
    t = RE_CREDIT_CARD.sub("[REDACTED_CREDIT_CARD]", t)
    t = RE_NIK.sub("[REDACTED_NIK]", t)
    t = RE_EMAIL.sub("[REDACTED_EMAIL]", t)
    t = RE_PHONE_ID.sub("[REDACTED_PHONE]", t)
    t = RE_API_KEY.sub(r"\1\2[REDACTED_SECRET]", t)
    return t
