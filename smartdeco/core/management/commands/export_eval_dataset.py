"""
Axe de recherche 2 : exporte le jeu de test annoté (CLIP comparé à DINOv2).
  eval/dataset.csv : product_id, image_url, styles (étiquettes de style = vérité terrain)
  eval/queries.csv : style, query_image_url (image d'exemple de chaque style)
"""

import csv
import io

from django.core.management.base import BaseCommand

from smartdeco.ai.storage import write_bytes
from smartdeco.catalog.models import Product, Style


def to_csv(rows):
    buf = io.StringIO()
    csv.writer(buf, quoting=csv.QUOTE_ALL).writerows(rows)
    return buf.getvalue().encode()


class Command(BaseCommand):
    help = "Exporte eval/dataset.csv et eval/queries.csv dans le stockage."

    def handle(self, *args, **opts):
        products = [p for p in Product.objects.filter(active=True).prefetch_related("styles") if p.images and p.styles.exists()]
        styles = list(Style.objects.exclude(example_image=""))
        write_bytes(
            "eval/dataset.csv",
            to_csv(
                [["product_id", "image_url", "styles"]] + [[p.id, p.images[0], ";".join(s.name for s in p.styles.all())] for p in products]
            ),
        )
        write_bytes("eval/queries.csv", to_csv([["style", "query_image_url"]] + [[s.name, s.example_image] for s in styles]))
        self.stdout.write(f"Jeu de test exporté : {len(products)} produits avec photo et style, {len(styles)} styles avec image d'exemple.")
        if len(products) < 30 or len(styles) < 3:
            self.stdout.write(
                self.style.WARNING(
                    "Attention : jeu trop petit pour des résultats fiables (voir docs/EVALUATION.md : au moins 30 produits par style)."
                )
            )
