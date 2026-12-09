# syntax=docker/dockerfile:1.7
# One image for the API, the dashboard and the batch pipeline.
# Build arg EXTRAS selects optional stacks (deep learning adds ~1.5 GB).
FROM python:3.12-slim AS base

ARG EXTRAS="stores,llm,dashboard"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN uv pip install --system ".[${EXTRAS}]"

COPY config ./config
COPY sql ./sql
COPY knowledge ./knowledge
COPY dashboard ./dashboard

RUN useradd --create-home --uid 1000 alphacast && mkdir -p data artifacts reports \
    && chown -R alphacast /app
USER alphacast

EXPOSE 8000 8501
HEALTHCHECK --interval=30s --timeout=5s CMD curl -fsS http://localhost:8000/health || exit 1
CMD ["uvicorn", "alphacast.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
