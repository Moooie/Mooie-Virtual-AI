"""Realtime OpenCV Visual Debugger (Non-Blocking, No-Focus-Steal & True Anti-Mirror).
Menampilkan feed visual Set-of-Mark secara langsung di jendela preview mengambang
tanpa mencuri fokus jendela game dan menutup seluruh area jendela (termasuk title bar) dari tangkapan kamera.
"""

import ctypes
from ctypes import wintypes
import logging
import threading
import time
from typing import Dict, Any, List, Optional, Tuple
import cv2
import numpy as np

logger = logging.getLogger("VisualDebugger")


class DebugViewer:
    """Preview visual real-time non-blocking menggunakan dedicated background thread."""

    _instance: Optional["DebugViewer"] = None
    _instance_lock = threading.Lock()

    @classmethod
    def get_instance(cls) -> "DebugViewer":
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def __init__(
        self,
        win_name: str = "Mooie Vision Debugger",
        win_x: int = 20,
        win_y: int = 760,
        win_w: int = 440,
        win_h: int = 248,
        enabled: bool = True,
    ):
        self.win_name = win_name
        self.win_x = win_x
        self.win_y = win_y
        self.win_w = win_w
        self.win_h = win_h
        self.enabled = enabled

        self._lock = threading.Lock()
        self._latest_data: Optional[Dict[str, Any]] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._is_active = False
        self._last_frame_size: Tuple[int, int] = (1920, 1080)

    def is_active(self) -> bool:
        """Mengembalikan status apakah viewer sedang aktif dan melayang di layar."""
        return self._is_active and self.enabled

    def get_exclusion_rect(self) -> Optional[Tuple[int, int, int, int]]:
        """Mengembalikan koordinat aktual (x1, y1, x2, y2) jendela preview (termasuk Title Bar Windows)
        relatif terhadap jendela game agar 100% tertutup anti-mirror mask di resolusi 720p maupun 1080p.
        """
        if not self.is_active():
            return None

        try:
            user32 = ctypes.windll.user32
            dbg_hwnd = user32.FindWindowW(None, self.win_name)
            if dbg_hwnd and user32.IsWindowVisible(dbg_hwnd):
                dbg_rect = wintypes.RECT()
                user32.GetWindowRect(dbg_hwnd, ctypes.byref(dbg_rect))

                # Cari posisi sudut kiri-atas client game sebagai titik (0, 0) frame
                game_pt = wintypes.POINT(0, 0)
                for title in ["Genshin Impact", "原神", "YuanShen"]:
                    g_hwnd = user32.FindWindowW(None, title)
                    if g_hwnd:
                        user32.ClientToScreen(g_hwnd, ctypes.byref(game_pt))
                        break

                rel_x1 = dbg_rect.left - game_pt.x - 4
                rel_y1 = dbg_rect.top - game_pt.y - 4
                rel_x2 = dbg_rect.right - game_pt.x + 4
                rel_y2 = dbg_rect.bottom - game_pt.y + 4
                return (int(rel_x1), int(rel_y1), int(rel_x2), int(rel_y2))
        except Exception:
            pass

        # Fallback jika handle jendela belum terdeteksi
        return (self.win_x, self.win_y, self.win_x + self.win_w, self.win_y + self.win_h)

    def start(self):
        """Menyalakan worker thread jendela preview OpenCV."""
        if not self.enabled:
            return

        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._is_active = True
                return
            self._stop_event.clear()
            self._is_active = True
            self._thread = threading.Thread(target=self._worker_loop, daemon=True)
            self._thread.start()
            logger.info("[VisualDebugger] Thread visual debugger aktif.")

    def stop(self):
        """Menghentikan thread dan menutup jendela preview secara bersih."""
        with self._lock:
            was_active = self._is_active
            self._is_active = False
            self._stop_event.set()
            self._latest_data = None
            th = self._thread
            self._thread = None

        if th is not None and th.is_alive() and threading.current_thread() != th:
            th.join(timeout=0.6)

        if was_active:
            logger.info("[VisualDebugger] Visual debugger dihentikan.")

    def clear(self):
        """Membersihkan frame saat tujuan selesai atau dibatalkan."""
        with self._lock:
            self._latest_data = None

    def update(
        self,
        frame: Optional[np.ndarray],
        nodes: Optional[List[Dict[str, Any]]] = None,
        state: str = "OVERWORLD",
        last_action: str = "None",
        delta_score: float = 0.0,
    ):
        """Memperbarui data visual secara non-blocking (single-slot buffer)."""
        if not self.enabled or frame is None or frame.size == 0:
            return

        if not self._is_active:
            self.start()

        h_f, w_f = frame.shape[:2]
        self._last_frame_size = (w_f, h_f)

        data = {
            "frame": frame.copy(),
            "nodes": list(nodes) if nodes else [],
            "state": state,
            "last_action": last_action,
            "delta_score": delta_score,
            "timestamp": time.time(),
        }

        with self._lock:
            self._latest_data = data

    def _apply_no_activate_style(self):
        """Menerapkan atribut Win32 WS_EX_NOACTIVATE agar jendela preview tidak mencuri fokus dari Genshin Impact."""
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.FindWindowW(None, self.win_name)
            if hwnd:
                GWL_EXSTYLE = -20
                WS_EX_TOPMOST = 0x00000008
                WS_EX_NOACTIVATE = 0x08000000
                cur_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                user32.SetWindowLongW(hwnd, GWL_EXSTYLE, cur_style | WS_EX_TOPMOST | WS_EX_NOACTIVATE)

                # Kembalikan fokus ke jendela Genshin Impact jika sempat terambil saat inisialisasi
                for title in ["Genshin Impact", "原神", "YuanShen"]:
                    g_hwnd = user32.FindWindowW(None, title)
                    if g_hwnd:
                        user32.SetForegroundWindow(g_hwnd)
                        break
        except Exception:
            pass

    def _render(self, data: Dict[str, Any]) -> np.ndarray:
        """Merender frame Set-of-Mark, bounding box dengan skema warna, dan HUD status."""
        orig_frame = data["frame"]
        h_orig, w_orig = orig_frame.shape[:2]

        sx = self.win_w / float(w_orig) if w_orig > 0 else 1.0
        sy = self.win_h / float(h_orig) if h_orig > 0 else 1.0

        canvas = cv2.resize(orig_frame, (self.win_w, self.win_h), interpolation=cv2.INTER_LINEAR)

        for node in data.get("nodes", []):
            ntype = str(node.get("type", ""))
            x_scaled = int(node.get("x", 0) * sx)
            y_scaled = int(node.get("y", 0) * sy)

            if "CONFIRM_TELEPORT_BTN" in ntype or "SWITCH_LAYER_BTN" in ntype:
                color = (0, 0, 255)
            elif "WAYPOINT_CANDIDATE" in ntype or "cyan_waypoint_marker" in ntype:
                color = (255, 255, 0)
            elif "REGION_CURRENT" in ntype:
                color = (220, 245, 255)
            elif "REGION_OPTION" in ntype:
                color = (0, 165, 255)
            elif "DIALOG_CHOICE" in ntype:
                color = (0, 215, 255)
            elif "HAZARD" in ntype:
                color = (0, 0, 255)  # Merah bahaya untuk probe air / jurang
            elif "ROAD_CORRIDOR" in ntype:
                color = (255, 140, 0) if "on_track" in ntype else (0, 165, 255)  # Biru/Oranye untuk koridor jalan
            elif "YOLO_OBJECT" in ntype:
                ntype_lower = ntype.lower()
                if "locked" in ntype_lower or "guarded" in ntype_lower:
                    color = (0, 0, 255)  # Merah murni untuk Peti Tersegel Merah
                elif "enemy" in ntype_lower:
                    color = (255, 0, 255)  # Ungu / Magenta untuk Musuh
                elif "chest" in ntype_lower:
                    color = (0, 0, 255)  # Kotak merah untuk Peti Harta (Chest)
                elif "ore" in ntype_lower:
                    color = (255, 128, 0)  # Biru langit / Oranye untuk Batu Tambang
                elif "oculus" in ntype_lower:
                    color = (0, 255, 255)  # Cyan terang untuk Oculus
                else:
                    color = (180, 255, 0)
            else:
                color = (0, 255, 128)

            box = node.get("box")
            if box and len(box) == 4:
                bx1 = max(0, min(self.win_w - 1, int(box[0] * sx)))
                by1 = max(0, min(self.win_h - 1, int(box[1] * sy)))
                bx2 = max(0, min(self.win_w - 1, int(box[2] * sx)))
                by2 = max(0, min(self.win_h - 1, int(box[3] * sy)))
                cv2.rectangle(canvas, (bx1, by1), (bx2, by2), color, 2 if ("YOLO_OBJECT" in ntype or "HAZARD" in ntype) else 1)
                if "YOLO_OBJECT" in ntype or "HAZARD" in ntype or "ROAD_CORRIDOR" in ntype:
                    short_lbl = ntype.split(":")[-1]
                    cv2.putText(
                        canvas,
                        short_lbl,
                        (bx1, max(12, by1 - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.32,
                        color,
                        1,
                        cv2.LINE_AA,
                    )

            cv2.circle(canvas, (x_scaled, y_scaled), 3, color, -1)

            node_id = str(node.get("id", ""))
            if node_id:
                cv2.putText(
                    canvas,
                    f"[{node_id}]",
                    (x_scaled + 2, max(12, y_scaled - 2)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.35,
                    color,
                    1,
                    cv2.LINE_AA,
                )

        overlay = canvas.copy()
        cv2.rectangle(overlay, (0, 0), (self.win_w, 32), (0, 0, 0), -1)
        cv2.addWeighted(overlay, 0.70, canvas, 0.30, 0, canvas)

        state = data.get("state", "OVERWORLD")
        delta = data.get("delta_score", 0.0)
        action_desc = data.get("last_action", "None")

        hud_line1 = f"STATE: {state} | DELTA: {delta:.2f}"
        hud_line2 = f"ACT: {action_desc[:36]}"

        state_color = (0, 255, 128)
        if "DIALOG" in state:
            state_color = (0, 215, 255)
        elif "MAP" in state:
            state_color = (255, 255, 0)
        elif "LOADING" in state or "PIN" in state:
            state_color = (0, 0, 255)

        cv2.putText(canvas, hud_line1, (6, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.36, state_color, 1, cv2.LINE_AA)
        cv2.putText(canvas, hud_line2, (6, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.31, (220, 220, 220), 1, cv2.LINE_AA)

        return canvas

    def _worker_loop(self):
        """Loop thread latar belakang OpenCV imshow & waitKey."""
        try:
            cv2.namedWindow(self.win_name, cv2.WINDOW_NORMAL)
            cv2.resizeWindow(self.win_name, self.win_w, self.win_h)
            fw, fh = self._last_frame_size
            safe_y = min(self.win_y, max(20, fh - self.win_h - 50))
            cv2.moveWindow(self.win_name, self.win_x, safe_y)
            try:
                cv2.setWindowProperty(self.win_name, cv2.WND_PROP_TOPMOST, 1)
            except Exception:
                pass
            self._apply_no_activate_style()
        except Exception as e:
            logger.debug("[VisualDebugger] Init window exception (headless/test): %s", e)
            return

        positioned_to_frame = False
        while not self._stop_event.is_set():
            data = None
            with self._lock:
                if self._latest_data is not None:
                    data = self._latest_data

            if data is not None:
                try:
                    if not positioned_to_frame:
                        h_o, w_o = data["frame"].shape[:2]
                        safe_y = min(self.win_y, max(20, h_o - self.win_h - 50))
                        cv2.moveWindow(self.win_name, self.win_x, safe_y)
                        self._apply_no_activate_style()
                        positioned_to_frame = True

                    canvas = self._render(data)
                    cv2.imshow(self.win_name, canvas)
                except Exception as e:
                    logger.debug("[VisualDebugger] Render/imshow exception: %s", e)

            try:
                key = cv2.waitKey(30)
                if key == 27:
                    break
            except Exception:
                time.sleep(0.03)

        try:
            cv2.destroyWindow(self.win_name)
        except Exception:
            pass


def get_debug_viewer() -> DebugViewer:
    """Fungsi pembantu untuk mengakses singleton DebugViewer."""
    return DebugViewer.get_instance()


def get_debug_exclusion_rect() -> Optional[Tuple[int, int, int, int]]:
    """Fungsi pembantu untuk mendapatkan area eksklusi jendela preview."""
    return DebugViewer.get_instance().get_exclusion_rect()