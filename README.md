# RAG AI Agent SaaS

A multi-tenant AI agent platform. Sign up, create a workspace, upload your own
knowledge (PDF, DOCX, TXT or a website), build an AI chatbot, test it, and put
it on your website with a chat widget or a REST API. No programming needed.

**Live:** https://rag-ai.duckdns.org

## Main features

- Signup and login (JWT), workspaces, super-admin dashboard
- Multiple AI agents per workspace, each with its own name, instructions,
  language, model and temperature
- Knowledge upload: PDF, DOCX, TXT, MD (10 MB each) and website URLs
- RAG answers with citations (document name + snippet), or Agent mode with
  tools (knowledge search, calculator, date/time)
- Agent playground, conversation history, analytics and usage tracking
- Website chatbot widget (`frontend/public/widget.js`) and REST API
  (`POST /api/public/chat` with `X-Agent-Key`)
- Plans (Free / Starter / Pro / Scale) with monthly message, agent and
  document limits, enforced server-side
- Tenant isolation: every agent has its own Chroma collection, and every
  chunk carries `workspace_id` / `agent_id` / `document_id`
- Chrome push notifications on the site via PushMsgs
  (`cpn-site-verification` tag, `cpn.js` embed, `cpn-sw.js` at the root)

## Tech used

- **Frontend:** React 18 + Vite 6 + Tailwind CSS 3
- **Backend:** Python + FastAPI
- **RAG:** LangChain + ChromaDB (per-agent collections)
- **Database:** PostgreSQL (production) or SQLite (local dev)
- **AI:** Self-hosted Ollama only. Chat uses `qwen2.5:7b`, embeddings use
  `bge-m3`. No cloud AI API keys anywhere.

## Local setup

```bash
git clone https://github.com/Qadirrrr/RAG-with-AIAgent.git
cd RAG-with-AIAgent
cp backend/.env.example backend/.env   # set JWT_SECRET, SUPER_ADMIN_EMAIL
ollama pull qwen2.5:7b
ollama pull bge-m3
```

Backend:

```bash
cd backend
python -m venv ../.venv
../.venv/bin/pip install -r requirements.txt
../.venv/bin/python run.py            # http://localhost:8000, docs at /docs
```

Frontend (new terminal):

```bash
cd frontend
npm install
npm run dev                           # http://localhost:5173
```

Sign up in the app. The account whose email matches `SUPER_ADMIN_EMAIL`
becomes super-admin. If Ollama is not running, chat returns
"self-hosted Ollama service is not available" instead of crashing.

## Server deploy (Ubuntu VPS, no Docker)

Server: `139.162.18.167`, repo at `/opt/RAG-with-AIAgent`, live at
https://rag-ai.duckdns.org (Nginx + Certbot HTTPS, backend on port 8000).

First time: install Python 3.12, Node 20, PostgreSQL 16, Nginx, Ollama,
then pull the models and create the database:

```bash
ollama pull qwen2.5:7b
ollama pull bge-m3
sudo -u postgres psql -c "CREATE DATABASE rag_saas;"
sudo -u postgres psql -c "CREATE USER rag WITH PASSWORD 'change-me';"
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE rag_saas TO rag;"
```

Set `backend/.env` (`DATABASE_URL`, `OLLAMA_BASE_URL=http://localhost:11434`,
`JWT_SECRET`, `SUPER_ADMIN_EMAIL`, `CORS_ORIGINS=https://rag-ai.duckdns.org`).
The backend runs as a systemd service and Nginx serves `frontend/dist/`
and proxies `/api/` to `127.0.0.1:8000`.

Update the live site (the exact commands used every time):

```bash
cd /opt/RAG-with-AIAgent
git pull
cd frontend
npm run build
```

Check it worked:

```bash
curl http://localhost:8000/api/health
curl http://localhost:8000/api/plans
```

## Public API

- **Endpoint:** `POST /api/public/chat`
- **Auth:** header `X-Agent-Key: <your API key>` (create keys on the
  Integrations page). One key belongs to one chatbot.
- **Body:** `{"message": "What are your opening hours?"}`. Add
  `"conversation_id"` from a previous response to continue the chat.
- **Errors:** `401` missing or invalid key, `403` chatbot deactivated,
  `422` missing `message`.
- Example: [`examples/python_client.py`](examples/python_client.py)

## Tests

```bash
cd backend
python -m pytest tests/test_saas.py -v
python test_endpoints.py
cd ../frontend
npm run build
```

## Security notes

- No cloud AI API keys: the AI runs on your own Ollama server.
- Agent API keys are stored as SHA256 hashes; the full key is shown once.
- Secrets (`JWT_SECRET`, database password) live only in `backend/.env`,
  never in code. `.env` files are git-ignored.
- Set `CORS_ORIGINS` to your real frontend origin in production, not `*`.
- Stripe checkout is a TODO; plan changes are manual / admin upgrades.
