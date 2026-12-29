FROM ghcr.io/astral-sh/uv:0.13.5-python3.13-trixie-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Install OS security updates, including the CA store, on every image build.
# Versions are not pinned on purpose: a pinned version goes stale and breaks the next build.
# hadolint ignore=DL3008
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

# Only uv is used, and pip bundles old packages with known vulnerabilities.
RUN python3 -m pip uninstall --yes --root-user-action=ignore pip \
    && useradd --create-home --uid 1000 app

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-build --no-install-project

COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-build

# The app user cannot write to .venv, so "uv run" must not try to update it.
# AI provider traces are written to /app/.local, the only writable path under /app.
RUN mkdir -p /app/.local && chown 1000:1000 /app/.local
ENV UV_NO_SYNC=1
USER 1000

HEALTHCHECK CMD ["curl", "--fail", "--silent", "--show-error", "http://127.0.0.1:8000/api/v1/health"]

CMD ["uv", "run", "--locked", "--no-build", "fastapi", "run", "app/main.py", "--port", "8000"]
