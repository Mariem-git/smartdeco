FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
# AI=full installe PyTorch et les modèles (image plus lourde) ; par défaut : mode léger.
ARG AI=lite

RUN apt-get update && apt-get install -y --no-install-recommends gettext libgl1 libglib2.0-0 git \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requirements-ai.txt ./
RUN if [ "$AI" = "full" ]; then pip install -r requirements-ai.txt; else pip install -r requirements.txt; fi

COPY . .
RUN DEBUG=true python manage.py compilemessages -i staticfiles >/dev/null \
    && DEBUG=true python manage.py collectstatic --noinput >/dev/null \
    && useradd -m smartdeco && mkdir -p /data/media /home/smartdeco/.cache && chown -R smartdeco /data /app /home/smartdeco
USER smartdeco

EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && if [ \"$SEED_ON_START\" = true ]; then python manage.py seed; fi && gunicorn config.wsgi:application -b 0.0.0.0:${PORT:-8000} -w ${WEB_WORKERS:-3} --timeout 120 --access-logfile -"]
