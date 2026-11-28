# Mesma imagem para desenvolver (docker compose) e para o Railway.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    DATABASE_PATH=/data/copiloto.db \
    DADOS_DIR=/app/data \
    FRONTEND_DIR=/app/frontend

WORKDIR /app/backend

COPY backend/requirements*.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./
COPY frontend/ /app/frontend/
COPY data/ /app/data/
RUN mkdir -p /data

# O Railway define PORT; localmente vale 8000.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
