FROM python:3.11-slim AS base

WORKDIR /app

ENV UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir uv \
    && uv sync --frozen --no-dev --no-cache

FROM base AS test
RUN uv sync --frozen --no-cache
COPY backend/ ./backend/
COPY tests/ ./tests/
CMD ["python", "-m", "pytest", "tests/", "-v"]

FROM base AS app
COPY backend/ ./

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
