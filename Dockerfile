# One container = the whole product: the van app (FastAPI + company brain + inbox watcher).
# Used by Railway (railway.json) and works as-is on Render / Fly / any Docker host.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.8.22 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 TZ=Europe/Paris PATH="/app/.venv/bin:$PATH"

WORKDIR /app
# Dependencies first (cached layer), then the code. The project is installed editable:
# hackkit finds data/, work/ and reports/ relative to the repo root (/app).
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project
COPY . .
RUN uv sync --frozen && chmod +x deploy/start.sh

EXPOSE 8000
CMD ["deploy/start.sh"]
