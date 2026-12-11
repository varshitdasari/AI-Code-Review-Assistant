# Node.js 26 is an Active LTS release and satisfies the Vite 8 toolchain.
FROM node:26-alpine AS build
WORKDIR /app

# npm ci requires the committed lockfile and fails rather than silently
# resolving a different dependency tree. Generate it with scripts/prepare_dashboard_lock.ps1.
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .
RUN npm run build

# The unprivileged NGINX image listens on 8080 and runs as a non-root user.
FROM nginx/nginx-unprivileged:1.31-alpine AS runtime
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build --chown=101:101 /app/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 CMD wget -q -O /dev/null http://127.0.0.1:8080/ || exit 1
