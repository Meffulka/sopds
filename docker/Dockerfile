# syntax=docker/dockerfile:1
# Build context: repository root (docker build -f docker/Dockerfile .)

ARG PYTHON_VERSION=3.13

# ---------------------------------------------------------------------------
# fbc (rupor-github/fb2cng, GPL-3.0), pinned release, per-arch sha256
# ---------------------------------------------------------------------------
FROM python:${PYTHON_VERSION}-slim AS fbc

ARG TARGETARCH
ARG FBC_VERSION=v2.1.1
ARG FBC_SHA256_AMD64=d366b672866a052c87f5b86604969b84da84830ef187b22fb836494762f5c6b8
ARG FBC_SHA256_ARM64=6c2d565aee583402179a3434fd605acaefad2925b0ba57d96dc85cc3f68f44bc

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# hadolint ignore=DL3008
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl unzip \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /fbc
RUN case "${TARGETARCH}" in \
        amd64) sha="${FBC_SHA256_AMD64}" ;; \
        arm64) sha="${FBC_SHA256_ARM64}" ;; \
        *) echo "unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac \
    && curl -fsSL -o fbc.zip \
        "https://github.com/rupor-github/fb2cng/releases/download/${FBC_VERSION}/fbc-linux-${TARGETARCH}.zip" \
    && echo "${sha}  fbc.zip" | sha256sum -c - \
    && unzip fbc.zip fbc && rm fbc.zip \
    && chmod 0755 fbc \
    && ./fbc --version

COPY docker/fbc/fbc.yaml /fbc/fbc.yaml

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
    SOPDS_FB2_CONVERTER=/sopds/convert/fbc/fbc \
    SOPDS_FB2_CONVERTER_CONFIG=/sopds/convert/fbc/fbc.yaml

COPY --from=deps /opt/venv /opt/venv

WORKDIR /sopds
COPY --chown=sopds:sopds . /sopds
COPY --from=fbc /fbc /sopds/convert/fbc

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
