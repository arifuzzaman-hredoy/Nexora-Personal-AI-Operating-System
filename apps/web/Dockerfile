# syntax=docker/dockerfile:1.7
# NEXORA web image — build context is the repository root (npm workspaces).
#
# Prepared for Docker Compose (ADR-010); native development runs `npm run dev`.
FROM node:22-alpine AS deps
WORKDIR /repo
ENV NEXT_TELEMETRY_DISABLED=1
COPY package.json package-lock.json ./
COPY apps/web/package.json ./apps/web/package.json
RUN npm ci --no-audit --no-fund

FROM node:22-alpine AS builder
WORKDIR /repo
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /repo/node_modules ./node_modules
COPY package.json package-lock.json ./
COPY apps/web ./apps/web
RUN npm run build --workspace @nexora/web

FROM node:22-alpine AS runner
WORKDIR /repo
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0
RUN addgroup -g 10001 -S nexora \
    && adduser -u 10001 -S -G nexora -H nexora

COPY --from=builder --chown=nexora:nexora /repo/package.json ./package.json
COPY --from=builder --chown=nexora:nexora /repo/node_modules ./node_modules
COPY --from=builder --chown=nexora:nexora /repo/apps/web ./apps/web

USER nexora
EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD wget -qO- http://127.0.0.1:3000/api/v1/system/ping >/dev/null || exit 1

CMD ["npm", "run", "start", "--workspace", "@nexora/web"]
