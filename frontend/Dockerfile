FROM node:24-alpine AS builder

ENV PNPM_HOME="/pnpm"
ENV PATH="$PNPM_HOME:$PATH"
RUN corepack enable

WORKDIR /app
RUN chown node:node /app
USER node

COPY --chown=node:node package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile --config.strict-dep-builds=false

COPY --chown=node:node . .

ARG VITE_API_BASE_URL=""
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

ARG VITE_USE_MOCK=false
ENV VITE_USE_MOCK=${VITE_USE_MOCK}
ARG VITE_GRAFANA_URL=""
ENV VITE_GRAFANA_URL=${VITE_GRAFANA_URL}
RUN pnpm build

FROM node:24-alpine

WORKDIR /app
USER node
COPY --from=builder /app/dist ./dist

# 啟動時把編譯好的 dist 同步到共用 volume 後就結束
CMD ["sh", "-c", "rm -rf /localhost_frontend_dist/* && cp -r /app/dist/* /localhost_frontend_dist/"]
