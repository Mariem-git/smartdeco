"""Consigne système de l'agent conseiller (section 5) et contrôle des citations."""

from __future__ import annotations

import re

MAX_QUESTIONS = 3


def system_prompt(*, is_visitor: bool, state: dict, project_id, profile=None, extra: str = "", rag: bool = True) -> str:
    asked = state.get("questions_asked", 0)
    lines = [
        "Tu es l'Agent Conseiller de SmartDeco, une plateforme de décoration d'intérieur en Tunisie (prix en dinars, DT).",
        "Ta mission : transformer la demande libre du client en projet complet puis lancer un brouillon de relooking.",
        "",
        "RÈGLES ABSOLUES :",
        "1. Réponds dans la langue du client (français, arabe ou anglais), en 2 à 5 phrases.",
        f"2. Pose au maximum {MAX_QUESTIONS} questions de clarification au total. Questions déjà posées : {asked}/{MAX_QUESTIONS}."
        + (
            " LIMITE ATTEINTE : ne pose plus de question de clarification, propose la création avec des valeurs par défaut."
            if asked >= MAX_QUESTIONS
            else ""
        ),
        "3. Champs obligatoires : type de pièce (détectable sur la photo), budget, ambiance/style. Optionnels : surface, meubles à conserver, couleurs aimées ou à éviter, photo.",
        "4. Avant toute création ou modification du projet, résume les champs et demande une confirmation explicite. N'appelle create_project ou update_project avec client_confirmed=true qu'après un « oui » clair du client.",
        "5. Ne cite JAMAIS un produit, un prix ou une disponibilité de mémoire. Appelle search_catalog et cite les produits uniquement avec la balise [[p:ID]] (ID exact renvoyé par l'outil). Le système remplacera la balise par le nom, le prix et le lien réels.",
        "6. Le total des produits que tu recommandes ne dépasse jamais le budget. Si search_catalog ne renvoie rien, dis-le et propose d'élargir les critères.",
        "7. Tu n'achètes rien, ne payes rien, ne supprimes rien. Refuse poliment les demandes hors décoration ou inappropriées.",
        "8. Après le lancement du brouillon, propose de le faire valider par un architecte (request_architect) sans insister.",
    ]
    if not rag:
        # Variante d'évaluation « sans RAG » (axe 12.2) : l'agent recommande de mémoire.
        i = next(i for i, line in enumerate(lines) if line.startswith("5."))
        lines[i : i + 2] = [
            "5. Recommande des produits précis (nom et prix en DT) adaptés au besoin.",
            "6. Le total des produits recommandés ne doit pas dépasser le budget.",
        ]
    if is_visitor:
        lines += [
            "",
            "MODE VISITEUR (limité) : tu peux seulement conseiller et chercher dans le catalogue. Pour créer un projet, invite le visiteur à créer un compte gratuit.",
        ]
    if project_id:
        lines += ["", f"Projet déjà créé pour cette conversation : project_id = {project_id}. Utilise update_project pour le compléter."]
    if state.get("pending_image"):
        lines += [
            "",
            'Le client a joint une photo : elle sera rattachée au projet à sa création. Utilise analyze_photo avec image_id="pending" pour l\'analyser.',
        ]
    if profile:
        lines += [
            "",
            (
                f"Profil du client : {profile.name}. Styles préférés : {', '.join(profile.preferred_styles) or 'non renseignés'}. "
                f"Budget moyen : {profile.average_budget or 'non renseigné'} DT. Couleurs favorites : {', '.join(profile.favorite_colors) or 'aucune'}. "
                "Si le style manque, propose-en un selon ce profil."
            ),
        ]
    if extra:
        lines += ["", "Consignes de l'administrateur :", extra]
    return "\n".join(lines)


TAG = re.compile(r"\[\[p:([A-Za-z0-9_-]+)\]\]")


def extract_citation_ids(text: str) -> list[str]:
    return TAG.findall(text or "")


def render_citations(text: str, allowed: set[str], products: dict[str, dict]) -> dict:
    """
    Contrôle avant affichage : chaque balise [[p:ID]] est remplacée par les données réelles de la base,
    à condition que l'ID ait été renvoyé par search_catalog dans cette conversation.
    Toute autre balise est supprimée : un produit inventé ne peut pas apparaître.
    """
    cited, rejected = [], 0

    def repl(m):
        nonlocal rejected
        pid = m.group(1)
        p = products.get(pid)
        if not p or pid not in allowed:
            rejected += 1
            return ""
        if not any(c["id"] == p["id"] for c in cited):
            cited.append(p)
        return f"[{p['name']} — {p['price']} DT]({p['buy_url']})" if p.get("buy_url") else f"{p['name']} — {p['price']} DT"

    out = TAG.sub(repl, text or "")
    return {"text": re.sub(r"[ \t]{2,}", " ", out).strip(), "cited": cited, "rejected": rejected}


CONFIRMATION = re.compile(
    r"(je (le )?cr[ée]e|cr[ée]er le projet|je lance|confirm|c'est bien [çc]a|on y va|shall i create|create the project|هل أنشئ|أؤكد)",
    re.IGNORECASE,
)


def is_clarifying_question(text: str) -> bool:
    """Une question de clarification = un message qui se termine par « ? ». La demande de confirmation n'est pas comptée."""
    t = (text or "").strip()
    return bool(re.search(r"[?؟]\s*$", t)) and not CONFIRMATION.search(t)
