FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/tsconfig*.json frontend/vite.config.ts frontend/playwright.config.ts ./
COPY frontend/public ./public
COPY frontend/src ./src
COPY frontend/tests ./tests
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.11.16 AS uv
FROM python:3.12-slim-bookworm AS dependencies
WORKDIR /srv
COPY --from=uv /uv /usr/local/bin/uv
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache --no-python-downloads

FROM python:3.12-slim-bookworm
ARG VCS_REF=local
LABEL org.opencontainers.image.revision=$VCS_REF
ENV PATH="/srv/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MY_AGENT_WEB_DIST=/srv/web \
    MY_AGENT_DB_PATH=/data/my-agent.sqlite3
WORKDIR /srv
RUN groupadd --gid 10001 agent && useradd --uid 10001 --gid agent --no-create-home agent \
    && install -d -o agent -g agent -m 0700 /data
COPY --from=dependencies /srv/.venv /srv/.venv
COPY --from=web /web/dist /srv/web
COPY backend/app /srv/app
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=4s --start-period=10s --retries=3 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health', timeout=3).close()"]
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
