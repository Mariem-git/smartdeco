# Lancer SmartDeco dans GitHub Codespaces (sans rien installer sur le PC)

1. Sur la page du dépôt : bouton vert **Code** → onglet **Codespaces** → **Create codespace on main**
   (si un Codespace existe déjà : l'ouvrir, puis dans le terminal `git pull`).
2. Dans le terminal du Codespace :
   ```bash
   cp .env.example .env
   ```
3. Ouvrir `.env` et remplir au minimum :
   - `SECRET_KEY` : une longue phrase au hasard ;
   - `LLM_API_KEY` : la clé du modèle de langage (ex. Groq, gratuit : https://console.groq.com), nécessaire pour l'assistant.
   Les lignes `ALLOWED_HOSTS` et `CSRF_TRUSTED_ORIGINS` sont déjà prêtes pour Codespaces.
4. Lancer (la première construction prend quelques minutes) :
   ```bash
   docker compose up -d --build
   docker compose exec web python manage.py seed
   ```
5. Onglet **Ports** → ligne **8000** → icône globe : le site s'ouvre.

Comptes de démonstration : `client@smartdeco.tn`, `architecte@smartdeco.tn`, `admin@smartdeco.tn` (mot de passe `SmartDeco2026`).

Commandes utiles :
```bash
docker compose ps                         # état des services (db, redis, web, worker, beat)
docker compose logs -f web worker         # journaux (les e-mails s'y affichent en mode console)
docker compose exec web pytest            # tests automatiques
docker compose down                       # arrêt (les données sont conservées)
```

Après une mise à jour du code (`git pull`) : `docker compose up -d --build`.

Pensez à **arrêter le Codespace** (github.com/codespaces → … → Stop) quand vous ne travaillez pas, pour garder les heures gratuites.
