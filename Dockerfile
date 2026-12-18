# Image de l'application pour Render (service web « Docker »).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Tesseract pour l'OCR des factures (ce n'est pas un paquet pip).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Render fournit le port dans $PORT (10000 par défaut).
EXPOSE 10000
CMD ["python", "-m", "backend.demarrer"]
