"""Lapisan Keamanan & Privasi Otomasi Browser (Fitur No. 5).
Mencegah akses ke situs sensitif, menolak form password, dan menyensor PII (Personally Identifiable Information).
"""
import ipaddress
import re
import socket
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
    r"(?:^|\.)(?:facebook\.com/login(?:$|[/?\.])|instagram\.com/accounts/login(?:$|[/\?]))",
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


def _normalize_target_full(url: str) -> Tuple[str, str, str, str, Optional[int]]:
    """Mengembalikan (scheme, host, path, path_and_query, port) dari URL atau domain polos.

    Domain tanpa skema dianggap http. Skema eksplisit non-http/https tetap
    dipertahankan agar bisa ditolak oleh pemanggil.
    """
    raw = (url or "").strip()
    if not raw:
        return "", "", "", "", None

    # Deteksi skema eksplisit (mis. javascript:, file:, data:, ftp:)
    scheme_match = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*):", raw)
    if scheme_match and "://" not in raw:
        scheme = scheme_match.group(1).lower()
        return scheme, "", "", "", None

    candidate = raw if "://" in raw else f"http://{raw}"
    parsed = urlparse(candidate)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower().rstrip(".")
    try:
        port = parsed.port
    except ValueError:
        port = None
    path = (parsed.path or "").lower()
    # Hanya path dan nama parameter query yang diperiksa. Nilai query acak
    # (mis. token internal Google) tidak boleh memicu false positive '2fa'.
    query_keys = " ".join(key for key, _ in parse_qsl(parsed.query, keep_blank_values=True))
    return scheme, host, path, f"{path} {query_keys}".lower(), port


def _normalize_target(url: str) -> Tuple[str, str, str, Optional[int]]:
    """Kompatibilitas 4-tuple: mengembalikan (scheme, host, path_and_query, port)."""
    scheme, host, _path, path_and_query, port = _normalize_target_full(url)
    return scheme, host, path_and_query, port


def _is_disallowed_ip(ip) -> bool:
    """Mengembalikan True jika alamat IP termasuk privat, loopback, link-local, reserved, atau non-global."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        if _is_disallowed_ip(ip.ipv4_mapped):
            return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
        or not ip.is_global
    )


def _parse_nonstandard_ipv4(host: str) -> Optional[ipaddress.IPv4Address]:
    """Mem-parsing literal IPv4 non-standar (shortened, oktal, heksadesimal, campuran)."""
    if not host or any(ch.isspace() for ch in host):
        return None

    # 1. Parsing eksplisit per segmen gaya WHATWG/BSD (mendukung 0177.0.0.1, 127.0x0.0.1, 127.1, 0.0)
    parts = host.split(".")
    if 1 <= len(parts) <= 4 and all(parts):
        parsed_nums = []
        valid_numeric = True
        for part in parts:
            try:
                if part.startswith(("0x", "0X")):
                    if len(part) <= 2:
                        valid_numeric = False
                        break
                    num = int(part, 16)
                elif len(part) > 1 and part.startswith("0"):
                    if not all(c in "01234567" for c in part):
                        valid_numeric = False
                        break
                    num = int(part, 8)
                elif part.isdigit():
                    num = int(part, 10)
                else:
                    valid_numeric = False
                    break
            except ValueError:
                valid_numeric = False
                break
            parsed_nums.append(num)

        if valid_numeric:
            try:
                if len(parsed_nums) == 1:
                    val = parsed_nums[0]
                    if 0 <= val <= 0xFFFFFFFF:
                        return ipaddress.IPv4Address(val)
                elif len(parsed_nums) == 2:
                    a, b = parsed_nums
                    if 0 <= a <= 0xFF and 0 <= b <= 0xFFFFFF:
                        return ipaddress.IPv4Address((a << 24) | b)
                elif len(parsed_nums) == 3:
                    a, b, c = parsed_nums
                    if 0 <= a <= 0xFF and 0 <= b <= 0xFF and 0 <= c <= 0xFFFF:
                        return ipaddress.IPv4Address((a << 24) | (b << 16) | c)
                elif len(parsed_nums) == 4:
                    a, b, c, d = parsed_nums
                    if all(0 <= x <= 0xFF for x in (a, b, c, d)):
                        return ipaddress.IPv4Address((a << 24) | (b << 16) | (c << 8) | d)
            except ValueError:
                pass

    # 2. Fallback melalui socket.inet_aton
    try:
        packed = socket.inet_aton(host)
        return ipaddress.IPv4Address(packed)
    except OSError:
        return None


def _is_private_or_local_host(host: str) -> bool:
    """Mendeteksi localhost, IP privat/link-local, literal IPv4 non-standar, DNS privat, dan domain internal."""
    if not host:
        return True

    h = host.strip("[]").lower().rstrip(".")
    if not h:
        return True
    if h in {"localhost", "localhost.localdomain", "0.0.0.0", "::", "::1"}:
        return True
    if h.endswith((".local", ".internal", ".localhost", ".home.arpa")):
        return True
    # Bentuk IP numerik/hex tunggal (mis. 2130706433 atau 0x7f000001) juga diblokir.
    if h.isdigit() or h.startswith("0x"):
        return True

    # 1. Cek IP standar (IPv4, IPv6, IPv4-mapped IPv6)
    try:
        ip = ipaddress.ip_address(h)
        return _is_disallowed_ip(ip)
    except ValueError:
        pass

    # 2. Cek IPv4 non-standar (127.1, 0177.0.0.1, 127.0x0.0.1, 0.0, dsb.)
    nonstd_ip = _parse_nonstandard_ipv4(h)
    if nonstd_ip is not None:
        return _is_disallowed_ip(nonstd_ip)

    # 3. Resolusi DNS untuk mendeteksi rebinding/domain yang mengarah ke IP lokal/privat
    try:
        addr_infos = socket.getaddrinfo(h, None)
    except (socket.gaierror, OSError):
        # Saat offline atau DNS tidak tersedia, jangan memblokir domain publik secara keliru
        return False

    for info in addr_infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        addr_str = sockaddr[0]
        try:
            resolved_ip = ipaddress.ip_address(addr_str)
        except ValueError:
            continue
        if _is_disallowed_ip(resolved_ip):
            return True

    return False


def _check_forbidden_domain(host: str, path_and_query: str, path: Optional[str] = None) -> Tuple[bool, str]:
    """Memeriksa daftar domain (termasuk pola ber-path) dan kata kunci sensitif."""
    raw_path = path if path is not None else (path_and_query.split(" ", 1)[0] if path_and_query else "")
    norm_path = re.sub(r"/+", "/", raw_path.lower())
    host_and_path = f"{host}{norm_path}"
    host_and_path_trimmed = f"{host}{norm_path.rstrip('/')}"

    for pattern in FORBIDDEN_DOMAINS:
        if "/" in pattern:
            if re.search(pattern, host_and_path) or re.search(pattern, host_and_path_trimmed):
                return True, f"Domain '{host}' masuk dalam daftar terlarang (Perbankan/Finansial/Otentikasi Utama)."
        else:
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

    scheme, host, path, path_and_query, port = _normalize_target_full(url)

    if scheme not in ALLOWED_NAVIGATION_SCHEMES:
        return True, f"Skema URL '{scheme or 'tidak dikenal'}' tidak diizinkan. Hanya http/https."

    if not host:
        return True, "URL tidak memiliki host yang valid."

    # Periksa apakah origin cocok dengan preview proyek lokal yang terdaftar
    if allow_preview_origin and is_preview_origin_allowed(scheme, host, port):
        return False, ""

    if _is_private_or_local_host(host):
        return True, f"Host '{host}' adalah alamat lokal/privat yang diblokir demi keamanan."

    return _check_forbidden_domain(host, path_and_query, path=path)


def is_subresource_forbidden(url: str, allow_preview_origin: bool = True) -> Tuple[bool, str]:
    """Memeriksa subresource/redirect halaman.

    Data/blob/about diizinkan karena tidak membuka jaringan atau berkas lokal.
    Skema file/ftp/javascript dan host privat tetap diblokir.
    """
    if not url or not url.strip():
        return False, ""

    scheme, host, path, path_and_query, port = _normalize_target_full(url)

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

    return _check_forbidden_domain(host, path_and_query, path=path)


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
