"""
Segmentation de la pièce : murs, sol, plafond, fenêtres, meubles.

- SegFormer entraîné sur ADE20K donne l'étiquette sémantique de chaque pixel ;
- si un checkpoint Segment Anything (SAM) est fourni, ses masques (bords très précis)
  sont étiquetés par vote majoritaire SegFormer, ce qui affine les contours ;
- en mode léger (sans PyTorch), une segmentation géométrique simple sert de repli.
"""

from __future__ import annotations

import threading
from functools import lru_cache

import cv2
import numpy as np

from ..settings import ai_setting
from ..vision.colors import rgb_to_lab
from .device import device

GROUPS = {
    "wall": ["wall"],
    "floor": ["floor", "flooring"],
    "ceiling": ["ceiling"],
    "window": ["windowpane", "window", "curtain", "blind"],
    "door": ["door", "double door"],
    "furniture": [
        "bed",
        "cabinet",
        "sofa",
        "table",
        "chair",
        "armchair",
        "desk",
        "wardrobe",
        "chest of drawers",
        "shelf",
        "bookcase",
        "coffee table",
        "television",
        "lamp",
        "cushion",
        "rug",
        "carpet",
        "plant",
        "counter",
        "sink",
        "stove",
        "refrigerator",
        "bathtub",
        "toilet",
        "mirror",
        "painting",
        "ottoman",
        "bench",
        "stool",
        "kitchen island",
    ],
}

_lock = threading.Lock()


@lru_cache
def _segformer():
    from transformers import AutoImageProcessor, SegformerForSemanticSegmentation

    name = ai_setting("SEGFORMER_MODEL")
    proc = AutoImageProcessor.from_pretrained(name)
    model = SegformerForSemanticSegmentation.from_pretrained(name).to(device()).eval()
    id2group = {}
    for idx, label in model.config.id2label.items():
        name = label.lower().strip()
        for group, names in GROUPS.items():
            if any(name == n or name.startswith(n + " ") or name.split(",")[0].strip() == n for n in names):
                id2group[int(idx)] = group
                break
    return proc, model, id2group


@lru_cache
def _sam():
    if not ai_setting("SAM_CHECKPOINT"):
        return None
    try:
        from segment_anything import SamAutomaticMaskGenerator, sam_model_registry

        sam = sam_model_registry[ai_setting("SAM_MODEL_TYPE")](checkpoint=ai_setting("SAM_CHECKPOINT")).to(device())
        return SamAutomaticMaskGenerator(sam, points_per_side=24, pred_iou_thresh=0.86, min_mask_region_area=400)
    except Exception as exc:  # noqa: BLE001
        print(f"[segmentation] SAM indisponible : {exc}")
        return None


def _semantic_groups(rgb: np.ndarray) -> np.ndarray:
    """Carte (H, W) d'indices de groupe : 0=autre, 1..n selon l'ordre de GROUPS."""
    import torch

    proc, model, id2group = _segformer()
    with _lock, torch.no_grad():
        inputs = proc(images=rgb, return_tensors="pt").to(device())
        logits = model(**inputs).logits
        up = torch.nn.functional.interpolate(logits, size=rgb.shape[:2], mode="bilinear", align_corners=False)
        pred = up.argmax(dim=1)[0].cpu().numpy()
    names = list(GROUPS)
    lut = np.zeros(int(pred.max()) + 1, dtype=np.uint8)
    for idx, group in id2group.items():
        if idx < len(lut):
            lut[idx] = names.index(group) + 1
    return lut[pred]


def _refine_with_sam(rgb: np.ndarray, groups: np.ndarray) -> np.ndarray:
    gen = _sam()
    if gen is None:
        return groups
    with _lock:
        masks = gen.generate(rgb)
    refined = groups.copy()
    for m in sorted(masks, key=lambda x: -x["area"]):
        seg = m["segmentation"]
        votes = np.bincount(groups[seg], minlength=len(GROUPS) + 1)
        winner = int(votes.argmax())
        if votes[winner] / max(1, seg.sum()) > 0.6:
            refined[seg] = winner
    return refined


def heuristic_masks(rgb: np.ndarray) -> dict[str, np.ndarray]:
    """Repli sans modèle : sol = bas de l'image proche de la couleur du bas-centre ; murs = haut hors zones très claires."""
    h, w = rgb.shape[:2]
    lab = rgb_to_lab(rgb)
    floor_seed = lab[int(h * 0.9) :, int(w * 0.3) : int(w * 0.7)].reshape(-1, 3).mean(axis=0)
    dist = np.linalg.norm(lab - floor_seed, axis=-1)
    rows = np.arange(h)[:, None].repeat(w, axis=1)
    floor = (rows > h * 0.6) & (dist < 18)
    window = lab[..., 0] > 93
    wall = (rows < h * 0.7) & ~window & ~floor
    kernel = np.ones((5, 5), np.uint8)
    clean = lambda m: cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, kernel) > 0  # noqa: E731
    return {"wall": clean(wall), "floor": clean(floor), "window": clean(window)}


def segment(rgb: np.ndarray) -> tuple[dict[str, np.ndarray], str]:
    if ai_setting("LITE_MODE"):
        return heuristic_masks(rgb), "heuristic"
    try:
        groups = _semantic_groups(rgb)
        method = "segformer"
        if ai_setting("SAM_CHECKPOINT"):
            groups = _refine_with_sam(rgb, groups)
            method = "segformer+sam"
    except Exception as exc:  # noqa: BLE001
        print(f"[segmentation] repli heuristique : {exc}")
        return heuristic_masks(rgb), "heuristic"
    masks = {name: groups == (i + 1) for i, name in enumerate(GROUPS)}
    return {k: v for k, v in masks.items() if v.any()}, method
