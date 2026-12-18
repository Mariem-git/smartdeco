# Mettre SmartDeco en ligne

## Option 1 : un serveur (VPS) avec Docker

```bash
git clone <dépôt> && cd smartdeco
cp .env.example .env
```
Dans `.env` : `DEBUG=false`, une `SECRET_KEY` longue, `ALLOWED_HOSTS=votre-domaine.tn`,
`CSRF_TRUSTED_ORIGINS=https://votre-domaine.tn`, `APP_URL=https://votre-domaine.tn`,
`SECURE_SSL_REDIRECT=true` et `SECURE_HSTS_SECONDS=31536000` (une fois HTTPS en place), la clé du modèle de langage
et un serveur SMTP réel (`EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`, `SMTP_…`, `EMAIL_VERIFICATION=true`).

```bash
docker compose --profile prod up -d --build      # ajoute nginx sur le port 80
docker compose exec web python manage.py seed     # données de démonstration (facultatif)
docker compose exec web python manage.py createsuperuser
```
Ajoutez le certificat HTTPS (Certbot ou celui de l'hébergeur) dans `infra/nginx/smartdeco.conf`.

## Option 2 : Railway (sans serveur à gérer)

1. Créer un projet Railway, puis les services : **Postgres** (modèle « pgvector »), **Redis**, un **Bucket** (stockage S3 des photos).
2. Créer trois services à partir du dépôt GitHub (même Dockerfile) : **web**, **worker**, **beat**.
3. Variables communes (onglet Variables) :
   ```
   DATABASE_URL=${{Postgres.DATABASE_URL}}
   REDIS_URL=${{Redis.REDIS_URL}}
   DEBUG=false
   SECRET_KEY=<longue phrase aléatoire>
   ALLOWED_HOSTS=.up.railway.app
   CSRF_TRUSTED_ORIGINS=https://*.up.railway.app
   APP_URL=https://<domaine-du-service-web>.up.railway.app
   LLM_BASE_URL=https://api.groq.com/openai/v1
   LLM_API_KEY=<votre clé>
   STORAGE_DRIVER=s3
   S3_BUCKET=… S3_REGION=… S3_ENDPOINT=… S3_ACCESS_KEY_ID=… S3_SECRET_ACCESS_KEY=…
   ```
   **web** uniquement : `SEED_ON_START=true` (crée les comptes et le catalogue de démonstration au démarrage, sans doublons).
4. Commandes de démarrage (Settings › Start command) :
   - **worker** : `celery -A config worker -l info -c 2`
   - **beat** : `celery -A config beat -l info -s /tmp/celerybeat-schedule`
5. **web › Settings › Networking** → « Generate Domain ».

Remarque : le mode léger de l'IA (`AI_LITE_MODE=true`) tient dans une petite offre. Le mode complet (CLIP, SegFormer, SAM)
demande plusieurs Go de mémoire : construire l'image avec `AI_BUILD=full` et choisir une offre plus puissante.
