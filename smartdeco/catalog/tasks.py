from celery import shared_task

from .models import Product
from .services import safe_embed


@shared_task
def embed_missing(limit: int = 200) -> int:
    """Calcule les embeddings des produits qui n'en ont pas encore (ex. service IA indisponible à l'import)."""
    products = list(Product.objects.select_related("category").filter(embedding__isnull=True)[:limit])
    for p in products:
        safe_embed(p)
    return len(products)
