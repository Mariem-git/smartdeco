"""DINOv2 : embeddings d'images auto-supervisés, comparés à CLIP pour l'axe de recherche 2."""

from __future__ import annotations

import threading
from functools import lru_cache

import numpy as np
from PIL import Image

from .device import device

DINO_MODEL = "facebook/dinov2-small"
_lock = threading.Lock()


@lru_cache
def _load():
    from transformers import AutoImageProcessor, AutoModel

    proc = AutoImageProcessor.from_pretrained(DINO_MODEL)
    model = AutoModel.from_pretrained(DINO_MODEL).to(device()).eval()
    return model, proc


def embed_images(images: list[Image.Image]) -> np.ndarray:
    """Vecteur [CLS] normalisé de chaque image."""
    import torch

    model, proc = _load()
    with _lock, torch.no_grad():
        inputs = proc(images=images, return_tensors="pt").to(device())
        feats = model(**inputs).last_hidden_state[:, 0]
    v = feats.cpu().numpy().astype(np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-8)
