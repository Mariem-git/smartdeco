"""
Axe de recherche 2 (section 12.2) : quelle représentation retrouve le mieux un produit adapté à un style ?

Pour chaque style, une image d'exemple sert de requête (et, pour CLIP, le texte « a <style> style interior ») ;
les produits sont classés par similarité cosinus ; un produit est pertinent s'il porte l'étiquette du style.
Mesures : précision@5, précision@10, mAP. Résultat : eval/retrieval.json (Admin › Indicateurs).

Nécessite les vrais modèles : AI_LITE_MODE=false et PyTorch installé (requirements-ai.txt).
    python manage.py export_eval_dataset
    python manage.py eval_retrieval [--dataset fichier.csv --queries fichier.csv] [--models clip,dino,clip-text]
"""

import csv
import io
import json
from datetime import UTC, datetime

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from smartdeco.ai.evaluation import evaluate
from smartdeco.ai.storage import read_bytes, write_bytes


def read_csv(path, key):
    raw = open(path, encoding="utf-8").read() if path else read_bytes(key).decode("utf-8")
    return list(csv.DictReader(io.StringIO(raw)))


class Command(BaseCommand):
    help = "Compare CLIP et DINOv2 pour la recommandation par style."

    def add_arguments(self, parser):
        parser.add_argument("--dataset")
        parser.add_argument("--queries")
        parser.add_argument("--models", default="clip,dino,clip-text")

    def handle(self, *args, **opts):
        if settings.AI["LITE_MODE"]:
            raise CommandError("Mode léger actif : relancez avec AI_LITE_MODE=false (PyTorch et modèles requis).")
        from smartdeco.ai.models import clip

        models = opts["models"].split(",")
        rows, queries = read_csv(opts["dataset"], "eval/dataset.csv"), read_csv(opts["queries"], "eval/queries.csv")
        ids, images, labels = [], [], {}
        for r in rows:
            img = clip.fetch_image(r["image_url"])
            if img is None:
                self.stdout.write(f"image ignorée (inaccessible) : {r['image_url']}")
                continue
            ids.append(r["product_id"])
            images.append(img)
            labels[r["product_id"]] = {s.strip().lower() for s in r["styles"].split(";") if s.strip()}
        q_imgs = {q["style"].lower(): clip.fetch_image(q["query_image_url"]) for q in queries}
        q_imgs = {k: v for k, v in q_imgs.items() if v is not None}
        self.stdout.write(f"{len(ids)} produits, {len(q_imgs)} requêtes image")

        results = []
        if "clip" in models or "clip-text" in models:
            items = clip.embed_images(images)
            if "clip" in models:
                results.append(
                    evaluate(
                        "CLIP ViT-B/32 (image → image)",
                        dict(zip(q_imgs, clip.embed_images(list(q_imgs.values())), strict=True)),
                        items,
                        ids,
                        labels,
                    )
                )
            if "clip-text" in models:
                styles = sorted({s for ls in labels.values() for s in ls})
                tv = dict(zip(styles, clip.embed_texts([f"a {s} style interior furniture" for s in styles]), strict=True))
                results.append(evaluate("CLIP ViT-B/32 (texte → image)", tv, items, ids, labels))
        if "dino" in models:
            from smartdeco.ai.models import dino

            items = dino.embed_images(images)
            results.append(
                evaluate(
                    "DINOv2 small (image → image)",
                    dict(zip(q_imgs, dino.embed_images(list(q_imgs.values())), strict=True)),
                    items,
                    ids,
                    labels,
                )
            )

        report = {"date": datetime.now(UTC).isoformat(), "dataset": {"products": len(ids), "queries": len(q_imgs)}, "models": results}
        write_bytes("eval/retrieval.json", json.dumps(report, ensure_ascii=False, indent=2).encode())
        self.stdout.write("\n| Modèle | P@5 | P@10 | mAP | Requêtes |\n|---|---|---|---|---|")
        for r in results:
            self.stdout.write(
                f"| {r['model']} | {r['precision_at_5']:.2f} | {r['precision_at_10']:.2f} | {r['map']:.2f} | {r['queries']} |"
            )
