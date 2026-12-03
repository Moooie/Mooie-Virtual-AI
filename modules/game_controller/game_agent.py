"""Genshin Game Agent (Master Orchestrator).
Menghubungkan Vision, Combat Engine, Safety Guard, Cognitive VLA Agent,
dan Respon Emosi/Vokal Mooie (Fish Audio + 3D VRM).
"""

import threading
import time
import logging
from typing import Optional, Callable, Dict, Any
import numpy as np

from .virtual_controller import VirtualController
from .screen_capture import ScreenCapture
from .safety_guard import SafetyGuard
from .genshin_vision import GenshinVisionDetector
from .genshin_combat import GenshinCombatEngine
from .genshin_perception import GenshinPerceptionEngine
from .minimap_tracker import MinimapTracker
from .actions import ActionExecutor, ActionContext, VirtualControllerBackend
from .map_sync import MarkerManager
from .cognitive_agent import CognitiveAutonomousAgent

from modules.config import TARGET_MONITOR

logger = logging.getLogger("GenshinGameAgent")


class GenshinGameAgent:
    """Agen Otomasi Bermain Genshin Impact Secara Real-Time."""

    def __init__(
        self,
        controller_mode: str = "keyboard",
        voice_callback: Optional[Callable[[str, str], None]] = None,
        motion_callback: Optional[Callable[[str], None]] = None,
    ):
        self.controller = VirtualController(mode=controller_mode)
        self.screen_cap = ScreenCapture(monitor_index=TARGET_MONITOR)
        self.vision = GenshinVisionDetector()

        self.safety = SafetyGuard(
            controller=self.controller,
            screen_cap=self.screen_cap,
            killswitch_hotkey="ctrl+alt+k",
            on_emergency_stop=self._on_emergency_triggered,
        )

        self.combat = GenshinCombatEngine(
            controller=self.controller,
            vision_detector=self.vision,
            on_combat_event=self._on_combat_event,
        )

        # Mesin Persepsi Cepat & Pelacak Minimap (bantuan pengamatan pasif).
        self.perception = GenshinPerceptionEngine()
        self.tracker = MinimapTracker()

        # Action Primitives & Map Sync Radar
        self.action_backend = VirtualControllerBackend(self.controller)
        self.action_context = ActionContext(
            input_backend=self.action_backend,
            safety_guard=self.safety,
            tracker=self.tracker,
            on_event_cb=self._on_combat_event,
        )
        self.action_executor = ActionExecutor(self.action_context)
        self.marker_manager = MarkerManager()

        self.voice_callback = voice_callback
        self.motion_callback = motion_callback

        self.cognitive = CognitiveAutonomousAgent(
            controller=self.controller,
            screen_cap=self.screen_cap,
            combat_engine=self.combat,
            safety_guard=self.safety,
            voice_callback=self.voice_callback,
        )

        self._running = False
        self._loop_thread: Optional[threading.Thread] = None
        self._last_voice_time = 0.0
        self.voice_cooldown = 6.0

    def _on_emergency_triggered(self):
        """Dipanggil saat tombol darurat (Ctrl+Alt+K / Ctrl+Alt+Esc) ditekan."""
        self._running = False
        if hasattr(self, "cognitive"):
            self.cognitive.cancel_goal(silent=True)
        if hasattr(self, "action_executor"):
            self.action_executor.cancel_all()
        try:
            from .debug_viewer import get_debug_viewer
            get_debug_viewer().stop()
        except Exception:
            pass
        logger.warning("[GameAgent] Automasi dihentikan oleh Emergency Killswitch.")
        if self.voice_callback:
            try:
                self.voice_callback(
                    "[motion: surprised] [upset] Darurat! Aku hentikan semua kontrol stik sekarang ya!",
                    "surprised",
                )
            except Exception:
                pass

    def _on_combat_event(self, event_name: str, message: str):
        """Menangani reaksi emosi & celoteh suara Mooie berdasarkan situasi di game."""
        now = time.time()
        if (now - self._last_voice_time) < self.voice_cooldown:
            return

        speech_text = ""
        motion_tag = "talk"

        if event_name == "burst":
            speech_text = "[motion: excited] [happy] Rasakan serangan Elemental Burst ini!"
            motion_tag = "excited"
        elif event_name == "rotation_complete":
            speech_text = "[motion: yay] [delighted] Rencana kombatnya berjalan sesuai arahan!"

        if speech_text and self.voice_callback:
            self._last_voice_time = now
            try:
                self.voice_callback(speech_text, motion_tag)
            except Exception as e:
                logger.error("[GameAgent] Error saat memanggil voice callback: %s", e)

        if motion_tag and self.motion_callback:
            try:
                self.motion_callback(motion_tag)
            except Exception as e:
                logger.error("[GameAgent] Error saat memanggil motion callback: %s", e)

    def start_realtime_standby(self):
        """Menyiapkan agen dalam keadaan siaga penuh (Standby) dan mereset pengaman darurat.
        Memulai pengamatan layar pasif tanpa loop aksi mekanik.
        """
        if self._running and self._loop_thread and self._loop_thread.is_alive():
            logger.warning("[GameAgent] Pengamatan real-time sudah aktif.")
            return

        self.safety.reset()
        self._running = True
        self._loop_thread = threading.Thread(
            target=self._realtime_observer_worker,
            daemon=True,
            name="GenshinRealtimeObserver",
        )
        self._loop_thread.start()
        logger.info("[GameAgent] Mode Real-Time Standby aktif (Siap menerima tujuan otonom kapan saja).")

    def _realtime_observer_worker(self):
        """Worker ringan yang hanya berjalan jika diminta secara eksplisit dan otomatis tidur
        ketika CognitiveAutonomousAgent sedang aktif memegang kendali kamera.
        """
        logger.info("[GameAgent] Realtime observer worker aktif.")
        while self._running and not self.safety.is_stopped:
            # Jangan pernah berebut capture saat CognitiveAutonomousAgent sedang aktif bekerja!
            if hasattr(self, "cognitive") and self.cognitive.is_autonomous_active:
                time.sleep(0.5)
                continue

            if self.safety.is_safe_to_act(strict_window_check=True):
                frame = self.screen_cap.capture_full_game()
                if isinstance(frame, np.ndarray) and frame.size > 0:
                    try:
                        self.tracker.update(frame)
                    except Exception:
                        pass
            time.sleep(0.5)

    def stop(self):
        """Menghentikan seluruh aktivitas automasi dengan bersih."""
        self._running = False
        if hasattr(self, "cognitive"):
            self.cognitive.cancel_goal(silent=True)
        if hasattr(self, "action_executor"):
            self.action_executor.cancel_all()
        self.safety.pause()
        self.controller.emergency_release_all()
        if self._loop_thread and self._loop_thread.is_alive() and threading.current_thread() != self._loop_thread:
            self._loop_thread.join(timeout=1.0)
        self._loop_thread = None
        logger.info("[GameAgent] Loop automasi telah dihentikan secara aman.")

    def get_current_game_state(self) -> Optional[Dict[str, Any]]:
        """Mengambil frame layar dan menghasilkan State JSON lengkap secara instan."""
        frame = self.screen_cap.capture_full_game()
        if frame is None or frame.size == 0:
            return None

        track_info = self.tracker.update(frame)
        world_pos = track_info.get("world_pos")
        heading_deg = track_info.get("heading_deg", 0.0)
        state = self.perception.build_state(
            frame=frame,
            world_pos=world_pos,
            heading_deg=heading_deg,
            tracking_confidence=track_info.get("confidence", 0.0),
        )
        if world_pos and hasattr(self, "marker_manager"):
            state["nearby_markers"] = self.marker_manager.get_nearby_markers(
                player_x=world_pos[0],
                player_y=world_pos[1],
                player_heading_deg=heading_deg,
            )
        else:
            state["nearby_markers"] = []

        if not state["nearby_markers"] and state.get("landmarks"):
            state["nearby_markers"] = [
                {
                    "id": f"minimap_lm_{i}",
                    "type": lm["type"],
                    "name": lm["name"],
                    "distance": lm["radar_dist"],
                    "bearing_deg": lm["bearing_deg"],
                }
                for i, lm in enumerate(state["landmarks"])
            ]
        return state

    def submit_action(self, action: Any, state: Optional[Dict[str, Any]] = None) -> bool:
        """Mendaftarkan Action Primitive baru ke antrean berprioritas."""
        self.safety.reset()
        return self.action_executor.submit(action, state=state)

    def load_markers(self, marker_list: list):
        """Memuat daftar titik penanda interactive map ke KD-Tree radar."""
        self.marker_manager.load_markers(marker_list)

    def set_cognitive_goal(self, goal: str):
        """Menetapkan tujuan otonom mandiri pada Cognitive Agent.
        Otomatis me-reset SafetyGuard (unpause/clear killswitch) agar perintah baru langsung berjalan
        tanpa perlu toggle On/Off manual berulang kali.
        """
        self.safety.reset()
        self._running = True
        if hasattr(self, "cognitive"):
            self.cognitive.set_goal(goal)

    def cancel_cognitive_goal(self):
        """Membatalkan tujuan otonom mandiri."""
        if hasattr(self, "cognitive"):
            self.cognitive.cancel_goal()

    def step_cognitive_tick(self, manual_frame: Optional[np.ndarray] = None) -> Dict[str, Any]:
        """Mengeksekusi satu tick denyut kognitif VLA tunggal."""
        if hasattr(self, "cognitive"):
            return self.cognitive.step_tick(manual_frame=manual_frame)
        return {"status": "error", "reason": "Cognitive Agent tidak aktif."}

    def navigate_towards_bearing(self, bearing_deg: float, target_name: str = "waypoint", duration_sec: float = 6.0) -> bool:
        """Mengalihkan navigasi ke sistem CognitiveAutonomousAgent bebas loop statis."""
        logger.info("[GameAgent] Mengalihkan navigasi '%s' ke Cognitive VLA Agent...", target_name)
        self.set_cognitive_goal(
            f"Berada di dekat {target_name} yang terlihat pada arah sudut "
            f"{bearing_deg:+.1f} derajat dari posisi awal"
        )
        return True

    def execute_map_teleport(self, target_name: str = "nearest") -> bool:
        """Mengalihkan permintaan teleportasi peta ke sistem CognitiveAutonomousAgent (Closed-Loop VLA)
        agar LLM sendiri yang mengamati dan memilih langkah tanpa nilai koordinat statis.
        """
        logger.info("[GameAgent] Mengalihkan prosedur teleportasi ('%s') ke Cognitive VLA Agent...", target_name)
        if target_name and target_name.lower() != "nearest":
            self.set_cognitive_goal(f"Berada di region atau lokasi {target_name}")
        else:
            self.set_cognitive_goal("Berada di salah satu waypoint teleport terdekat")
        return True
