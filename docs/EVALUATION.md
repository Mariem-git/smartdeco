# Évaluation de SmartDeco

Ce document décrit comment SmartDeco mesure les indicateurs du cahier des charges (sections 5.7 et 11.2) et comment reproduire les trois axes de recherche (section 12.2). Tous les résultats s'affichent dans **Gestion › Indicateurs**.

## 1. Indicateurs calculés automatiquement

Ils sont calculés à partir des données de la plateforme, sur une période au choix (30, 90 ou 365 jours).

### 5.7 Agent conseiller

| Indicateur | Objectif | Comment il est mesuré |
|---|---|---|
| Projets créés par l'agent sans correction manuelle | ≥ 80 % | Une conversation qui a créé un projet est « corrigée » si le client modifie ensuite lui-même les paramètres du projet (nom, budget, style, pièce…). Les modifications faites par l'agent ne comptent pas. |
| Nombre moyen de questions posées | ≤ 3 | Questions de clarification posées avant la création du projet (messages de l'agent finissant par « ? »), en moyenne. |
| Produits cités qui existent dans le catalogue | 100 % | Produits que le modèle a tenté de citer, comparés à ceux réellement renvoyés par `search_catalog`. Mesure **avant** le contrôle : le contrôle retire de toute façon les produits non vérifiés de l'affichage. |
| Budget respecté dans les recommandations | 100 % | Part des brouillons IA dont le total ne dépasse pas le budget du projet. |
| Satisfaction des clients | ≥ 4 / 5 | Note de 1 à 5 donnée par le client sous la conversation (étoiles). |

### 11.2 Indicateurs de réussite

| Indicateur | Objectif | Comment il est mesuré |
|---|---|---|
| Temps d'un brouillon complet | < 60 s | Durée des tâches `DRAFT` terminées (moyenne et 95e centile). |
| Brouillons notés positivement | ≥ 70 % | Pouces haut / (pouces haut + bas). |
| Précision de la recommandation (top 5) | ≥ 80 % | Précision@5 de CLIP sur le jeu de test annoté (voir axe 2). |
| Projets créés par l'agent sans correction | ≥ 80 % | Identique à 5.7. |
| Propositions acceptées | ≥ 50 % | Propositions d'architecte acceptées / propositions ayant reçu une réponse. |
| Taux d'échec des tâches IA | < 5 % | Tâches en échec définitif (après 2 nouvelles tentatives) / tâches terminées. |

**Échantillon** : chaque ligne affiche le nombre d'observations. En dessous d'une trentaine, le chiffre n'est pas significatif : il faut le préciser dans le rapport.

## 2. Axes de recherche (section 12.2)

### Axe 1 — Fiabilité de l'agent : avec ou sans RAG

**Question** : dans quelle mesure l'agent évite-t-il les produits inventés et respecte-t-il le budget, selon la stratégie de récupération ?

**Protocole** : les 12 scénarios de `eval/scenarios.json` sont rejoués deux fois avec le même modèle :
- **Avec RAG** : l'agent normal, qui cherche dans le catalogue avec `search_catalog`, et dont les citations sont vérifiées.
- **Sans RAG** : l'agent sans outil catalogue, qui recommande de mémoire. Les produits sont extraits de ses réponses (« nom — prix DT ») et comparés au catalogue : un produit compte comme existant seulement si le nom **et** le prix correspondent.

**Mesures** : taux de produits existants, taux de scénarios où le budget est respecté, taux de projets créés, questions moyennes.

**Lancement** (clé de modèle de langage requise, au moins 72 appels au modèle : 12 scénarios × 3 messages × 2 modes) :
```bash
docker compose exec web python manage.py eval_agent            # les deux modes
docker compose exec web python manage.py eval_agent rag        # un seul mode
```
Le script crée un utilisateur d'évaluation, rejoue les scénarios, puis efface ses conversations et ses projets. Le mode « sans RAG » n'est activé que pendant la commande, jamais en production. Le modèle utilisé est enregistré avec les résultats.

### Axe 2 — Appariement style / produit : CLIP ou DINOv2

**Question** : quelle représentation retrouve le mieux un produit adapté à un style donné ?

**Jeu de test** : les produits du catalogue qui ont une photo et au moins une étiquette de style (vérité terrain), plus une image d'exemple par style (champ « Example image » du style dans `/django-admin/` › Styles). Pour des résultats fiables, il faut **au moins 30 produits par style** et des photos sur fond neutre.

**Protocole** : pour chaque style, les produits sont classés par similarité avec l'image d'exemple :
- CLIP image → image ;
- CLIP texte → image, avec la requête « a <style> style interior furniture » ;
- DINOv2 image → image.

Un produit est pertinent s'il porte l'étiquette du style.

**Mesures** : précision@5, précision@10, mAP.

**Lancement** (modèles complets : `AI_BUILD=full` et `AI_LITE_MODE=false` dans `.env`, puis `docker compose up -d --build`) :
```bash
docker compose exec web python manage.py export_eval_dataset
docker compose exec web python manage.py eval_retrieval
```

### Axe 3 — Valeur de l'humain dans la boucle

**Question** : un brouillon IA validé par un architecte est-il préféré à un brouillon IA seul ?

**Mesures** (calculées automatiquement, sans script) : comparaison des projets « IA seule » et « avec architecte » sur le taux d'acceptation et les pouces positifs, plus le temps de révision moyen de l'architecte (de l'ouverture de la révision à l'envoi).

**Conseil pour le rapport** : faire tester la plateforme par au moins 10 à 15 personnes, en répartissant les projets entre les deux modes, puis présenter les deux colonnes côte à côte avec la taille d'échantillon.

## 3. Tests automatiques

```bash
docker compose exec web pytest     # ou simplement : pytest
```
Les tests couvrent les règles métier (budget, contrôle, statuts), les citations et l'extraction « sans RAG », les indicateurs,
la vision (couleurs, palette, recoloration), précision@k et mAP, ainsi que des parcours complets via l'API (client → brouillon →
architecte → acceptation → liste d'achat → PDF → partage), la matrice des droits, l'agent (confirmation, citations, mode visiteur,
correction) et l'affichage des pages en français, arabe et anglais.

**Important pour le rapport** : n'utilisez que des résultats obtenus avec un vrai modèle de langage et de vrais utilisateurs.
