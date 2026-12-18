"""Score de qualité de la photo (netteté, exposition, résolution), entre 0 et 1."""

from __future__ import annotations

import cv2
import numpy as np


def quality_score(rgb: np.ndarray) -> float:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    sharpness = min(1.0, cv2.Laplacian(gray, cv2.CV_64F).var() / 300.0)
    mean = gray.mean() / 255.0
    exposure = 1.0 - min(1.0, abs(mean - 0.5) * 2.2)
    clipped = ((gray < 5) | (gray > 250)).mean()
    resolution = min(1.0, (rgb.shape[0] * rgb.shape[1]) / (1024 * 768))
    score = 0.45 * sharpness + 0.3 * exposure + 0.15 * resolution + 0.1 * (1 - min(1.0, clipped * 4))
    return round(float(np.clip(score, 0, 1)), 3)
