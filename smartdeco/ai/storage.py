"""Lecture / écriture des images dans le stockage Django (disque local ou S3)."""

from __future__ import annotations

import io

import numpy as np
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils.translation import gettext as _
from PIL import Image, ImageOps

MAX_SIDE = 1536
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP", "MPO", "HEIF"}
MAX_UPLOAD_BYTES = 12 * 1024 * 1024


def read_bytes(key: str) -> bytes:
    with default_storage.open(key, "rb") as f:
        return f.read()


def write_bytes(key: str, data: bytes) -> str:
    if default_storage.exists(key):
        default_storage.delete(key)
    return default_storage.save(key, ContentFile(data))


def load_rgb(key: str) -> np.ndarray:
    return np.array(Image.open(io.BytesIO(read_bytes(key))).convert("RGB"))


def save_rgb(key: str, rgb: np.ndarray, quality: int = 88) -> str:
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="WEBP", quality=quality)
    return write_bytes(key, buf.getvalue())


def save_mask(key: str, mask: np.ndarray) -> str:
    buf = io.BytesIO()
    Image.fromarray((mask > 0).astype(np.uint8) * 255).save(buf, format="PNG")
    return write_bytes(key, buf.getvalue())


def load_mask(key: str) -> np.ndarray:
    return np.array(Image.open(io.BytesIO(read_bytes(key))).convert("L")) > 127


def normalize_upload(data: bytes) -> tuple[bytes, int, int]:
    """
    Valide la photo (type, taille), la redresse, la réduit à 1536 px au maximum
    et la convertit en WebP avant stockage (pipeline, étape 1).
    """
    from smartdeco.core.errors import BadRequest

    if len(data) > MAX_UPLOAD_BYTES:
        raise BadRequest(_("Image trop lourde (12 Mo maximum)"))
    try:
        im = Image.open(io.BytesIO(data))
        if im.format not in ALLOWED_FORMATS:
            raise BadRequest(_("Format d'image non pris en charge (JPEG, PNG, WebP)"))
        im = ImageOps.exif_transpose(im).convert("RGB")
    except BadRequest:
        raise
    except Exception as exc:  # noqa: BLE001
        raise BadRequest(_("Fichier image illisible")) from exc
    im.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    im.save(buf, format="WEBP", quality=85)
    return buf.getvalue(), im.width, im.height
