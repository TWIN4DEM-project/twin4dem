# syntax=docker/dockerfile:1
FROM python:3.13-alpine AS backend_base

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# system deps (openssh-client provides ssh + ssh-keyscan on Alpine)
RUN apk add --no-cache build-base libffi-dev openssl-dev postgresql-client postgresql-dev git openssh-client \
    && mkdir -p -m 0700 /root/.ssh \
    && ssh-keyscan github.com >> /root/.ssh/known_hosts

WORKDIR /twin4dem/backend

# uv lock dependencies (prod only — no dev git dep needed here)
COPY backend/uv.lock backend/pyproject.toml ./
RUN pip install --no-cache-dir uv \
    && uv sync --locked --no-install-project --no-dev --no-group notebooks

ENV PATH="/twin4dem/backend/.venv/bin:$PATH"

# ------------------------------------------------------------
# dev stage
# ------------------------------------------------------------
FROM backend_base AS backend_dev

WORKDIR /twin4dem/backend
ENV DJANGO_SETTINGS_MODULE="twin4dem.settings_dev"

# 1. Install dev dependencies (cached layer; uses forwarded host SSH agent)
RUN --mount=type=ssh,required=true \
    ssh-add -l >/dev/null || { echo "No SSH key loaded in agent. Run: ssh-add" >&2; exit 1; } && \
    GIT_CONFIG_COUNT=1 \
    GIT_CONFIG_KEY_0="url.ssh://git@github.com/.insteadOf" \
    GIT_CONFIG_VALUE_0="https://github.com/" \
    uv sync --locked --no-install-project --all-groups --no-group notebooks

# 2. Copy project and install it into .venv (no SSH needed here)
# Note: if docker-compose.dev.yaml bind-mounts ./backend/src for hot reload,
# drop `--no-editable` below so edits on the host take effect without rebuilding.
COPY backend/src ./src
RUN uv sync --locked --no-editable --all-groups --no-group notebooks

COPY backend/script ./script
COPY assets ../assets

EXPOSE 8000
CMD ["sh", "./script/server"]

# ------------------------------------------------------------
# test stage
# ------------------------------------------------------------
FROM backend_dev AS test
WORKDIR /twin4dem/backend

ENV DJANGO_SETTINGS_MODULE="tests.settings"

COPY backend/tests ./tests

# --no-sync prevents uv from trying to re-verify git deps at runtime
CMD ["uv", "run", "--no-sync", "pytest", "-q"]

# ------------------------------------------------------------
# backend prod build stage – runs celery workers
# ------------------------------------------------------------
FROM backend_base AS backend_prod
WORKDIR /twin4dem/backend

COPY backend/src ./src
RUN uv sync --frozen --no-editable --no-dev --no-group notebooks

CMD ["uv", "run", "--no-sync", "celery", "worker", "-A", "twin4dem", "-l", "info"]

# ------------------------------------------------------------
# web backend prod build stage – django + frontend dist
# ------------------------------------------------------------
FROM backend_prod AS web_prod
WORKDIR /twin4dem/backend

ENV TWIN4DEM_BACKEND_VITE_DEV_MODE=False

COPY assets ../assets
COPY --from=frontend_prod /opt/twin4dem/frontend ../assets/frontend/

RUN uv run --no-sync python src/manage.py compilescss && \
    uv run --no-sync python src/manage.py collectstatic --no-input

EXPOSE 8000
CMD ["uv", "run", "--no-sync", "daphne", "twin4dem.asgi:application", "--bind", "0.0.0.0"]
