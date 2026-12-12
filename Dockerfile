FROM node:24-alpine AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN VITE_API_URL=/api npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DJANGO_DEBUG=False
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends gdal-bin ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0 whitenoise==6.9.0
COPY backend/ ./
COPY --from=ui /ui/dist ./dist
RUN mkdir staticfiles && chown nobody staticfiles
USER nobody
CMD ["sh", "start-web.sh"]
