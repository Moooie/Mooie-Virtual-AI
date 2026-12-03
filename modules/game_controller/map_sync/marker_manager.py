"""Interactive Map Marker Manager & Spatial Indexer.
Mengelola titik penanda (chest, oculus, waypoint) menggunakan KD-Tree
untuk kueri spasial radius real-time (< 0.1 ms) dan pencatatan status item terkumpul.
"""

import json
import math
import os
from typing import Any, Dict, List, Optional
import numpy as np
from scipy.spatial import KDTree


class MarkerManager:
    """Manajer penanda spasial interaktif dengan indeks KD-Tree."""

    DEFAULT_CACHE_PATH = os.path.join("storage", "collected_markers.json")

    def __init__(self, cache_file: str = DEFAULT_CACHE_PATH):
        self.cache_file = cache_file
        self.markers: List[Dict[str, Any]] = []
        self._kd_tree: Optional[KDTree] = None
        self._coords_array: Optional[np.ndarray] = None
        self.collected_ids: set = set()
        self._load_collected_cache()

    def _load_collected_cache(self):
        """Memuat daftar ID marker yang sudah terkumpul dari disk."""
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.collected_ids = set(data.get("collected", []))
            except Exception:
                self.collected_ids = set()

    def _save_collected_cache(self):
        """Menyimpan daftar ID marker terkumpul ke disk."""
        os.makedirs(os.path.dirname(self.cache_file), exist_ok=True)
        try:
            with open(self.cache_file, "w", encoding="utf-8") as f:
                json.dump({"collected": sorted(list(self.collected_ids))}, f, indent=2)
        except Exception:
            pass

    def load_markers(self, marker_list: List[Dict[str, Any]]):
        """Memuat daftar marker dan membangun struktur indeks spasial KD-Tree."""
        self.markers = marker_list
        if not self.markers:
            self._kd_tree = None
            self._coords_array = None
            return

        coords = [[m["x"], m["y"]] for m in self.markers]
        self._coords_array = np.array(coords, dtype=np.float64)
        self._kd_tree = KDTree(self._coords_array)

    def mark_as_collected(self, marker_id: str):
        """Menandai marker sebagai sudah diambil agar tidak dikunjungi kembali."""
        self.collected_ids.add(marker_id)
        self._save_collected_cache()

    def is_collected(self, marker_id: str) -> bool:
        return marker_id in self.collected_ids

    def get_uncollected_count(self) -> int:
        return sum(1 for m in self.markers if m["id"] not in self.collected_ids)

    def get_nearby_markers(
        self,
        player_x: float,
        player_y: float,
        radius_meters: float = 35.0,
        player_heading_deg: float = 0.0,
        limit: int = 6,
    ) -> List[Dict[str, Any]]:
        """Mencari seluruh marker yang belum diambil dalam radius tertentu secara instan (< 0.1 ms).
        Mengembalikan daftar marker lengkap dengan jarak dan bearing relatif terhadap karakter.
        """
        if self._kd_tree is None or not self.markers:
            return []

        # Kueri indeks KD-Tree
        indices = self._kd_tree.query_ball_point([player_x, player_y], r=radius_meters)
        if not indices:
            return []

        results = []
        for idx in indices:
            m = self.markers[idx]
            m_id = m.get("id", f"m_{idx}")
            if m_id in self.collected_ids:
                continue

            dx = m["x"] - player_x
            dy = m["y"] - player_y
            dist = math.hypot(dx, dy)

            # Hitung bearing sudut relatif terhadap hadap pemain
            target_bearing = math.degrees(math.atan2(dx, -dy))
            rel_bearing = target_bearing - player_heading_deg
            while rel_bearing > 180.0:
                rel_bearing -= 360.0
            while rel_bearing < -180.0:
                rel_bearing += 360.0

            results.append({
                "id": m_id,
                "type": m.get("type", "chest"),
                "name": m.get("name", "Unknown Item"),
                "x": m["x"],
                "y": m["y"],
                "distance": round(dist, 1),
                "bearing_deg": round(rel_bearing, 1),
            })

        # Urutkan berdasarkan jarak terdekat
        results.sort(key=lambda item: item["distance"])
        return results[:limit]
