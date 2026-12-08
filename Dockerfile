FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS base

ENV PYTHONHASHSEED=0 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --system app \
    && useradd --system --gid app --home-dir /app --no-create-home --shell /usr/sbin/nologin app \
    && chown app:app /app

FROM base AS runtime

COPY requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock

COPY --chown=app:app src ./src
COPY --chown=app:app data ./data
COPY --chown=app:app scripts ./scripts

USER app
ENV PYTHONPATH=/app/src
CMD ["python", "-m", "bondengine.cli", "demo"]

FROM base AS test

COPY requirements-dev.lock ./
RUN pip install --no-cache-dir -r requirements-dev.lock

COPY pyproject.toml ./
COPY --chown=app:app src ./src
COPY --chown=app:app data ./data
COPY --chown=app:app scripts ./scripts
COPY --chown=app:app tests ./tests

USER app
ENV PYTHONPATH=/app/src
CMD ["python", "-m", "pytest"]
