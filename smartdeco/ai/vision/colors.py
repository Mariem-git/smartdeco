"""Couleurs : conversions Lab, K-means sur l'espace Lab, nommage, distance ΔE."""

from __future__ import annotations

import cv2
import numpy as np
from sklearn.cluster import KMeans

# Couleurs nommées (français) utilisées pour décrire les palettes au client.
NAMED = {
    "blanc": "#F5F3EF",
    "blanc cassé": "#EFE9DF",
    "crème": "#F2E8D5",
    "beige": "#D9C7A7",
    "sable": "#CDB891",
    "lin": "#E3D9C6",
    "taupe": "#8B7D6B",
    "greige": "#B8AFA3",
    "gris clair": "#C9C9C7",
    "gris": "#9A9A9A",
    "anthracite": "#3E4043",
    "noir": "#1E1E1E",
    "bois clair": "#C8A27A",
    "bois": "#A47148",
    "noyer": "#6B4A33",
    "terracotta": "#C46A4A",
    "brique": "#9E4A35",
    "rouge": "#B23A3A",
    "rose poudré": "#D9A5A0",
    "orange brûlé": "#C8702E",
    "ocre": "#C69A3E",
    "moutarde": "#C9A227",
    "jaune": "#E3C35A",
    "sauge": "#9CAF88",
    "vert olive": "#7A7A45",
    "vert forêt": "#2F4F3A",
    "vert": "#6B8E5A",
    "turquoise": "#3FA7A3",
    "bleu canard": "#1F5E66",
    "bleu": "#4A6FA5",
    "bleu nuit": "#1F2E4A",
    "bleu ciel": "#A9C6DE",
    "lavande": "#B4A7CF",
    "violet": "#7D5BA6",
    "prune": "#5E3A4E",
}


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(rgb) -> str:
    r, g, b = (int(np.clip(round(float(c)), 0, 255)) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """RGB uint8 (..., 3) → Lab CIE (L 0-100, a/b ≈ -128..127), en float32."""
    arr = np.asarray(rgb, dtype=np.float32).reshape(-1, 1, 3) / 255.0
    lab = cv2.cvtColor(arr, cv2.COLOR_RGB2LAB)
    return lab.reshape(np.asarray(rgb).shape[:-1] + (3,))


def lab_to_rgb(lab: np.ndarray) -> np.ndarray:
    arr = np.asarray(lab, dtype=np.float32)
    shape = arr.shape
    rgb = cv2.cvtColor(arr.reshape(-1, 1, 3), cv2.COLOR_LAB2RGB)
    return np.clip(rgb.reshape(shape) * 255.0, 0, 255).astype(np.uint8)


def hex_to_lab(h: str) -> np.ndarray:
    return rgb_to_lab(np.array([hex_to_rgb(h)], dtype=np.uint8))[0]


def delta_e(lab1, lab2) -> float:
    """ΔE76 : suffisant pour comparer des couleurs de décoration."""
    return float(np.linalg.norm(np.asarray(lab1, dtype=np.float32) - np.asarray(lab2, dtype=np.float32)))


def color_name(h: str) -> str:
    lab = hex_to_lab(h)
    return min(NAMED, key=lambda n: delta_e(lab, hex_to_lab(NAMED[n])))


def dominant_colors(rgb: np.ndarray, k: int = 5, mask: np.ndarray | None = None, sample: int = 20000, seed: int = 0) -> list[dict]:
    """K-means dans l'espace Lab (perceptuellement uniforme) → couleurs dominantes triées par proportion."""
    pixels = rgb.reshape(-1, 3) if mask is None else rgb[mask.astype(bool)]
    if len(pixels) == 0:
        return []
    rng = np.random.default_rng(seed)
    if len(pixels) > sample:
        pixels = pixels[rng.choice(len(pixels), sample, replace=False)]
    lab = rgb_to_lab(pixels.astype(np.uint8))
    k = max(1, min(k, len(np.unique(pixels, axis=0))))
    km = KMeans(n_clusters=k, n_init=4, random_state=seed).fit(lab)
    counts = np.bincount(km.labels_, minlength=k).astype(float)
    order = np.argsort(-counts)
    centers_rgb = lab_to_rgb(km.cluster_centers_[order])
    out = []
    for i, idx in enumerate(order):
        hx = rgb_to_hex(centers_rgb[i])
        out.append(
            {
                "hex": hx,
                "lab": [round(float(v), 2) for v in km.cluster_centers_[idx]],
                "ratio": round(float(counts[idx] / counts.sum()), 4),
                "name": color_name(hx),
            }
        )
    return out
