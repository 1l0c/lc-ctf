# syntax=docker/dockerfile:1
#
# ctf-web: the Nuxt SPA compiled to static files, served by nginx, which also forwards the API
# and the Django admin to the backend. Build context is platform/ (see compose.yaml):
#
#   docker build -f platform/web/Dockerfile -t ctf-web:latest platform
#
# Only frontend/, schema.graphql and web/ are sent (web/Dockerfile.dockerignore).

FROM node:22-slim AS build
ENV NUXT_TELEMETRY_DISABLED=1 \
    npm_config_fund=false \
    npm_config_audit=false \
    npm_config_update_notifier=false
WORKDIR /src
COPY schema.graphql /src/schema.graphql
COPY frontend/ /src/frontend/
WORKDIR /src/frontend
RUN npm ci && npm run generate
# Content-Security-Policy with the hashes of the inline scripts Nuxt writes into the HTML
# (they include a per-build id, so they are computed here, not by hand).
COPY web/csp.mjs /src/web/csp.mjs
RUN node /src/web/csp.mjs .output/public /src/csp.conf

FROM nginx:1.29-alpine
RUN rm -f /etc/nginx/conf.d/default.conf
COPY web/nginx.conf /etc/nginx/nginx.conf
COPY web/nginx.tls.conf /etc/nginx/nginx.tls.conf
COPY web/http-common.conf /etc/nginx/http-common.conf
COPY web/site.conf /etc/nginx/site.conf
COPY web/proxy-headers.conf /etc/nginx/proxy-headers.conf
COPY --from=build /src/csp.conf /etc/nginx/spa-headers.conf
COPY --from=build /src/frontend/.output/public/ /usr/share/nginx/html/
USER nginx
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --retries=3 --start-period=20s --start-interval=1s \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/healthz"]
# Bypass the image's entrypoint scripts (they rewrite conf.d, which is not used).
ENTRYPOINT ["nginx", "-g", "daemon off;"]
