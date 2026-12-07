# RAG AI Agent SaaS

A multi-tenant AI agent platform. Sign up, create a workspace, upload your
knowledge (PDF, DOCX, TXT or a website), build an AI chatbot, test it, and
put it on your website with a chat widget or a REST API.

**Live:** https://rag-ai.duckdns.org

## Features

- Signup and login (JWT), workspaces, super-admin dashboard
- Multiple AI agents per workspace, each with its own name, instructions,
  language, model and temperature
- Knowledge upload: PDF, DOCX, TXT, MD (10 MB each) and website URLs
- RAG answers with citations, or Agent mode with tools
- Playground, conversation history, analytics, usage tracking
- Website chatbot widget and REST API (`POST /api/public/chat`)
- Plans (Free / Starter / Pro / Scale) with monthly limits
- Tenant isolation: every agent has its own Chroma collection
- Chrome push notifications on the site via PushMsgs

## Tech

- Frontend: React 18 + Vite 6 + Tailwind CSS 3
- Backend: Python + FastAPI
- RAG: LangChain + ChromaDB
- Database: PostgreSQL (production) or SQLite (local dev)
- AI: Self-hosted Ollama only — chat `qwen2.5:7b`, embeddings `bge-m3`.
  No cloud AI API keys.

## Local setup

```bash
git clone https://github.com/Qadirrrr/RAG-with-AIAgent.git
cd RAG-with-AIAgent
cp backend/.env.example backend/.env   # set JWT_SECRET, SUPER_ADMIN_EMAIL
ollama pull qwen2.5:7b
ollama pull bge-m3
cd backend
python -m venv ../.venv
../.venv/bin/pip install -r requirements.txt
../.venv/bin/python run.py            # http://localhost:8000
cd ../frontend
npm install
npm run dev                           # http://localhost:5173
```

## Server deploy

Server: `139.162.18.167`, repo at `/opt/RAG-with-AIAgent`, live at
https://rag-ai.duckdns.org (Nginx + Certbot HTTPS, backend on port 8000).
No Docker.

Update the live site:

```bash
cd /opt/RAG-with-AIAgent
git pull
cd frontend
npm run build
```

Check it worked:

```bash
curl http://localhost:8000/api/health
```

## Notes

- Agent API keys are stored as SHA256 hashes; the full key is shown once.
- Secrets live only in `backend/.env`, never in code. `.env` files are
  git-ignored. Set `CORS_ORIGINS` to your real frontend origin, not `*`.
- Stripe checkout is a TODO; plan changes are manual / admin upgrades.
