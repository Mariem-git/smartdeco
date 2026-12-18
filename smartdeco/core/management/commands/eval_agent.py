"""
Axe de recherche 1 (section 12.2) : fiabilité de l'agent selon la stratégie de récupération.

Rejoue les mêmes scénarios (eval/scenarios.json) deux fois :
  - « rag »      : agent normal (search_catalog + contrôle des citations) ;
  - « sans_rag » : agent sans outil catalogue, qui recommande de mémoire.
Mesures : produits cités qui existent (nom + prix exacts), budget respecté, projets créés, questions posées.
Résultat : eval/agent.json (Admin › Indicateurs) et tableau Markdown.

    python manage.py eval_agent [rag|sans_rag]      (clé de modèle de langage requise)
"""

import json
from datetime import UTC, datetime
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.core.management.base import BaseCommand

from smartdeco.accounts.models import User
from smartdeco.agent import services as agent
from smartdeco.agent.models import Conversation
from smartdeco.ai.storage import write_bytes
from smartdeco.catalog.models import Product
from smartdeco.core.domain import extract_mentions, mean, ratio, score_mentions
from smartdeco.core.runtime import get_ai_settings

EVAL_EMAIL = "eval-agent@smartdeco.local"


def cleanup(user):
    Conversation.objects.filter(user=user).delete()
    user.projects.all().delete()
    try:  # quotas du jour remis à zéro pour l'utilisateur d'évaluation uniquement
        cache.delete_pattern(f"*quota:*:{user.id}:*")
    except AttributeError:
        import datetime as dt

        for scope in ("agent", "draft"):
            cache.delete(f"quota:{scope}:{user.id}:{dt.date.today().isoformat()}")


class Command(BaseCommand):
    help = "Compare l'agent avec et sans RAG sur des scénarios fixes."

    def add_arguments(self, parser):
        parser.add_argument("mode", nargs="?", choices=["rag", "sans_rag"])
        parser.add_argument("--scenarios", default=str(Path(settings.BASE_DIR) / "eval" / "scenarios.json"))

    def run_mode(self, mode, scenarios):
        settings.AI["AGENT_RAG"] = mode == "rag"
        user, _ = User.objects.update_or_create(
            email=EVAL_EMAIL, defaults={"name": "Évaluation agent", "role": "CLIENT", "status": "ACTIVE"}
        )
        cleanup(user)
        catalog = list(Product.objects.filter(active=True).values("id", "name", "price"))
        results = []
        for sc in scenarios:
            conv = agent.open_conversation(user, None)
            replies = []
            for turn in sc["turns"]:
                try:
                    replies.append(agent.send_message(user, None, conv.id, turn)["message"]["content"])
                except Exception as exc:  # noqa: BLE001
                    replies.append(f"[erreur] {getattr(exc, 'message', exc)}")
            conv.refresh_from_db()
            state = conv.state or {}
            msgs = list(conv.messages.filter(role="AGENT").exclude(content="").values_list("tool_call", flat=True))
            if mode == "rag":
                # Ce que le modèle a tenté de citer, avant le contrôle qui retire les produits non vérifiés.
                seen = {p["id"]: p["price"] for tc in msgs for p in (tc or {}).get("cited", [])}
                rejected = sum((tc or {}).get("rejected_citations", 0) for tc in msgs)
                mentioned, existing, total = len(seen) + rejected, len(seen), sum(seen.values())
            else:
                s = score_mentions([m for r in replies for m in extract_mentions(r)], catalog, sc["budget"])
                mentioned, existing, total = s["mentioned"], s["existing"], s["total"]
            results.append(
                {
                    "id": sc["id"],
                    "project_created": bool(conv.project_id),
                    "questions": state.get("questions_asked", 0),
                    "mentioned": mentioned,
                    "existing": existing,
                    "within_budget": None if mentioned == 0 else total <= sc["budget"],
                }
            )
            self.stdout.write(
                f"[{mode}] {sc['id']} : projet={'oui' if conv.project_id else 'non'} cités={mentioned} existants={existing} total={total}/{sc['budget']} DT"
            )
        cleanup(user)
        with_products = [r for r in results if r["mentioned"] > 0]
        return {
            "mode": mode,
            "existing_products_rate": ratio(sum(r["existing"] for r in results), sum(r["mentioned"] for r in results)),
            "budget_respected_rate": ratio(sum(1 for r in with_products if r["within_budget"]), len(with_products)),
            "project_created_rate": ratio(sum(1 for r in results if r["project_created"]), len(results)),
            "avg_questions": mean(r["questions"] for r in results),
            "details": results,
        }

    def handle(self, *args, **opts):
        scenarios = json.loads(Path(opts["scenarios"]).read_text(encoding="utf-8"))
        initial = settings.AI["AGENT_RAG"]
        try:
            runs = [self.run_mode(m, scenarios) for m in ("rag", "sans_rag") if not opts["mode"] or opts["mode"] == m]
        finally:
            settings.AI["AGENT_RAG"] = initial
        report = {"date": datetime.now(UTC).isoformat(), "model": get_ai_settings()["llm_model"], "scenarios": len(scenarios), "runs": runs}
        write_bytes("eval/agent.json", json.dumps(report, ensure_ascii=False, indent=2).encode())
        self.stdout.write(
            "\n| Mode | Produits cités existants | Budget respecté | Projets créés | Questions (moy.) |\n|---|---|---|---|---|"
        )
        for r in runs:
            self.stdout.write(
                f"| {'Avec RAG' if r['mode'] == 'rag' else 'Sans RAG'} | {r['existing_products_rate'] or '—'} % | {r['budget_respected_rate'] or '—'} % | "
                f"{r['project_created_rate'] or '—'} % | {r['avg_questions'] or '—'} |"
            )
