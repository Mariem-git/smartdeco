"""CLIP : classification zéro-shot (type de pièce, style) et embeddings 512-d pour pgvector."""

from __future__ import annotations

import io
import threading
from functools import lru_cache

import httpx
import numpy as np
from PIL import Image

from ..settings import ai_setting
from .device import device

# Classes inspirées de Places365 (scènes intérieures), en anglais pour CLIP et libellé français en sortie.
ROOM_LABELS = {
    "living room": "salon",
    "bedroom": "chambre",
    "kitchen": "cuisine",
    "bathroom": "salle de bain",
    "home office": "bureau",
    "dining room": "salle à manger",
    "entrance hall": "entrée",
    "child's bedroom": "chambre d'enfant",
}
STYLE_LABELS = {
    "scandinavian": "scandinave",
    "minimalist": "minimaliste",
    "industrial": "industriel",
    "bohemian": "bohème",
    "modern": "moderne",
    "contemporary": "contemporain",
    "classic": "classique",
    "mediterranean": "méditerranéen",
    "traditional tunisian": "tunisien",
    "japandi": "japandi",
    "art deco": "art déco",
    "warm cozy natural": "chaleureux",
}

_lock = threading.Lock()


@lru_cache
def _load():
    from transformers import CLIPModel, CLIPProcessor

    name = ai_setting("CLIP_MODEL")
    model = CLIPModel.from_pretrained(name).to(device()).eval()
    proc = CLIPProcessor.from_pretrained(name)
    return model, proc


def _normalize(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-8)


def embed_texts(texts: list[str]) -> np.ndarray:
    import torch

    model, proc = _load()
    with _lock, torch.no_grad():
        inputs = proc(text=texts, return_tensors="pt", padding=True, truncation=True, max_length=77).to(device())
        feats = model.get_text_features(**inputs)
    return _normalize(feats.cpu().numpy().astype(np.float32))


def embed_images(images: list[Image.Image]) -> np.ndarray:
    import torch

    model, proc = _load()
    with _lock, torch.no_grad():
        inputs = proc(images=images, return_tensors="pt").to(device())
        feats = model.get_image_features(**inputs)
    return _normalize(feats.cpu().numpy().astype(np.float32))


def zero_shot(image: Image.Image, labels: dict[str, str], template: str) -> list[dict]:
    img = embed_images([image])[0]
    txt = embed_texts([template.format(label) for label in labels])
    logits = 100.0 * txt @ img
    probs = np.exp(logits - logits.max())
    probs /= probs.sum()
    ranked = sorted(zip(labels.values(), probs, strict=True), key=lambda x: -x[1])
    return [{"label": name, "score": round(float(p), 4)} for name, p in ranked]


def classify_room(image: Image.Image) -> list[dict]:
    return zero_shot(image, ROOM_LABELS, "a photo of a {}")


def classify_style(image: Image.Image) -> list[dict]:
    return zero_shot(image, STYLE_LABELS, "a {} style interior")


def fetch_image(url: str) -> Image.Image | None:
    try:
        r = httpx.get(url, timeout=15, follow_redirects=True)
        r.raise_for_status()
        return Image.open(io.BytesIO(r.content)).convert("RGB")
    except Exception:  # noqa: BLE001 — une image produit indisponible ne bloque pas l'embedding texte
        return None


def embed_product(text: str, image_url: str | None) -> np.ndarray:
    """Embedding produit = moyenne normalisée de la fiche texte et de la photo (si disponible)."""
    t = embed_texts([text])[0]
    img = fetch_image(image_url) if image_url else None
    if img is None:
        return t
    i = embed_images([img])[0]
    return _normalize((t + i) / 2.0)
