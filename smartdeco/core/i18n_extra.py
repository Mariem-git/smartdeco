"""Textes affichés dynamiquement (statuts, indicateurs) : déclarés ici pour être extraits dans les fichiers de traduction."""

from django.utils.translation import gettext_noop

STRINGS = [
    # statuts de projet
    gettext_noop("Brouillon en cours"),
    gettext_noop("Prêt"),
    gettext_noop("En révision"),
    gettext_noop("Proposition reçue"),
    gettext_noop("Acceptée"),
    gettext_noop("Refusée"),
    gettext_noop("Archivé"),
    # statuts de proposition
    gettext_noop("Brouillon IA"),
    gettext_noop("En cours de révision"),
    gettext_noop("Envoyée"),
    gettext_noop("Modification demandée"),
    # rôles et statuts de compte
    gettext_noop("Client"),
    gettext_noop("Architecte"),
    gettext_noop("Admin"),
    gettext_noop("Email non vérifié"),
    gettext_noop("Actif"),
    gettext_noop("Suspendu"),
    # types d'image
    gettext_noop("Photo"),
    gettext_noop("Version recolorée"),
    gettext_noop("Rendu complet"),
    # indicateurs (5.7 et 11.2)
    gettext_noop("Projets créés par l'agent sans correction manuelle"),
    gettext_noop("Nombre moyen de questions posées"),
    gettext_noop("Produits cités qui existent dans le catalogue (avant contrôle)"),
    gettext_noop("Budget respecté dans les recommandations"),
    gettext_noop("Satisfaction des clients sur la conversation"),
    gettext_noop("Temps d'un brouillon complet (95e centile)"),
    gettext_noop("Temps moyen d'un brouillon"),
    gettext_noop("Brouillons notés positivement"),
    gettext_noop("Précision de la recommandation (top 5 pertinent)"),
    gettext_noop("Projets créés par l'agent sans correction"),
    gettext_noop("Propositions acceptées par les clients"),
    gettext_noop("Taux d'échec des tâches IA"),
    gettext_noop("conversations"),
    gettext_noop("messages de l'agent"),
    gettext_noop("brouillons IA"),
    gettext_noop("notes des clients"),
    gettext_noop("tâches de génération"),
    gettext_noop("pouces des clients"),
    gettext_noop("réponses des clients"),
    gettext_noop("commande eval_retrieval non lancée"),
]
