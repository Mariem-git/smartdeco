"""Recoloration par masque + transfert de teinte dans l'espace Lab (section 6)."""

from __future__ import annotations

import cv2
import numpy as np

from .colors import hex_to_lab, lab_to_rgb, rgb_to_lab


def feather(mask: np.ndarray, radius: int = 5) -> np.ndarray:
    """Adoucit les bords du masque pour éviter un détourage visible."""
    m = mask.astype(np.float32)
    if radius > 0:
        k = radius * 2 + 1
        m = cv2.GaussianBlur(m, (k, k), 0)
    return np.clip(m, 0.0, 1.0)


def recolor(rgb: np.ndarray, mask: np.ndarray, target_hex: str, strength: float = 1.0, keep_texture: float = 0.85) -> np.ndarray:
    """
    Change la couleur d'une zone en conservant ombres, lumière et texture :
    - a et b (chrominance) sont remplacés par ceux de la couleur cible ;
    - L (luminance) est recentré sur la luminance cible en gardant les variations locales.
    """
    if mask.shape[:2] != rgb.shape[:2]:
        mask = cv2.resize(mask.astype(np.uint8), (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_NEAREST) > 0
    m = mask.astype(bool)
    if not m.any():
        return rgb.copy()

    lab = rgb_to_lab(rgb)
    target = hex_to_lab(target_hex)
    L = lab[..., 0]
    mean_L = float(L[m].mean())

    new = lab.copy()
    # Variations locales de luminance (ombres, texture) conservées autour de la luminance cible.
    new[..., 0] = np.clip(target[0] + (L - mean_L) * keep_texture, 0, 100)
    new[..., 1] = target[1]
    new[..., 2] = target[2]

    alpha = feather(m, radius=max(2, min(rgb.shape[:2]) // 300)) * strength
    # Fusion en RGB : les pixels hors masque restent strictement identiques.
    recolored = lab_to_rgb(new).astype(np.float32)
    a = alpha[..., None]
    return np.clip(rgb.astype(np.float32) * (1 - a) + recolored * a + 0.5, 0, 255).astype(np.uint8)


def recolor_many(rgb: np.ndarray, targets: list[tuple[np.ndarray, str]]) -> np.ndarray:
    out = rgb
    for mask, hx in targets:
        out = recolor(out, mask, hx)
    return out
