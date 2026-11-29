# AGENTS.md — AMS University Assistant

Guidance for AI coding agents working in this repository.

## What this project is

A Retrieval-Augmented Generation (RAG) chatbot for the **Institute of Technology of Cambodia (ITC)**. Users ask about courses, curriculum, and university regulations; answers are grounded in the project's own documents, with presigned download links for relevant files.

## Architecture

```
web-v2/ (static chat UI, served by nginx)
   │  fetch POST /api/ask
   ▼
nginx (docker/nginx.conf) ── proxies /api/* ──► FastAPI backend (backend/main.py)
                                                    │
                                          LLMClient (backend/llm/llm.py)
                                          intent classification → routes to:
                                            • context_agent   → ChromaDB vector search → LLM answer
                                            • document_agent  → LLM JSON classification →
                                                                PostgreSQL metadata →
                                                                Silo presigned URLs
```

Services (all in `docker-compose.yml`):

| Service | Image | Purpose | Port |
| --- | --- | --- | --- |
| `frontend` | nginx:alpine | Serves `web-v2/`, proxies `/api/` → backend | 8080 |
| `backend` | built from `Dockerfile` (target `app`) | FastAPI, RAG pipeline | 8000 |
| `postgres` | postgres:16-alpine | Document metadata (`documents` table) | 5432 |
| `silo` | pgsty/silo | Object storage for PDFs (`documents` bucket) | 9000 / 9001 (console) |
| `silo-init` | pgsty/silo | One-shot: creates the `documents` bucket | — |
| `tests` | built from `Dockerfile` (target `test`) | pytest run, profile `test` only | — |

## Key files

- `backend/main.py` — FastAPI app. Single endpoint `POST /ask` (`{"query": str}` → `{"intent", "response"}`) plus `GET /` health check.
- `backend/llm/llm.py` — `LLMClient`. Intent agent classifies queries into `General Information` or `Document Request`; document agent classifies into category (`PGM`/`Statistics`) + sub_type (`Lecture`/`Exercise`/`Reference`/`Syllabus`/`Lecture Notes`), falls back to `PGM`/`Exercise` on parse failure.
- `backend/services/chromadb_client.py` — LangChain Chroma wrapper; `get_context(query)` returns top-8 chunks joined.
- `backend/services/postgre_client.py` — psycopg2, queries the `documents` table.
- `backend/services/silo_client.py` — presigned GET URLs; returns `None` on S3 error.
- `backend/data/` — source text knowledge base (curriculum, regulations, ITC article).
- `backend/storage/` — runtime state (Chroma index, Silo objects). **Generated, not in git.**
- `web-v2/` — chat UI: `index.html`, `style.css`, `script.js`. Plain vanilla JS, no build step.
- `docker/nginx.conf` — static file serving + `/api/` reverse proxy to `backend:8000`.
- `docker/postgres-init.sql` — creates the `documents` table.
- `tests/` — pytest suite (API, services, LLM agents; all external calls mocked).

## API contract

`POST /ask` with JSON `{"query": "..."}` returns:

```json
{"intent": "General Information", "response": "..."}
```

- Intent is one of `General Information`, `Document Request`, or an arbitrary LLM output (frontend must tolerate unknown intents → fallback message).
- Document responses contain lines of the form `file_name: https://…` — the frontend parses these into download cards. Keep that format stable when editing the document agent or the frontend parser together.
- The frontend calls `${API_BASE}/ask` where `API_BASE` defaults to `/api` (nginx strips the prefix). Direct backend access uses `/ask` with no prefix.

## Environment

`.env` (see `.env.example`) — required vars: `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `CHROMA_COLLECTION`, `CHROMA_PATH`, `EMBEDDING_MODEL`, `SILO_ENDPOINT`, `SILO_ACCESS_KEY`, `SILO_SECRET_KEY`, `SILO_SECURE`, `SILO_BUCKET`, `POSTGRES_URL`.

- Never commit `.env`. It is gitignored; keep it that way. Never echo its contents into logs, chat, or commits.
- `docker-compose.yml` overrides `SILO_ENDPOINT`, `POSTGRES_URL`, `CHROMA_PATH` for in-container networking — don't "fix" the mismatch with `.env` values.

## Commands

```bash
# Full stack (recommended)
docker compose up --build          # UI on :8080, API docs on :8000/docs

# Run tests (in Docker, no local Python needed)
docker compose run --rm tests

# Local backend dev
uv sync                            # deps into .venv
cd backend && uvicorn main:app --reload

# Local frontend dev (any static server)
cd web-v2 && python3 -m http.server 8080
```

## Conventions & gotchas

- **Python ≥ 3.11**, managed with **uv** (`uv.lock` is authoritative). Torch is pinned to the CPU index to keep the image small — don't remove the `[tool.uv.sources]` override.
- The backend runs as loose scripts (`cd backend && uvicorn main:app`), not an installed package (`package = false` in `pyproject.toml`). Imports are relative to `backend/` (e.g. `from services.chromadb_client import …`); `tests/conftest.py` puts `backend/` on `sys.path`. Keep this layout.
- Tests mock all external services (LLM, Postgres, Silo, Chroma) — no network or real keys needed. When adding backend features, add mocked tests in the same style.
- Frontend is dependency-free vanilla HTML/CSS/JS served statically. No framework, no bundler. Keep it that way unless the user asks otherwise.
- `backend/storage/` contains real Chroma/Silo state used by the running stack. Don't delete or restructure it casually; it's a mounted volume.
- The Dockerfile is multi-stage: `base` → `test` (adds dev deps + tests) → `app`. Compose builds `app` by default; the `tests` service builds `test`.
- README.md contains user-facing run instructions — update it if you change ports, env vars, or the run flow.
