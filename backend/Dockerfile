FROM ghcr.io/astral-sh/uv:0.13.0 AS uv

FROM python:3.13-slim-bookworm AS builder
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1 HF_HOME=/opt/models
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY test_*.py ./
RUN uv sync --locked --extra maia && uv run --no-sync python -m unittest discover && uv run --no-sync ruff check . && uv run --no-sync ruff format --check .
RUN uv run --no-sync maia3-cache --model maia3-5m --revision b6559de2398d7140b985f28fd2c19fb5e47ddabe
RUN uv sync --locked --extra maia --no-dev --no-editable

FROM python:3.13-slim-bookworm AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 ca-certificates && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 app
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" HF_HOME=/opt/models PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 NVIDIA_VISIBLE_DEVICES=all NVIDIA_DRIVER_CAPABILITIES=compute,utility
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /opt/models /opt/models
USER app
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
