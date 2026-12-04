"""Windows DPAPI (Data Protection API) wrapper menggunakan ctypes murni.
Memungkinkan enkripsi kredensial (.env) yang terikat langsung pada akun Windows pengguna saat ini.
"""
import ctypes
from ctypes import wintypes
from typing import Optional


class DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


_LP_DATA_BLOB = ctypes.POINTER(DATA_BLOB)


def _configure_win32_apis():
    """Mendeklarasikan argtypes dan restype eksplisit untuk keamanan pointer 64-bit."""
    if not hasattr(ctypes, "windll"):
        return None, None

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    crypt32.CryptProtectData.argtypes = [
        _LP_DATA_BLOB,
        wintypes.LPCWSTR,
        _LP_DATA_BLOB,
        wintypes.LPVOID,
        wintypes.LPVOID,
        wintypes.DWORD,
        _LP_DATA_BLOB,
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL

    crypt32.CryptUnprotectData.argtypes = [
        _LP_DATA_BLOB,
        ctypes.POINTER(wintypes.LPWSTR),
        _LP_DATA_BLOB,
        wintypes.LPVOID,
        wintypes.LPVOID,
        wintypes.DWORD,
        _LP_DATA_BLOB,
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL

    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL

    kernel32.GetLastError.argtypes = []
    kernel32.GetLastError.restype = wintypes.DWORD

    return crypt32, kernel32


_CRYPT32, _KERNEL32 = _configure_win32_apis()


def protect_data(plaintext_bytes: bytes, description: str = "Mooie Backup DPAPI") -> bytes:
    """Mengenkripsi data menggunakan Windows DPAPI (CryptProtectData)."""
    if not plaintext_bytes:
        return b""

    crypt32, kernel32 = _configure_win32_apis()
    if crypt32 is None or kernel32 is None:
        raise RuntimeError("Windows DPAPI hanya tersedia pada sistem operasi Windows.")

    in_buf = ctypes.create_string_buffer(plaintext_bytes, len(plaintext_bytes))
    in_blob = DATA_BLOB()
    in_blob.cbData = len(plaintext_bytes)
    in_blob.pbData = ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_byte))

    out_blob = DATA_BLOB()

    # CRYPTPROTECT_UI_FORBIDDEN = 0x01
    flags = 0x01
    success = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        description,
        None,
        None,
        None,
        flags,
        ctypes.byref(out_blob),
    )

    if not success:
        err = kernel32.GetLastError()
        raise RuntimeError(f"CryptProtectData gagal dengan kode error Windows: {err}")

    try:
        encrypted_bytes = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return encrypted_bytes
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(ctypes.cast(out_blob.pbData, wintypes.HLOCAL))


def unprotect_data(encrypted_bytes: bytes) -> bytes:
    """Mendekripsi data menggunakan Windows DPAPI (CryptUnprotectData)."""
    if not encrypted_bytes:
        return b""

    crypt32, kernel32 = _configure_win32_apis()
    if crypt32 is None or kernel32 is None:
        raise RuntimeError("Windows DPAPI hanya tersedia pada sistem operasi Windows.")

    in_buf = ctypes.create_string_buffer(encrypted_bytes, len(encrypted_bytes))
    in_blob = DATA_BLOB()
    in_blob.cbData = len(encrypted_bytes)
    in_blob.pbData = ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_byte))

    out_blob = DATA_BLOB()
    flags = 0x01
    success = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        flags,
        ctypes.byref(out_blob),
    )

    if not success:
        err = kernel32.GetLastError()
        raise RuntimeError(f"CryptUnprotectData gagal dengan kode error Windows: {err}")

    try:
        decrypted_bytes = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return decrypted_bytes
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(ctypes.cast(out_blob.pbData, wintypes.HLOCAL))
