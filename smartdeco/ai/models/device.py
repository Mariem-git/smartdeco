from functools import lru_cache

from ..settings import ai_setting


@lru_cache
def device() -> str:
    pref = ai_setting("DEVICE")
    if pref != "auto":
        return pref
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except ImportError:
        return "cpu"
