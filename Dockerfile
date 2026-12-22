# Imagem para publicar o chatbot (Cloud Run, Render, Railway, Fly.io etc.)
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY conhecimento ./conhecimento

RUN useradd --create-home --uid 10001 chatbot
USER chatbot

EXPOSE 8080
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
