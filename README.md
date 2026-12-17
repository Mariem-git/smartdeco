# SmartDeco — décoration d'intérieur assistée par IA (Django)

**Fondatrice : Mariem Louati**

Projet universitaire. Le client photographie sa pièce, indique un budget en dinars et un style. SmartDeco analyse la photo, propose une palette, recolore les murs et le sol, sélectionne de **vrais produits du catalogue sans dépasser le budget**, puis un architecte d'intérieur peut valider et ajuster la proposition. Un agent conseiller en conversation crée le projet avec le client.

## Technologies

| Partie | Choix |
|---|---|
| Site (pages) | Django 5.1, gabarits Django, CSS et JavaScript simples (sans compilation) |
| API REST | Django REST Framework, jetons JWT (simplejwt) ou session |
| Base de données | PostgreSQL 16 + **pgvector** (recherche sémantique des produits) |
| Tâches lourdes | Celery + Redis (brouillon IA, rendu, embeddings) ; Celery Beat (corbeille de 30 jours) |
| IA intégrée | `smartdeco/ai` : K-means en Lab (couleurs), SegFormer ADE20K + SAM (murs/sol), recoloration en Lab, CLIP (style, pièce, produits), DINOv2 (évaluation) |
| Agent conseiller | Modèle de langage compatible OpenAI (Groq, OpenAI, Mistral, Ollama…) avec appels d'outils et RAG strict |
| PDF | ReportLab (moodboard) |
| Langues | Français, arabe (de droite à gauche) et anglais |

Mode **léger** (`AI_LITE_MODE=true`, par défaut) : aucune dépendance PyTorch, démarrage rapide ; la segmentation et la classification utilisent des heuristiques. Mode **complet** : `AI_LITE_MODE=false` et image construite avec `AI_BUILD=full`.

## Lancer le projet

### Avec Docker (PC ou GitHub Codespaces)

```bash
cp .env.example .env          # puis renseigner SECRET_KEY et LLM_API_KEY
docker compose up -d --build
docker compose exec web python manage.py seed
```

Le site est sur **http://localhost:8000** (dans Codespaces : onglet **Ports** → ligne 8000 → globe). Voir [docs/CODESPACES.md](docs/CODESPACES.md).

### Sans Docker

Prérequis : Python 3.12, PostgreSQL 16 avec l'extension pgvector, Redis.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py compilemessages -i staticfiles
python manage.py seed
python manage.py runserver                 # terminal 1
celery -A config worker -l info            # terminal 2
celery -A config beat -l info              # terminal 3 (optionnel)
```

### Comptes de démonstration

Mot de passe commun : `SmartDeco2026`

| Rôle | E-mail |
|---|---|
| Client | client@smartdeco.tn |
| Architecte | architecte@smartdeco.tn |
| Administrateur | admin@smartdeco.tn (accès aussi à `/django-admin/`) |

## Organisation du code

```
config/                 réglages Django, URL, Celery, URL de l'API
smartdeco/
  accounts/             comptes (table users, architect_profiles), inscription, Google, profil
  catalog/              styles, catégories, produits (+ embedding pgvector), recherche, recommandation, import CSV
  projects/             projets, images, tâches IA, pipeline du brouillon (Celery), liste d'achat
  proposals/            propositions versionnées, lignes, commentaires, liste d'achat ; espace architecte
  agent/                agent conseiller : consigne, outils, contrôle des citations, conversations
  ai/                   modules IA intégrés (vision, modèles, client du modèle de langage, évaluation)
  dashboard/            tableau de bord admin, indicateurs, export PDF, partage
  core/                 règles métier pures, droits, quotas, API REST, commandes (seed, eval_*)
templates/ static/      pages et styles
locale/                 traductions arabe et anglaise
tests/                  tests automatiques (pytest)
eval/scenarios.json     scénarios d'évaluation de l'agent
```

Les **15 tables** : `users`, `architect_profiles`, `projects`, `images`, `styles`, `categories`, `products`, `product_styles`, `proposals`, `proposal_items`, `proposal_comments`, `shopping_items`, `conversations`, `messages`, `generation_jobs`.

## Pages

| Adresse | Rôle | Contenu |
|---|---|---|
| `/` | tous | accueil |
| `/catalogue/` | tous | catalogue filtrable, recherche sémantique, ajout à un projet |
| `/assistant/` | client, visiteur | agent conseiller (historique, photo, correction, note) |
| `/projets/`, `/projets/nouveau/`, `/projets/<id>/` | client | projets, avant/après, recoloration, brouillon IA, réponse à l'architecte, liste d'achat, PDF, partage |
| `/architecte/` | architecte | dossiers à traiter, révision (palette, produits, quantités, notes), contrôle automatique, envoi |
| `/gestion/` | admin | tableau de bord, catalogue + CSV, comptes, architectes, indicateurs, paramètres IA |
| `/partage/<jeton>/` | public | projet partagé (lien signé, expiration possible) |

## API REST (section 9)

Préfixe `/api/`. Authentification : `POST /api/auth/login` renvoie `access` et `refresh` ; ajouter l'en-tête `Authorization: Bearer <access>`.

| Méthode | Route | Rôle |
|---|---|---|
| POST | `auth/register`, `auth/login`, `auth/refresh`, `auth/forgot-password`, `auth/reset-password`, `auth/verify-email` | comptes |
| GET | `auth/me` ; GET/PATCH/DELETE `users/<id>` | profil, droit à l'effacement |
| GET | `products` (filtres : `q`, `category`, `style`, `color`, `material`, `min_price`, `max_price`, `max_width`, `max_depth`, `in_stock`) | catalogue |
| POST/PATCH/DELETE | `products`, `products/<id>`, `products/import`, `taxonomy/<categories\|styles>` | admin |
| GET/POST | `projects` ; GET/PATCH/DELETE `projects/<id>` | projets (corbeille, restauration, archivage) |
| POST | `projects/<id>/images`, `/draft`, `/render`, `/duplicate`, `/request-architect`, `/share` | actions |
| GET | `projects/<id>/export` | moodboard PDF |
| GET/POST/DELETE | `projects/<id>/shopping-list[/<produit>]` | liste d'achat et alternatives |
| POST | `images/<id>/recolor`, `images/<id>/feedback` | recoloration, avis |
| GET | `jobs/<id>` | progression d'une tâche IA |
| GET | `architects`, `architect/projects` | architectes |
| GET/PATCH/DELETE | `proposals/<id>` ; POST `/send`, `/respond`, `/comments` | propositions |
| GET/POST | `agent/conversations` ; GET/DELETE `agent/conversations/<id>` ; POST `/messages`, `/messages/<id>/correct`, `/rating` | agent |
| GET/PATCH | `admin/stats`, `admin/indicators`, `admin/users[/<id>]`, `admin/architects[/<id>]`, `admin/settings`, `admin/jobs` | administration |

## Règles garanties par le code

- Le total des produits proposés par l'IA **ne dépasse jamais le budget** (un produit par catégorie, par pertinence).
- Contrôle automatique avant envoi par l'architecte : budget, taille des meubles par rapport à la pièce, encombrement du sol.
- L'agent ne peut citer que des produits renvoyés par `search_catalog` dans la conversation ; les prix et liens affichés viennent de la base. Il demande une confirmation avant de créer ou modifier un projet et pose au plus 3 questions.
- Matrice des droits : client (ses projets), architecte (projets assignés, lecture), admin (lecture seule sur les projets).
- Photos privées (servies après contrôle d'accès), consentement obligatoire, suppression du compte et des données.
- Quotas journaliers (brouillons, messages à l'agent, visiteurs), limitation des tentatives de connexion, en-têtes de sécurité (CSP).

## Tests et évaluation

```bash
pytest                                     # 50+ tests : règles métier, API, droits, agent, pages en 3 langues
python manage.py eval_agent                # axe 1 : agent avec / sans RAG (clé LLM requise)
python manage.py export_eval_dataset       # axe 2 : jeu de test
python manage.py eval_retrieval            # axe 2 : CLIP comparé à DINOv2 (AI_LITE_MODE=false)
```

Les indicateurs des sections 5.7, 11.2 et 12.2 sont affichés dans **Gestion › Indicateurs**. Détails : [docs/EVALUATION.md](docs/EVALUATION.md).

## Mise en ligne

Voir [docs/DEPLOIEMENT-EN-LIGNE.md](docs/DEPLOIEMENT-EN-LIGNE.md).
