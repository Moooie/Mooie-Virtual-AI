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


def protect_data(plaintext_bytes: bytes, description: str = "Mooie Backup DPAPI") -> bytes:
    """Mengenkripsi data menggunakan Windows DPAPI (CryptProtectData)."""
    if not plaintext_bytes:
        return b""

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    in_blob = DATA_BLOB()
    in_blob.cbData = len(plaintext_bytes)
    in_blob.pbData = ctypes.cast(
        (ctypes.c_byte * len(plaintext_bytes))(*plaintext_bytes),
        ctypes.POINTER(ctypes.c_byte),
    )

    out_blob = DATA_BLOB()

    # CRYPTPROTECT_UI_FORBIDDEN = 0x01
    flags = 0x01
    success = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        ctypes.c_wchar_p(description),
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
        buf = (ctypes.c_byte * out_blob.cbData).from_address(
            ctypes.addressof(out_blob.pbData.contents)
        )
        encrypted_bytes = bytes(buf)
        return encrypted_bytes
    finally:
        kernel32.LocalFree(out_blob.pbData)


def unprotect_data(encrypted_bytes: bytes) -> bytes:
    """Mendekripsi data menggunakan Windows DPAPI (CryptUnprotectData)."""
    if not encrypted_bytes:
        return b""

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    in_blob = DATA_BLOB()
    in_blob.cbData = len(encrypted_bytes)
    in_blob.pbData = ctypes.cast(
        (ctypes.c_byte * len(encrypted_bytes))(*encrypted_bytes),
        ctypes.POINTER(ctypes.c_byte),
    )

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
        buf = (ctypes.c_byte * out_blob.cbData).from_address(
            ctypes.addressof(out_blob.pbData.contents)
        )
        decrypted_bytes = bytes(buf)
        return decrypted_bytes
    finally:
        kernel32.LocalFree(out_blob.pbData)
