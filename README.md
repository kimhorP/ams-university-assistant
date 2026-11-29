# ITC Info Assistant

A Retrieval-Augmented Generation (RAG) chatbot for the **Institute of Technology of Cambodia**. Ask about courses, curriculum, and university regulations — answers are grounded in your own documents, with download links for relevant files.

![Chat interface](docs/screenshot.png)

## ✨ Features

- **Curriculum Q&A** — questions about courses and semesters, answered from your knowledge base
- **Document retrieval** — find and download PGM / Statistics / exercise files
- **Grounded responses** — every answer is tagged with its intent (`General Information` / `Document Request`)
- **Real-time chat** — typing indicators, suggested questions, and file download cards

## 🧱 Architecture

The system uses several storage and processing services:

- **ChromaDB** — vector database for document embeddings
- **Silo** — object storage for document files (MinIO-compatible fork)
- **PostgreSQL** — metadata of documents
- **Groq LLM** — language model for generating responses

## 📂 Repository Layout

- [`backend/data/`](backend/data/) — source text files used as the knowledge base (curriculum, regulations, etc.)
- `backend/storage/` — local runtime storage for ChromaDB embeddings and Silo object files; generated automatically and **not tracked in git**
- [`web/`](web/) — chat UI (`index.html`, `style.css`, `script.js`)
- [`docker/`](docker/) — nginx config and PostgreSQL schema for the containerized stack

## 🐳 Running with Docker (recommended)

No need to install Silo, PostgreSQL, OpenRouter, or the LLM client locally — everything runs in containers.

```bash
cp .env.example .env   # edit OPENROUTER_API_KEY and any other values
docker compose up --build
```

Then open:

- **Chat UI**: http://localhost:8080
- **Backend API**: http://localhost:8000/docs

The stack starts **PostgreSQL**, **Silo**, the **backend** (FastAPI), and the **frontend** (nginx). The `documents` Silo bucket is created automatically on first start.

## ▶️ Running manually

### 1. Configure

Copy the example file and fill in your values:

```bash
cp .env.example .env
```

Required variables:

| Variable | Purpose | Example |
| --- | --- | --- |
| `GEMINI_API_KEY` | Gemini API key. If set, Gemini is the chat model | `AIza…` |
| `GEMINI_MODEL` | Gemini model (used when `GEMINI_API_KEY` is set) | `gemini-2.5-flash` |
| `OPENROUTER_API_KEY` | OpenRouter API key (used when `GEMINI_API_KEY` is empty) | `sk-or-v1-…` |
| `OPENROUTER_MODEL` | OpenRouter model | `openai/gpt-4o-mini` |
| `CHROMA_COLLECTION` | Chroma collection name | `documents` |
| `CHROMA_PATH` | Where embeddings are persisted | `storage/chroma` |
| `EMBEDDING_MODEL` | Sentence-transformers model | `sentence-transformers/all-MiniLM-L6-v2` |
| `SILO_ENDPOINT` | Silo host:port | `localhost:9000` |
| `SILO_ACCESS_KEY` / `SILO_SECRET_KEY` | Silo credentials | `minioadmin` |
| `SILO_BUCKET` | Object storage bucket | `documents` |
| `POSTGRES_URL` | SQLAlchemy-style Postgres URL | `postgresql://itc:0000@localhost:5432/ams` |

### 2. Install dependencies

Using **uv** (recommended):

```bash
uv sync
```

Or with pip:

```bash
pip install -e .
```

### 3. Start services

```bash
# PostgreSQL
docker run -d --name ams-pg -e POSTGRES_USER=itc -e POSTGRES_PASSWORD=0000 -e POSTGRES_DB=ams -p 5432:5432 postgres:16-alpine

# Silo (S3-compatible object storage)
docker run -d --name ams-silo -p 9000:9000 -p 9001:9001 -e MINIO_ROOT_USER=minioadmin -e MINIO_ROOT_PASSWORD=minioadmin pgsty/silo:RELEASE.2026-11-12T00-00-00Z server /data --console-address ":9001"
```

### 4. Run the backend

```bash
cd backend
uvicorn main:app --reload
```

### 5. Serve the frontend

```bash
cd web
# Option A: uvicorn (quick, not production)
uvicorn index:app --reload --port 8080
# Option B: static file server (lightweight, portable)
python3 -m http.server 8080
```

Then visit:

- **Chat UI**: http://localhost:8080
- **Backend API**: http://localhost:8000/docs

## 🐳 Alternative: Single-container setup (if using nginx)

If you have Nginx installed:

```bash
sudo apt install nginx postgresql-client  # adjust based on your distro
```

Then run:

```bash
cd backend
uvicorn main:app --host 0.0.0.0
cd web
nginx -g "daemon off;"
```

## 💬 Usage

1. Open the web interface in your browser
2. Type your question in the chat input
3. The system will:
   - Classify intent (`General Information` / `Document Request`)
   - Search relevant documents using vector similarity
   - Generate contextual responses
   - Provide download links for relevant files

### Example Queries

- "Give me the statistics courses."
- "Tell me about the AMS curriculum in year 5"
- "What are the attendance regulations?"
- "Can I get the statistics exercise files?"

## 🎯 Key Components

### Backend Services

- [`backend/main.py`](backend/main.py) — FastAPI application server
- [`backend/llm/llm.py`](backend/llm/llm.py) — language model integration (Groq)
- [`backend/services/chromadb_client.py`](backend/services/chromadb_client.py) — vector database operations
- [`backend/services/silo_client.py`](backend/services/silo_client.py) — file storage operations
- [`backend/services/postgre_client.py`](backend/services/postgre_client.py) — document metadata

### Frontend Features

- [`web/index.html`](web/index.html) — user interface
- [`web/style.css`](web/style.css) — visual styling
- [`web/script.js`](web/script.js) — chat functionality and API integration