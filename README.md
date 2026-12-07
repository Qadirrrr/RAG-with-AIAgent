# RAG AI Agent SaaS

A multi-tenant AI agent platform. Sign up, create a workspace, upload your
knowledge (PDF, DOCX, TXT or a website), build an AI chatbot, test it, and
put it on your website with a chat widget or a REST API.

**Live demo:** https://rag-ai.duckdns.org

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

## Deploy on your own server

Fresh Ubuntu 22.04 / 24.04 VPS (2 vCPU, 8 GB RAM, 40 GB disk). No Docker.
Replace `your-domain.com` with your own domain, pointed at your server.

### 1. Install the software

```bash
sudo apt update
sudo apt install -y python3.12 python3.12-venv python3-pip nginx postgresql certbot python3-certbot-nginx curl git
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:7b
ollama pull bge-m3
```

### 2. Create the database

```bash
sudo -u postgres psql -c "CREATE DATABASE rag_saas;"
sudo -u postgres psql -c "CREATE USER rag WITH PASSWORD 'change-me';"
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE rag_saas TO rag;"
```

### 3. Get the code and set it up

```bash
sudo git clone https://github.com/Qadirrrr/RAG-with-AIAgent.git /opt/RAG-with-AIAgent
cd /opt/RAG-with-AIAgent
cp backend/.env.example backend/.env
nano backend/.env
```

Set these values in `backend/.env`:

```env
DATABASE_URL=<redacted>
OLLAMA_BASE_URL=http://localhost:11434
JWT_SECRET=<a long random secret>
SUPER_ADMIN_EMAIL=you@example.com
CORS_ORIGINS=https://your-domain.com
```

Generate a secret with: `openssl rand -hex 32`

### 4. Install the backend and run it as a service

```bash
cd /opt/RAG-with-AIAgent/backend
python3.12 -m venv ../.venv
../.venv/bin/pip install -r requirements.txt
```

Create the service file `/etc/systemd/system/rag-backend.service`:

```ini
[Unit]
Description=RAG SaaS backend
After=network.target postgresql.service

[Service]
User=www-data
WorkingDirectory=/opt/RAG-with-AIAgent/backend
ExecStart=/opt/RAG-with-AIAgent/.venv/bin/python run.py
Restart=always
EnvironmentFile=/opt/RAG-with-AIAgent/backend/.env

[Install]
WantedBy=multi-user.target
```

Then start it:

```bash
sudo systemctl daemon-reload
sudo systemctl enable rag-backend
sudo systemctl start rag-backend
sudo systemctl status rag-backend
```

### 5. Build the frontend

```bash
cd /opt/RAG-with-AIAgent/frontend
npm install
echo "VITE_API_BASE_URL=https://your-domain.com" > .env
npm run build
```

### 6. Nginx + HTTPS

Create `/etc/nginx/sites-available/rag`:

```nginx
server {
    listen 80;
    server_name your-domain.com;

    root /opt/RAG-with-AIAgent/frontend/dist;
    index index.html;

    location / {
        try_files $uri $uri/ /index.html;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

Then enable it and get a free HTTPS certificate:

```bash
sudo ln -s /etc/nginx/sites-available/rag /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo certbot --nginx -d your-domain.com
```

### 7. Check it worked

```bash
curl http://localhost:8000/api/health
curl http://localhost:8000/api/plans
```

Open https://your-domain.com, sign up, and the account whose email matches
`SUPER_ADMIN_EMAIL` becomes super-admin. If Ollama is not running, chat
returns "self-hosted Ollama service is not available" instead of crashing.

## Update the live site

```bash
cd /opt/RAG-with-AIAgent
git pull
cd frontend
npm run build
sudo systemctl restart rag-backend
```

## Notes

- Agent API keys are stored as SHA256 hashes; the full key is shown once.
- Secrets live only in `backend/.env`, never in code. `.env` files are
  git-ignored. Set `CORS_ORIGINS` to your real frontend origin, not `*`.
- Stripe checkout is a TODO; plan changes are manual / admin upgrades.
