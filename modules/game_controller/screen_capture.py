"""Screen Capture Layer dengan Latensi Sangat Rendah (< 3 ms).
Menggunakan DXGI Desktop Duplication (via bettercam) untuk hardware capture langsung dari VRAM,
dengan auto-recovery saat DXGI_ERROR_ACCESS_LOST dan fallback otomatis ke mss.
Mendukung full-screen frame capture untuk VLM dan zero-copy ROI slicing untuk reflek otonom.
"""

import ctypes
from ctypes import wintypes
import gc
import logging
import re
import threading
import time
from typing import Dict, List, Optional
import numpy as np

logger = logging.getLogger("ScreenCapture")

try:
    import bettercam
except ImportError:
    bettercam = None

try:
    import mss
except ImportError:
    mss = None

# Aktifkan DPI Awareness agar koordinat multi-monitor tidak meleset akibat scaling 125%/150%
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class ScreenCapture:
    """Modul penangkap layar berlatensi milidetik dengan backend DXGI dan mss."""

    # Dipakai bersama semua instance: sekali DXGI gagal di proses ini, jangan
    # buat instance bettercam baru (memicu E_INVALIDARG dan __del__ rusak).
    _dxgi_disabled = False

    GENSHIN_WINDOW_TITLES = [
        "Genshin Impact",
        "原神",
        "YuanShen",
    ]

    def __init__(self, monitor_index: int = 1, prefer_dxgi: bool = True):
        self.monitor_index = monitor_index
        self.prefer_dxgi = prefer_dxgi and (bettercam is not None)
        self._tls = threading.local()
        self._camera: Optional[any] = None
        self._last_frame: Optional[np.ndarray] = None
        self._dxgi_failed: bool = False
        self._dxgi_consecutive_errors: int = 0
        self.capture_lock = threading.Lock()
        self.window_rect: Optional[Dict[str, int]] = None
        self.window_handle: Optional[int] = None
        # Rect layar dan ruang koordinat dari tangkapan terakhir, agar offset klik
        # memakai area yang sama dengan gambar yang dikirim ke VLM.
        self.last_capture_rect: Optional[Dict[str, int]] = None
        self.last_capture_space: str = "belum diketahui"
        self._logged_capture_target: Optional[tuple] = None
        self._logged_game_rect: Optional[tuple] = None

        if self.prefer_dxgi:
            self._init_dxgi()

    def _cleanup_dxgi(self):
        """Membersihkan instance bettercam DXGI secara bersih untuk mencegah kebocoran COM pointer."""
        if self._camera is not None:
            try:
                self._camera.release()
            except Exception:
                pass
            try:
                del self._camera
            except Exception:
                pass
            self._camera = None
            gc.collect()

    def _init_dxgi(self) -> bool:
        """Inisialisasi DXGI hanya untuk output yang sudah dipastikan milik monitor target."""
        if not self.prefer_dxgi or bettercam is None or self._dxgi_failed:
            return False
        if type(self)._dxgi_disabled:
            self._dxgi_failed = True
            return False

        output = self._find_dxgi_output()
        if output is None:
            self._dxgi_failed = True
            logger.info(
                "[ScreenCapture] DXGI dilewati: output untuk monitor %d tidak dapat dipastikan. "
                "Tangkapan memakai mss dengan rect yang sama seperti gambar.",
                self.monitor_index,
            )
            return False

        try:
            self._cleanup_dxgi()
            self._camera = bettercam.create(
                device_idx=output["device"],
                output_idx=output["output"],
                output_color="BGR",
            )
            logger.info(
                "[ScreenCapture] DXGI Desktop Duplication aktif (device %d output %d untuk monitor %d).",
                output["device"],
                output["output"],
                self.monitor_index,
            )
            return True
        except Exception as e:
            logger.warning("[ScreenCapture] Gagal inisialisasi DXGI bettercam (%s). Fallback ke mss.", e)
            type(self)._dxgi_disabled = True
            self._dxgi_failed = True
            self._cleanup_dxgi()
            return False

    def _resolve_monitor_rect(self, sct, log_missing: bool = True) -> Optional[Dict[str, int]]:
        """Rect monitor target berdasarkan indeks tampilan Windows, tanpa mengganti indeks diam-diam."""
        if sct is None:
            return None
        monitors = getattr(sct, "monitors", None) or []
        if 1 <= self.monitor_index < len(monitors):
            return monitors[self.monitor_index]
        if log_missing:
            logger.error(
                "[ScreenCapture] Monitor target %d tidak tersedia; %d monitor terdeteksi. "
                "Tangkapan monitor dibatalkan.",
                self.monitor_index,
                max(0, len(monitors) - 1),
            )
        return None

    def _find_dxgi_output(self) -> Optional[Dict[str, int]]:
        """Mencocokkan monitor target dengan output DXGI lewat metadata primary dan resolusi."""
        monitor = self._resolve_monitor_rect(self._get_mss(), log_missing=False)
        if monitor is None:
            return None
        try:
            info = bettercam.output_info()
        except Exception as e:
            logger.debug("[ScreenCapture] Gagal membaca output DXGI: %s", e)
            return None
        return self._match_dxgi_output(self._parse_dxgi_outputs(info), monitor)

    @staticmethod
    def _parse_dxgi_outputs(info: str) -> List[Dict[str, object]]:
        """Membaca daftar output DXGI dari metadata bettercam."""
        pattern = re.compile(
            r"Device\[(\d+)\]\s+Output\[(\d+)\]:\s+Res:\((\d+),\s*(\d+)\)"
            r"\s+Rot:(\d+)\s+Primary:(\w+)"
        )
        outputs: List[Dict[str, object]] = []
        for match in pattern.finditer(info or ""):
            outputs.append(
                {
                    "device": int(match.group(1)),
                    "output": int(match.group(2)),
                    "width": int(match.group(3)),
                    "height": int(match.group(4)),
                    "primary": match.group(6).strip().lower() == "true",
                }
            )
        return outputs

    @staticmethod
    def _match_dxgi_output(
        outputs: List[Dict[str, object]], monitor: Dict[str, object]
    ) -> Optional[Dict[str, object]]:
        """Memilih satu output DXGI; ambigu berarti DXGI tidak dipakai."""
        if monitor.get("is_primary"):
            primary = [output for output in outputs if output["primary"]]
            return primary[0] if len(primary) == 1 else None
        matches = [
            output
            for output in outputs
            if not output["primary"]
            and output["width"] == monitor["width"]
            and output["height"] == monitor["height"]
        ]
        return matches[0] if len(matches) == 1 else None

    @staticmethod
    def _rect_inside(inner: Dict[str, int], outer: Dict[str, int]) -> bool:
        """Memeriksa apakah rect dalam sepenuhnya berada di dalam rect luar."""
        return (
            inner["left"] >= outer["left"]
            and inner["top"] >= outer["top"]
            and inner["left"] + inner["width"] <= outer["left"] + outer["width"]
            and inner["top"] + inner["height"] <= outer["top"] + outer["height"]
        )

    def _log_capture_target(self, space: str, rect: Dict[str, int]) -> None:
        """Mencatat target tangkapan sekali, lalu hanya saat target berubah."""
        key = (space, rect["left"], rect["top"], rect["width"], rect["height"])
        if key == self._logged_capture_target:
            return
        self._logged_capture_target = key
        logger.info(
            "[ScreenCapture] Target tangkapan: %s | rect=(%d,%d) %dx%d.",
            space,
            rect["left"],
            rect["top"],
            rect["width"],
            rect["height"],
        )

    def _log_foreign_game_window(self, rect: Dict[str, int]) -> None:
        """Mencatat sekali saat jendela game berada di luar monitor target."""
        key = (rect["left"], rect["top"], rect["width"], rect["height"])
        if key == self._logged_game_rect:
            return
        self._logged_game_rect = key
        logger.info(
            "[ScreenCapture] Jendela game (%d,%d) %dx%d berada di luar monitor target %d; "
            "DXGI dilewati dan mss menangkap rect jendela.",
            rect["left"],
            rect["top"],
            rect["width"],
            rect["height"],
            self.monitor_index,
        )

    def _get_mss(self, force_recreate: bool = False):
        """Memastikan instance mss tersedia khusus untuk thread pemanggil saat ini (Thread-Local)."""
        if force_recreate and hasattr(self._tls, "sct") and self._tls.sct is not None:
            try:
                self._tls.sct.close()
            except Exception:
                pass
            self._tls.sct = None

        if not hasattr(self._tls, "sct") or self._tls.sct is None:
            if mss is not None:
                try:
                    self._tls.sct = mss.mss()
                except Exception as e:
                    logger.warning("[ScreenCapture] Gagal inisialisasi mss pada thread %s: %s", threading.get_ident(), e)
                    self._tls.sct = None
            else:
                self._tls.sct = None
        return self._tls.sct

    def _ensure_sct(self):
        """Alias kompatibilitas mundur untuk _get_mss."""
        return self._get_mss()

    @staticmethod
    def _window_text_timeout(user32, hwnd, timeout_ms: int = 50) -> str:
        """Membaca judul jendela dengan batas waktu agar tidak menggantung pada jendela yang tidak merespons."""
        wm_gettextlength = 0x000E
        wm_gettext = 0x000D
        smto_abortifhung = 0x0002
        send_message = user32.SendMessageTimeoutW
        send_message.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_size_t),
        ]
        send_message.restype = ctypes.c_size_t

        result = ctypes.c_size_t(0)
        if not send_message(
            hwnd,
            wm_gettextlength,
            0,
            0,
            smto_abortifhung,
            timeout_ms,
            ctypes.byref(result),
        ):
            return ""
        length = int(result.value)
        if length <= 0 or length > 1024:
            return ""

        buff = ctypes.create_unicode_buffer(length + 1)
        if not send_message(
            hwnd,
            wm_gettext,
            length + 1,
            ctypes.cast(buff, ctypes.c_void_p).value,
            smto_abortifhung,
            timeout_ms,
            ctypes.byref(result),
        ):
            return ""
        return buff.value

    def find_game_window(self) -> Optional[Dict[str, int]]:
        """Mencari jendela Genshin Impact dan mengambil area render client murni (tanpa border bayangan Windows 11)."""
        user32 = ctypes.windll.user32

        found_hwnd = None
        for title in self.GENSHIN_WINDOW_TITLES:
            hwnd = user32.FindWindowW(None, title)
            if hwnd and user32.IsWindowVisible(hwnd):
                found_hwnd = hwnd
                break

        if not found_hwnd:
            def enum_proc(hwnd, lparam):
                nonlocal found_hwnd
                if not user32.IsWindowVisible(hwnd):
                    return True
                txt = self._window_text_timeout(user32, hwnd)
                if txt:
                    # Pastikan bukan jendela browser atau editor teks yang memuat kata Genshin Impact
                    if any( txt.strip() == gt or txt.strip().startswith(gt) for gt in self.GENSHIN_WINDOW_TITLES ):
                        found_hwnd = hwnd
                        return False
                return True

            wnd_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(enum_proc)
            user32.EnumWindows(wnd_proc, 0)

        if not found_hwnd:
            self.window_rect = None
            self.window_handle = None
            return None

        self.window_handle = found_hwnd

        if user32.IsIconic(found_hwnd):
            user32.PostMessageW(found_hwnd, 0x0112, 0xF120, 0)
            user32.ShowWindow(found_hwnd, 9)
            time.sleep(0.06)

        # Prioritaskan GetClientRect + ClientToScreen agar murni memotret kanvas game tanpa bingkai luar monitor
        client_rect = wintypes.RECT()
        user32.GetClientRect(found_hwnd, ctypes.byref(client_rect))
        pt = wintypes.POINT(0, 0)
        user32.ClientToScreen(found_hwnd, ctypes.byref(pt))
        w = client_rect.right - client_rect.left
        h = client_rect.bottom - client_rect.top
        pt_x = pt.x
        pt_y = pt.y

        if w <= 100 or h <= 100:
            rect = wintypes.RECT()
            user32.GetWindowRect(found_hwnd, ctypes.byref(rect))
            w = rect.right - rect.left
            h = rect.bottom - rect.top
            pt_x, pt_y = rect.left, rect.top

        if w <= 100 or h <= 100:
            return None

        # Clamp dengan batas Virtual Desktop Windows (SM_XVIRTUALSCREEN..SM_CXVIRTUALSCREEN)
        # agar BitBlt tidak pernah memotret piksel di luar area kartu grafis aktif
        v_left = user32.GetSystemMetrics(76)   # SM_XVIRTUALSCREEN
        v_top = user32.GetSystemMetrics(77)    # SM_YVIRTUALSCREEN
        v_width = user32.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
        v_height = user32.GetSystemMetrics(79) # SM_CYVIRTUALSCREEN

        if v_width > 0 and v_height > 0:
            v_right = v_left + v_width
            v_bottom = v_top + v_height
            clamped_left = max(v_left, int(pt_x))
            clamped_top = max(v_top, int(pt_y))
            clamped_right = min(v_right, int(pt_x + w))
            clamped_bottom = min(v_bottom, int(pt_y + h))
            w = max(1, clamped_right - clamped_left)
            h = max(1, clamped_bottom - clamped_top)
            pt_x, pt_y = clamped_left, clamped_top

        self.window_rect = {
            "left": int(pt_x),
            "top": int(pt_y),
            "width": int(w),
            "height": int(h),
        }
        return self.window_rect

    def focus_game_window(self) -> bool:
        """Memastikan jendela game Genshin Impact aktif di depan (foreground)."""
        hwnd = self.window_handle
        if not hwnd:
            self.find_game_window()
            hwnd = self.window_handle
        if not hwnd:
            return False

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        fg = user32.GetForegroundWindow()

        if user32.IsIconic(hwnd):
            user32.PostMessageW(hwnd, 0x0112, 0xF120, 0)
            user32.ShowWindow(hwnd, 9)
            time.sleep(0.05)

        if fg != hwnd:
            try:
                cur_thread = kernel32.GetCurrentThreadId()
                fg_thread = user32.GetWindowThreadProcessId(fg, None)
                target_thread = user32.GetWindowThreadProcessId(hwnd, None)
                if cur_thread != target_thread:
                    user32.AttachThreadInput(cur_thread, target_thread, True)
                if cur_thread != fg_thread and fg_thread != 0:
                    user32.AttachThreadInput(cur_thread, fg_thread, True)

                user32.ShowWindow(hwnd, 9)
                user32.SetForegroundWindow(hwnd)

                if cur_thread != fg_thread and fg_thread != 0:
                    user32.AttachThreadInput(cur_thread, fg_thread, False)
                if cur_thread != target_thread:
                    user32.AttachThreadInput(cur_thread, target_thread, False)
                time.sleep(0.04)
            except Exception:
                try:
                    user32.ShowWindow(hwnd, 9)
                    user32.SetForegroundWindow(hwnd)
                except Exception:
                    pass
        return True

    def is_game_active_window(self) -> bool:
        """Memeriksa apakah jendela aktif saat ini adalah Genshin Impact."""
        user32 = ctypes.windll.user32
        foreground_hwnd = user32.GetForegroundWindow()
        if not foreground_hwnd:
            return False

        if self.window_handle and foreground_hwnd == self.window_handle:
            return True

        active_title = self._window_text_timeout(user32, foreground_hwnd)

        return any(gt.lower() in active_title.lower() for gt in self.GENSHIN_WINDOW_TITLES)

    def capture_full_screen(self) -> Optional[np.ndarray]:
        """Menangkap seluruh frame monitor target menggunakan DXGI atau mss secara thread-safe."""
        with self.capture_lock:
            monitor = self._resolve_monitor_rect(self._get_mss())

            if self._camera is not None and not self._dxgi_failed:
                try:
                    frame = self._camera.grab()
                    if frame is not None:
                        self._dxgi_consecutive_errors = 0
                        self._last_frame = frame
                        if monitor is not None:
                            self.last_capture_rect = {
                                "left": int(monitor["left"]),
                                "top": int(monitor["top"]),
                                "width": int(monitor["width"]),
                                "height": int(monitor["height"]),
                            }
                            self.last_capture_space = "monitor"
                            self._log_capture_target("monitor", self.last_capture_rect)
                        return frame
                except Exception as e:
                    self._dxgi_consecutive_errors += 1
                    logger.warning("[ScreenCapture] DXGI grab error: %s (fail count: %d)", e, self._dxgi_consecutive_errors)
                    self._cleanup_dxgi()
                    if self._dxgi_consecutive_errors >= 2:
                        self._dxgi_failed = True
                    else:
                        self._init_dxgi()

            sct = self._get_mss()
            if sct is None or monitor is None:
                return None

            try:
                shot = sct.grab(monitor)
                frame = np.array(shot, dtype=np.uint8)[:, :, :3]
                self._last_frame = frame
                self.last_capture_rect = {
                    "left": int(monitor["left"]),
                    "top": int(monitor["top"]),
                    "width": int(monitor["width"]),
                    "height": int(monitor["height"]),
                }
                self.last_capture_space = "monitor"
                self._log_capture_target("monitor", self.last_capture_rect)
                return frame
            except Exception as e:
                logger.debug("[ScreenCapture] mss grab error, recreating thread-local sct: %s", e)
                sct = self._get_mss(force_recreate=True)
                return None

    def capture_full_game(self) -> Optional[np.ndarray]:
        """Menangkap area jendela Genshin Impact secara thread-safe dan bebas BitBlt error di multi-monitor."""
        with self.capture_lock:
            rect = self.find_game_window()
            monitor = self._resolve_monitor_rect(self._get_mss(), log_missing=False)

            # 1. DXGI hanya dipakai jika output-nya sudah dipastikan monitor target.
            if self._camera is not None and not self._dxgi_failed:
                try:
                    frame = self._camera.grab()
                    if frame is not None:
                        self._dxgi_consecutive_errors = 0
                        fh, fw = frame.shape[:2]
                        if monitor is None:
                            logger.warning(
                                "[ScreenCapture] Monitor target %d tidak lagi tersedia; "
                                "frame DXGI tidak dipakai. mss menangkap rect jendela game bila ada.",
                                self.monitor_index,
                            )
                        elif fw != int(monitor["width"]) or fh != int(monitor["height"]):
                            logger.info(
                                "[ScreenCapture] Resolusi DXGI %dx%d tidak sama dengan monitor %d (%dx%d); "
                                "capture memakai mss.",
                                fw, fh, self.monitor_index,
                                int(monitor["width"]), int(monitor["height"]),
                            )
                            self._dxgi_failed = True
                            self._cleanup_dxgi()
                        elif rect is None:
                            self._last_frame = frame
                            self.last_capture_rect = {
                                "left": int(monitor["left"]),
                                "top": int(monitor["top"]),
                                "width": int(monitor["width"]),
                                "height": int(monitor["height"]),
                            }
                            self.last_capture_space = "monitor"
                            self._log_capture_target("monitor", self.last_capture_rect)
                            return frame
                        elif self._rect_inside(rect, monitor):
                            local_left = rect["left"] - monitor["left"]
                            local_top = rect["top"] - monitor["top"]
                            right = min(fw, local_left + rect["width"])
                            bottom = min(fh, local_top + rect["height"])
                            if right - local_left > 100 and bottom - local_top > 100:
                                cropped = frame[local_top:bottom, local_left:right]
                                self._last_frame = cropped
                                self.last_capture_rect = {
                                    "left": int(rect["left"]),
                                    "top": int(rect["top"]),
                                    "width": int(right - local_left),
                                    "height": int(bottom - local_top),
                                }
                                self.last_capture_space = "jendela game"
                                self._log_capture_target("jendela game", self.last_capture_rect)
                                return cropped
                        else:
                            # Jendela game berada di monitor lain; mss menangkap rect aslinya.
                            self._log_foreign_game_window(rect)
                except Exception as e:
                    self._dxgi_consecutive_errors += 1
                    logger.warning("[ScreenCapture] DXGI capture_full_game error: %s", e)
                    self._cleanup_dxgi()
                    if self._dxgi_consecutive_errors >= 2:
                        self._dxgi_failed = True
                    else:
                        self._init_dxgi()

            # 2. Thread-Local mss capture dengan pemulihan otomatis jika konteks GDI berubah
            sct = self._get_mss()
            if sct is None:
                return None

            for attempt in range(2):
                try:
                    if rect and rect["width"] > 100 and rect["height"] > 100:
                        bbox = {
                            "left": int(rect["left"]),
                            "top": int(rect["top"]),
                            "width": int(rect["width"]),
                            "height": int(rect["height"]),
                        }
                        space = "jendela game"
                    else:
                        target = self._resolve_monitor_rect(sct)
                        if target is None:
                            return None
                        bbox = {
                            "left": int(target["left"]),
                            "top": int(target["top"]),
                            "width": int(target["width"]),
                            "height": int(target["height"]),
                        }
                        space = "monitor"
                    shot = sct.grab(bbox)

                    frame = np.array(shot, dtype=np.uint8)[:, :, :3]
                    self._last_frame = frame
                    self.last_capture_rect = {
                        "left": int(bbox["left"]),
                        "top": int(bbox["top"]),
                        "width": int(bbox["width"]),
                        "height": int(bbox["height"]),
                    }
                    self.last_capture_space = space
                    self._log_capture_target(space, self.last_capture_rect)
                    return frame
                except Exception as e:
                    # Recreate instance mss khusus thread ini jika terjadi BitBlt activation context error
                    sct = self._get_mss(force_recreate=True)
                    if attempt == 1:
                        logger.debug("[ScreenCapture] Hybrid mss retry failed: %s", e)

            return None

    def capture_roi(self, rel_x: float, rel_y: float, rel_w: float, rel_h: float) -> Optional[np.ndarray]:
        """Menangkap area kecil tertentu (ROI) berdasarkan persentase relatif ukuran layar (0.0 - 1.0)."""
        frame = self.capture_full_game()
        if frame is None or frame.size == 0:
            return None

        h, w = frame.shape[:2]
        x1 = max(0, int(rel_x * w))
        y1 = max(0, int(rel_y * h))
        x2 = min(w, int((rel_x + rel_w) * w))
        y2 = min(h, int((rel_y + rel_h) * h))

        if x2 <= x1 or y2 <= y1:
            return None

        return frame[y1:y2, x1:x2]

    def close(self):
        """Menutup resource capture dengan aman."""
        self._cleanup_dxgi()
        if hasattr(self._tls, "sct") and self._tls.sct is not None:
            try:
                self._tls.sct.close()
            except Exception:
                pass
            self._tls.sct = None