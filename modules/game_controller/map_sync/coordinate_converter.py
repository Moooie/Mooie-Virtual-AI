"""Coordinate Converter & Affine Transformer (Interactive Map <-> In-Game Minimap).
Mengonversi koordinat 2D peta web (misal Kongying Tavern / HoYoLAB / Teyvat GPS)
ke koordinat dunia in-game tanpa membaca memori game.
"""

from typing import List, Tuple
import numpy as np


class CoordinateConverter:
    """Konverter koordinat 2D berbasis transformasi Affine linier."""

    # Titik Ground Control Point (GCP) patokan Mondstadt default
    # [(map_x, map_y), (game_x, game_y)]
    DEFAULT_GCPS = [
        # Statue of the Seven - Windrise
        ((2350.0, 1850.0), (1050.0, 420.0)),
        # Statue of the Seven - Dawn Winery
        ((1820.0, 2410.0), (410.0, 1120.0)),
        # Mondstadt City Fountain Teleport
        ((2100.0, 1380.0), (740.0, -150.0)),
    ]

    def __init__(self, gcps: List[Tuple[Tuple[float, float], Tuple[float, float]]] = None):
        self.matrix_m2g = np.eye(3, dtype=np.float64)
        self.matrix_g2m = np.eye(3, dtype=np.float64)
        self.calibrate(gcps or self.DEFAULT_GCPS)

    def calibrate(self, gcps: List[Tuple[Tuple[float, float], Tuple[float, float]]]):
        """Menghitung matriks transformasi affine dari minimal 3 pasang titik patokan GCP."""
        if not gcps or len(gcps) < 3:
            return

        import cv2
        src_pts = np.array([pt[0] for pt in gcps], dtype=np.float32)
        dst_pts = np.array([pt[1] for pt in gcps], dtype=np.float32)

        # ponytail: estimateAffine2D handles >=3 GCPs with outlier rejection; upgrade to homography if non-affine perspective needed
        try:
            if len(gcps) == 3:
                m = cv2.getAffineTransform(src_pts[:3], dst_pts[:3])
            else:
                m, _ = cv2.estimateAffine2D(src_pts, dst_pts)
                if m is None:
                    m = cv2.getAffineTransform(src_pts[:3], dst_pts[:3])

            m2g = np.vstack([m, [0, 0, 1]])
            if abs(np.linalg.det(m2g)) > 1e-7:
                self.matrix_m2g = m2g
                self.matrix_g2m = np.linalg.inv(m2g)
        except Exception:
            pass

    def map_to_game(self, map_x: float, map_y: float) -> Tuple[float, float]:
        """Mengonversi koordinat peta web ke koordinat dunia game."""
        pt = np.array([map_x, map_y, 1.0], dtype=np.float64)
        res = self.matrix_m2g @ pt
        return float(res[0]), float(res[1])

    def game_to_map(self, game_x: float, game_y: float) -> Tuple[float, float]:
        """Mengonversi koordinat dunia game ke koordinat peta web."""
        pt = np.array([game_x, game_y, 1.0], dtype=np.float64)
        res = self.matrix_g2m @ pt
        return float(res[0]), float(res[1])
