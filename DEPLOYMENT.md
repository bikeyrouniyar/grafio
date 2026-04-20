# Grafio Deployment Guide

## Architecture

```
Developer's machine              Shared server
┌─────────────────┐             ┌──────────────────────┐
│ VS Code          │             │ Grafio daemon       │
│  └─ Claude Code  │             │  ├─ FastAPI :9742    │
│      └─ MCP ─────┼──HTTP──────►│  ├─ SQLite DB        │
│         bridge   │             │  ├─ File watchers     │
│  (grafio-mcp)   │             │  └─ Git access        │
└─────────────────┘             └──────────────────────┘
```

- **MCP bridge** (`grafio-mcp`): runs on each developer's machine, talks stdio to Claude Code
- **Daemon** (`grafio serve`): runs on a shared server, holds the index, serves API on port 9742

## Option A: Shared server (recommended for teams)

### Step 1 — Provision a server

Any Linux server with:
- Python 3.12+
- Git access to your repos (clone or mount)
- 2GB RAM minimum (4GB for large repos)
- SSD storage for the SQLite database

Examples: EC2 `t3.medium`, GCP `e2-medium`, any internal VM, Docker container.

### Step 2 — Install Grafio on the server

```bash
# Clone
git clone https://github.com/your-org/grafio.git /opt/grafio
cd /opt/grafio

# Create venv and install
python3 -m venv .venv
.venv/bin/pip install -e .

# Build MCP server (for npm publishing)
cd mcp-server && npm install && npm run build && cd ..
```

### Step 3 — Clone your repos on the server

```bash
mkdir -p /opt/repos
git clone git@github.com:your-org/nim-saver-uservice.git /opt/repos/nim-saver-uservice
git clone git@github.com:your-org/nim-inv-common.git /opt/repos/nim-inv-common
# Add more repos as needed
```

### Step 4 — Initial index

```bash
cd /opt/grafio

# Index each repo
.venv/bin/grafio index --repo-id nim-saver-uservice --root /opt/repos/nim-saver-uservice
.venv/bin/grafio index --repo-id nim-inv-common --root /opt/repos/nim-inv-common
```

### Step 5 — Run the daemon as a systemd service

Create `/etc/systemd/system/grafio.service`:

```ini
[Unit]
Description=Grafio Code Intelligence Daemon
After=network.target

[Service]
Type=simple
User=grafio
WorkingDirectory=/opt/grafio
ExecStart=/opt/grafio/.venv/bin/grafio serve --host 0.0.0.0 --port 9742
Restart=always
RestartSec=5
Environment=GRAFIO_SERVER__DB_PATH=/opt/grafio/data/grafio.db

[Install]
WantedBy=multi-user.target
```

```bash
# Create user and data directory
sudo useradd -r -s /bin/false grafio
sudo mkdir -p /opt/grafio/data
sudo chown -R grafio:grafio /opt/grafio

# Enable and start
sudo systemctl daemon-reload
sudo systemctl enable grafio
sudo systemctl start grafio

# Check status
sudo systemctl status grafio
curl http://localhost:9742/health
```

### Step 6 — Keep repos fresh (cron git pull)

Create `/etc/cron.d/grafio-sync`:

```cron
# Pull latest code every 15 minutes
*/15 * * * * grafio cd /opt/repos/nim-saver-uservice && git pull --quiet 2>/dev/null
*/15 * * * * grafio cd /opt/repos/nim-inv-common && git pull --quiet 2>/dev/null
```

The file watcher (built into `grafio serve`) will detect changes after each `git pull` and auto-reindex.

### Step 7 — Publish the MCP bridge to npm (one-time)

```bash
cd /opt/grafio/mcp-server
npm publish
```

Or for private registry:
```bash
npm publish --registry https://npm.your-org.com
```

### Step 8 — Developer setup (each team member)

Each developer runs once:

```bash
# Install the MCP bridge
npm install -g grafio-mcp

# Configure Claude Code (replace with your server URL)
GRAFIO_URL=http://grafio.internal:9742 bash setup-mcp.sh
```

Or manually create `~/.claude/.mcp.json`:

```json
{
  "mcpServers": {
    "grafio": {
      "command": "grafio-mcp",
      "env": {
        "GRAFIO_URL": "http://grafio.internal:9742"
      }
    }
  }
}
```

Then restart Claude Code. Done — `/mcp` shows grafio with 6 tools.

### Step 9 — Add new repos

```bash
# On the server
cd /opt/repos
git clone git@github.com:your-org/new-repo.git

# Index it (from any machine that can reach the server)
curl -X POST http://grafio.internal:9742/index/start \
  -H 'Content-Type: application/json' \
  -d '{"repo_id": "new-repo", "root_path": "/opt/repos/new-repo"}'
```

Or any developer can trigger it from Claude Code:
> "Check grafio status for new-repo with rootPath /opt/repos/new-repo"

---

## Option B: Docker deployment

### Dockerfile

```dockerfile
FROM python:3.12-slim

RUN apt-get update && apt-get install -y git && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml .
COPY src/ src/

RUN pip install -e .

# Data directory for SQLite DB
RUN mkdir -p /data
ENV GRAFIO_SERVER__DB_PATH=/data/grafio.db

# Repos mount point
RUN mkdir -p /repos

EXPOSE 9742

CMD ["grafio", "serve", "--host", "0.0.0.0", "--port", "9742"]
```

### docker-compose.yml

```yaml
version: '3.8'
services:
  grafio:
    build: .
    ports:
      - "9742:9742"
    volumes:
      - grafio-data:/data
      - /path/to/repos:/repos:ro
    restart: unless-stopped

volumes:
  grafio-data:
```

```bash
docker compose up -d
```

---

## Option C: Local development (single developer)

No server needed. Everything runs on your machine.

```bash
# Install
cd /path/to/grafio
python3 -m venv .venv
.venv/bin/pip install -e .
cd mcp-server && npm install && npm run build && cd ..

# Start daemon (watches all indexed repos automatically)
.venv/bin/grafio serve

# Index your repos
.venv/bin/grafio index --repo-id my-project --root /path/to/my-project

# Setup Claude Code
bash setup-mcp.sh
```

---

## Monitoring

### Health check
```bash
curl http://grafio.internal:9742/health
```

### Index status per repo
```bash
curl http://grafio.internal:9742/index/status/nim-saver-uservice
```

### Logs (systemd)
```bash
sudo journalctl -u grafio -f
```

### Database size
```bash
ls -lh /opt/grafio/data/grafio.db
```

Typical sizes:
- 150 files → ~5 MB
- 800 files → ~25 MB
- 5000 files → ~150 MB

---

## Security notes

- The daemon has **no authentication**. Run it on a private network or behind a reverse proxy.
- The daemon has **read access** to source code on disk. Don't expose port 9742 to the internet.
- For production: add nginx reverse proxy with basic auth or mTLS.
