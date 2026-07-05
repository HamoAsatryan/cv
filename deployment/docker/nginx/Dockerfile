# =============================================================================
# nginx edge image (reverse proxy + TLS termination point).
# Based on the unprivileged nginx image: runs as UID 101, listens on 8080/8443.
# Build context: deployment/nginx/
# =============================================================================
FROM nginxinc/nginx-unprivileged:1.27-alpine

# Configuration (http-context conf.d fragments + reusable snippets).
# NOTE: `nginx -t` is intentionally NOT run at build time - it resolves upstream
# service hostnames (frontend, platform, ...) which only exist on the compose
# network at runtime. Ordering is handled via depends_on in docker-compose.
COPY --chown=nginx:nginx conf.d/ /etc/nginx/conf.d/
COPY --chown=nginx:nginx snippets/ /etc/nginx/snippets/

EXPOSE 8080 8443

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["sh", "-c", "wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1"]
