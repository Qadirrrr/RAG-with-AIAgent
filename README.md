# RAG AI Agent

Self-hosted AI chatbot platform that answers from your uploaded documents.
Embed it on a website with the chat widget. Ollama-only: no OpenAI/Gemini, no Docker.
- Document chatbots that understand English and Roman Urdu questions and answer in the same language
- Suggested questions, lead capture, and conversation history
- Website widget and REST API
**Stack:** React 18, Vite 6, Tailwind CSS 3, FastAPI, LangChain, ChromaDB, PostgreSQL, Ollama (default `qwen2.5:7b` + `bge-m3`; for best accuracy on a 16 GB server, use `qwen2.5:14b` + `bge-m3`).
**Requirements:** Ubuntu 22.04/24.04, 2 vCPU, 8 GB RAM minimum for `qwen2.5:7b` (16 GB recommended for `qwen2.5:14b`), 40 GB disk, and a domain pointed to the server. Replace `your-domain.com` below with your domain.

## Deploy
**1. Install software**
```bash
sudo apt update && sudo apt install -y python3.12 python3.12-venv python3-pip nginx postgresql certbot python3-certbot-nginx curl git
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash - && sudo apt install -y nodejs
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:7b && ollama pull bge-m3
```
**2. Create the database**
```bash
sudo -u postgres psql -c "CREATE DATABASE rag_saas;"
sudo -u postgres psql -c "CREATE USER rag WITH PASSWORD 'change-me';"
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE rag_saas TO rag;"
```
**3. Clone and configure**
```bash
sudo git clone https://github.com/Qadirrrr/RAG-with-AIAgent.git /opt/RAG-with-AIAgent && cd /opt/RAG-with-AIAgent
cp backend/.env.example backend/.env
nano backend/.env
```
Set these values in `backend/.env` (generate `JWT_SECRET` with `openssl rand -hex 32`):
```env
DATABASE_URL=postgresql+psycopg2://rag:change-me@localhost:5432/rag_saas
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=qwen2.5:7b
JWT_SECRET=replace-with-a-long-random-secret
SUPER_ADMIN_EMAIL=you@example.com
CORS_ORIGINS=https://your-domain.com
```
For a 16 GB accuracy setup, first run `ollama pull qwen2.5:14b`, then set `OLLAMA_MODEL=qwen2.5:14b` and select that model for existing chatbots.
**4. Install the backend and create its service**
```bash
cd /opt/RAG-with-AIAgent/backend
python3.12 -m venv ../.venv
../.venv/bin/pip install -r requirements.txt
```
Create `/etc/systemd/system/rag-backend.service`:
```ini
[Unit]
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
Start the service:
```bash
sudo systemctl daemon-reload
sudo systemctl enable rag-backend
sudo systemctl start rag-backend
sudo systemctl status rag-backend
```
**5. Build the frontend**
```bash
cd /opt/RAG-with-AIAgent/frontend
npm install
echo "VITE_API_BASE_URL=https://your-domain.com" > .env
npm run build
```
**6. Configure Nginx and HTTPS**
Create `/etc/nginx/sites-available/rag`:
```nginx
server { listen 80; server_name your-domain.com;
    root /opt/RAG-with-AIAgent/frontend/dist; index index.html;
    location / { try_files $uri $uri/ /index.html; }
    location /api/ { proxy_pass http://127.0.0.1:8000; proxy_set_header Host $host; proxy_set_header X-Real-IP $remote_addr; }
}
```
Enable Nginx, open the firewall, and get the HTTPS certificate:
```bash
sudo ln -s /etc/nginx/sites-available/rag /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp
sudo certbot --nginx -d your-domain.com
```
**7. Verify, then open `https://your-domain.com`**
```bash
curl http://localhost:8000/api/health
```
## Update
```bash
cd /opt/RAG-with-AIAgent
git pull
cd frontend
npm run build
sudo systemctl restart rag-backend
```
