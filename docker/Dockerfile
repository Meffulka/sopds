# syntax=docker/dockerfile:1
# Build context: repository root (docker build -f docker/Dockerfile .)

ARG PYTHON_VERSION=3.13

# ---------------------------------------------------------------------------
# fb2converter (rupor-github/fb2converter), pinned release, per-arch sha256
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS fb2c

ARG TARGETARCH
ARG FB2C_VERSION=v1.78.5
ARG FB2C_SHA256_AMD64=98cf0f12b6a4528d7bc13f1e66eb8fbe265bd45ada6ec7efad8e8dd2a30637bc
ARG FB2C_SHA256_ARM64=3c9b59dc1ee0e7c8a615cf1e5abedacc0d82b41c123aae30799c69d77cc86a6e

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# hadolint ignore=DL3008
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl unzip \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /fb2c
RUN case "${TARGETARCH}" in \
        amd64) sha="${FB2C_SHA256_AMD64}" ;; \
        arm64) sha="${FB2C_SHA256_ARM64}" ;; \
        *) echo "unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
    && curl -fsSL -o fb2c.zip \
        "https://github.com/rupor-github/fb2converter/releases/download/${FB2C_VERSION}/fb2c-linux-${TARGETARCH}.zip" \
    && echo "${sha}  fb2c.zip" | sha256sum -c - \
    && unzip fb2c.zip && rm fb2c.zip \
    && chmod +x fb2c kindlegen \
    && ./fb2c export /fb2c \
    && sed -i 's/^\([[:space:]]*\)# level = "debug"/\1level = "none"/' configuration.toml \
    && grep -q '^[[:space:]]*level = "none"' configuration.toml \
    && rm -f conversion.log

COPY docker/scripts/fb2conv /fb2c/fb2conv
RUN chmod +x /fb2c/fb2conv \
    && ln -s fb2conv /fb2c/fb2epub \
    && ln -s fb2conv /fb2c/fb2mobi

# ---------------------------------------------------------------------------
# Python dependencies (uv, locked)
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS deps

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /uvx /bin/

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /sopds
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --frozen --no-dev --no-install-project

# ---------------------------------------------------------------------------
# Runtime
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS runtime

ARG VERSION=dev
ARG REVISION=unknown
LABEL org.opencontainers.image.title="sopds" \
      org.opencontainers.image.source="https://github.com/Meffulka/sopds" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}"

# hadolint ignore=DL3008
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 sopds \
    && useradd --uid 1000 --gid 1000 --no-create-home --home-dir /sopds --shell /usr/sbin/nologin sopds

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    SOPDS_FB2TOEPUB=convert/fb2c/fb2epub \
    SOPDS_FB2TOMOBI=convert/fb2c/fb2mobi

COPY --from=deps /opt/venv /opt/venv

WORKDIR /sopds
COPY --chown=sopds:sopds . /sopds
COPY --from=fb2c --chown=sopds:sopds /fb2c /sopds/convert/fb2c

# Static files are built into the image (served by whitenoise).
# SECRET_KEY is a throw-away value for this build step only (not persisted in ENV).
RUN mkdir -p /sopds/tmp /library \
    && SECRET_KEY=build-only python manage.py collectstatic --noinput \
    && chown -R sopds:sopds /sopds

USER 1000:1000
EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8001/healthz', timeout=3).status == 200 else 1)"]

# No ENTRYPOINT: the orchestrator overrides CMD per component, e.g.
#   python manage.py sopds_scanner start
#   python manage.py sopds_telebot start
#   python manage.py sopds_init
CMD ["gunicorn", "sopds.wsgi:application", \
     "--bind", "0.0.0.0:8001", \
     "--worker-class", "gthread", "--workers", "2", "--threads", "4", \
     "--timeout", "120", \
     "--access-logfile", "-", "--error-logfile", "-"]
