"""python manage.py seed — comptes de démonstration, styles, catégories et catalogue (avec embeddings)."""

import random
import re
import unicodedata

from django.core.management.base import BaseCommand
from django.db import transaction

from smartdeco.accounts.models import ArchitectProfile, User
from smartdeco.catalog.models import Category, Product, Style
from smartdeco.catalog.services import safe_embed
from smartdeco.core.demo_data import CATEGORIES, PRODUCTS, STYLES

PASSWORD = "SmartDeco2026"


def slug(s: str) -> str:
    s = unicodedata.normalize("NFD", s.lower())
    return re.sub(r"[^a-z0-9]+", "-", "".join(c for c in s if unicodedata.category(c) != "Mn")).strip("-")


class Command(BaseCommand):
    help = "Crée les données de démonstration (idempotent)."

    def handle(self, *args, **opts):
        rng = random.Random(42)
        with transaction.atomic():
            accounts = [
                ("admin@smartdeco.tn", {"name": "Admin SmartDeco", "role": "ADMIN", "is_staff": True, "is_superuser": True}),
                ("architecte@smartdeco.tn", {"name": "Sarra Ben Ali", "role": "ARCHITECT", "city": "Tunis"}),
                (
                    "client@smartdeco.tn",
                    {
                        "name": "Youssef Trabelsi",
                        "role": "CLIENT",
                        "city": "Sousse",
                        "preferred_styles": ["chaleureux"],
                        "average_budget": 2000,
                        "favorite_colors": ["#D9C7A7"],
                        "photo_consent": True,
                    },
                ),
            ]
            for email, fields in accounts:
                user, _ = User.objects.update_or_create(email=email, defaults={**fields, "status": "ACTIVE"})
                user.set_password(PASSWORD)
                user.save()
            arch = User.objects.get(email="architecte@smartdeco.tn")
            ArchitectProfile.objects.update_or_create(
                user=arch,
                defaults={
                    "bio": "Architecte d'intérieur, 8 ans d'expérience en résidentiel.",
                    "specialties": ["salon", "chambre", "chaleureux", "tunisien"],
                    "city": "Tunis",
                    "validated": True,
                    "active": True,
                    "available": True,
                },
            )

            styles = {}
            for name, keywords, palette in STYLES:
                styles[name], _ = Style.objects.update_or_create(name=name, defaults={"keywords": keywords, "palette": palette})
            cats = {name: Category.objects.get_or_create(name=name)[0] for name in CATEGORIES}

            created = []
            for name, cat, price, w, d, h, material, color, hex_, st in PRODUCTS:
                if Product.objects.filter(name=name).exists():
                    continue
                p = Product.objects.create(
                    name=name,
                    price=price,
                    width_cm=w,
                    depth_cm=d,
                    height_cm=h,
                    material=material,
                    color=color,
                    color_hex=hex_,
                    stock=10 + rng.randrange(30),
                    supplier="Démo Mobilier",
                    buy_url=f"https://example.com/produits/{slug(name)}",
                    description=f"{name} en {material}, coloris {color}.",
                    category=cats[cat],
                )
                p.styles.set([styles[s] for s in st if s in styles])
                created.append(p)
        for p in Product.objects.select_related("category").filter(embedding__isnull=True):
            safe_embed(p)
        self.stdout.write(
            self.style.SUCCESS(
                f"Données prêtes : {Product.objects.count()} produits ({len(created)} ajoutés), {len(CATEGORIES)} catégories, {len(STYLES)} styles."
            )
        )
        self.stdout.write(f"Comptes (mot de passe {PASSWORD}) : admin@smartdeco.tn, architecte@smartdeco.tn, client@smartdeco.tn")
