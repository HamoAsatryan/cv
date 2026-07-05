# =============================================================================
# Frontend image (production)
# Stage 1 builds the Vite bundle with per-service API base URLs baked in.
# Stage 2 serves the static bundle via a non-root (unprivileged) nginx.
# Build context: frontend/
# =============================================================================

# ---- Stage 1: build ---------------------------------------------------------
FROM node:20-alpine AS build

WORKDIR /app

# Install deps first for better layer caching.
COPY package.json package-lock.json ./
RUN npm ci

# The frontend HTTP client uses absolute base URLs (new URL(base + path)), so
# each service base must be a fully-qualified URL. Compose derives these from
# PUBLIC_URL (e.g. https://host + /api/<service>); nginx routes the prefixes.
ARG VITE_IDENTITY_URL
ARG VITE_PLATFORM_URL
ARG VITE_CAMERAS_URL
ARG VITE_ZONES_URL
ARG VITE_PROCESSING_URL
ARG VITE_RUNTIME_URL
ENV VITE_IDENTITY_URL=${VITE_IDENTITY_URL} \
    VITE_PLATFORM_URL=${VITE_PLATFORM_URL} \
    VITE_CAMERAS_URL=${VITE_CAMERAS_URL} \
    VITE_ZONES_URL=${VITE_ZONES_URL} \
    VITE_PROCESSING_URL=${VITE_PROCESSING_URL} \
    VITE_RUNTIME_URL=${VITE_RUNTIME_URL}

COPY . .
RUN npm run build

# ---- Stage 2: serve ---------------------------------------------------------
# nginx-unprivileged runs as UID 101 and listens on 8080 by default.
FROM nginxinc/nginx-unprivileged:1.27-alpine AS serve

# SPA-aware static server config (client-side routing fallback).
COPY --chown=nginx:nginx nginx.spa.conf /etc/nginx/conf.d/default.conf
COPY --from=build --chown=nginx:nginx /app/dist /usr/share/nginx/html

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["sh", "-c", "wget -q -O /dev/null http://127.0.0.1:8080/ || exit 1"]
