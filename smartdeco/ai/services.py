"""
Modules IA intégrés à Django (section 6) : analyse, segmentation, palette, recoloration,
embeddings CLIP pour la recommandation, rendu complet optionnel.
En mode léger (AI_LITE_MODE=true), aucun modèle PyTorch n'est chargé.
"""

from __future__ import annotations

import base64
import hashlib
import time

import httpx
import numpy as np
from django.core.cache import cache
from django.utils.translation import gettext as _
from PIL import Image

from . import storage
from .models import segmentation
from .settings import ai_setting
from .vision.colors import dominant_colors
from .vision.palette import build_palette, normalize_style
from .vision.quality import quality_score
from .vision.recolor import recolor_many

# Surface typique (m²) par type de pièce, pour l'estimation grossière.
TYPICAL_SURFACE = {
    "salon": 22,
    "chambre": 13,
    "cuisine": 10,
    "salle de bain": 6,
    "bureau": 10,
    "salle à manger": 15,
    "entrée": 6,
    "chambre d'enfant": 11,
}


def _segment_cached(key: str, rgb: np.ndarray):
    """L'analyse et la segmentation travaillent sur la même photo : on ne segmente qu'une fois."""
    cache_key = "seg:" + hashlib.sha1(key.encode()).hexdigest()
    masks_keys = cache.get(cache_key)
    if masks_keys:
        try:
            return {k: storage.load_mask(v) for k, v in masks_keys["masks"].items()}, masks_keys["method"], masks_keys["masks"]
        except FileNotFoundError:
            pass
    masks, method = segmentation.segment(rgb)
    base = key.rsplit(".", 1)[0]
    stored = {label: storage.save_mask(f"{base}.mask-{label}.png", m) for label, m in masks.items()}
    cache.set(cache_key, {"masks": stored, "method": method}, 7 * 24 * 3600)
    return masks, method, stored


def analyze(image_key: str) -> dict:
    """Type de pièce et style actuel (CLIP zéro-shot), couleurs dominantes (K-means Lab), qualité, surface estimée."""
    t0 = time.time()
    rgb = storage.load_rgb(image_key)
    colors = dominant_colors(rgb, k=5)
    if ai_setting("LITE_MODE"):
        rooms = [{"label": "salon", "score": 1.0}]
        styles = [{"label": "contemporain", "score": 1.0}]
    else:
        from .models import clip

        pil = Image.fromarray(rgb)
        rooms, styles = clip.classify_room(pil), clip.classify_style(pil)
    room = rooms[0]["label"]
    surface = None
    masks, _m, _k = _segment_cached(image_key, rgb)
    floor_ratio = float(masks["floor"].mean()) if "floor" in masks else 0.0
    if floor_ratio > 0.03:
        surface = round(TYPICAL_SURFACE.get(room, 15) * min(1.6, max(0.6, floor_ratio / 0.25)), 1)
    return {
        "room_type": room,
        "room_confidence": rooms[0]["score"],
        "room_candidates": rooms[:3],
        "current_style": styles[0]["label"],
        "style_candidates": styles[:3],
        "dominant_colors": colors,
        "estimated_surface_m2": surface,
        "quality_score": quality_score(rgb),
        "duration_ms": int((time.time() - t0) * 1000),
    }


def segment(image_key: str) -> dict:
    """Masques murs / sol / plafond / fenêtres / meubles, enregistrés en PNG à côté de l'image."""
    rgb = storage.load_rgb(image_key)
    masks, method, stored = _segment_cached(image_key, rgb)
    return {"masks": [{"label": k, "key": stored[k], "area_ratio": round(float(m.mean()), 4)} for k, m in masks.items()], "method": method}


def palette(style: str, existing: list, liked: list[str], avoid: list[str]) -> dict:
    return {"style": normalize_style(style), "colors": build_palette(style, existing, liked, avoid)}


def recolor(image_key: str, output_key: str, targets: list[tuple[str, str]]) -> dict:
    """targets : [(clé du masque, couleur hex)]."""
    rgb = storage.load_rgb(image_key)
    out = recolor_many(rgb, [(storage.load_mask(m), hx) for m, hx in targets])
    key = storage.save_rgb(output_key, out)
    return {"output_key": key, "width": int(out.shape[1]), "height": int(out.shape[0])}


def _pseudo_embedding(text: str, dim: int = 512) -> list[float]:
    """Embedding déterministe par sacs de mots hachés — mode léger uniquement (démo sans PyTorch)."""
    v = np.zeros(dim, dtype=np.float32)
    for word in text.lower().split():
        h = int(hashlib.md5(word.encode()).hexdigest(), 16)
        v[h % dim] += 1.0 if (h >> 9) & 1 else -1.0
    n = np.linalg.norm(v)
    return (v / n if n else v).round(6).tolist()


def embed_text(text: str) -> list[float]:
    if ai_setting("LITE_MODE"):
        return _pseudo_embedding(text)
    from .models import clip

    return clip.embed_texts([text])[0].round(6).tolist()


def embed_product(text: str, image_url: str | None) -> list[float]:
    if ai_setting("LITE_MODE"):
        return _pseudo_embedding(text)
    from .models import clip

    return clip.embed_product(text, image_url).round(6).tolist()


NEGATIVE = "deformed, distorted walls, extra windows, blurry, low quality, text, watermark, people"


def render(image_key: str, output_key: str, style: str, prompt: str) -> str:
    """Rendu complet optionnel (Stable Diffusion + ControlNet profondeur) via une API managée."""
    from smartdeco.core.errors import ServiceUnavailable

    url = ai_setting("RENDER_API_URL")
    if not url:
        raise ServiceUnavailable(_("Rendu complet non configuré (RENDER_API_URL)"))
    data_uri = "data:image/webp;base64," + base64.b64encode(storage.read_bytes(image_key)).decode()
    r = httpx.post(
        url,
        headers={"authorization": f"Bearer {ai_setting('RENDER_API_KEY')}"},
        json={
            "image": data_uri,
            "prompt": f"interior design photo, {style} style, {prompt}, same room layout, realistic lighting",
            "negative_prompt": NEGATIVE,
            "controlnet": "depth",
        },
        timeout=170,
    )
    r.raise_for_status()
    body = r.json()
    raw = base64.b64decode(body["image"].split(",")[-1]) if "image" in body else httpx.get(body["url"], timeout=60).content
    return storage.write_bytes(output_key, raw)
