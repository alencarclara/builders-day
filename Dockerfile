# Mesma imagem para desenvolver (docker compose) e para o Railway.

# 1) Front: React + Vite, buildado para frontend/dist.
FROM node:24-alpine AS front
WORKDIR /front
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# 2) Backend: FastAPI serve a API e o front buildado como estático.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    DATABASE_PATH=/data/copiloto.db \
    DADOS_DIR=/app/data \
    FRONTEND_DIR=/app/frontend/dist

WORKDIR /app/backend

COPY backend/requirements*.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./
COPY --from=front /front/dist /app/frontend/dist
COPY data/ /app/data/
COPY scripts/ /app/scripts/
RUN mkdir -p /data

# O Railway define PORT; localmente vale 8000.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
