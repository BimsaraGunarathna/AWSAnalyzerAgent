# CloudSentinel Service Access Guide

Quick reference for accessing all deployed services.

## Service URLs

| Service | URL | Purpose |
|---------|-----|---------|
| Kestra | http://localhost:8080 | Workflow orchestration UI |
| Open WebUI | http://localhost:3000 | Chat interface for reports |
| LiteLLM | http://localhost:4000 | AI proxy API |
| PostgreSQL | localhost:5432 | Database |

---

## Kestra (Workflow Orchestrator)

**URL**: http://localhost:8080

### First-Time Setup

1. Open http://localhost:8080
2. You'll see the setup wizard:
   - **Create your account**: Enter username, email, password
   - **Validate Configuration**: Click "Yes, it's valid"
   - **Tell us more**: Optional survey (can skip)
   - **Start Kestra UI**: Click to launch

### Subsequent Logins

1. Open http://localhost:8080
2. Enter the username/password you created during setup

### Flows (Auto-Synced)

Flows are **automatically loaded** from the `flows/` directory on startup. No manual import needed!

The following flows are pre-configured:
- `cloudsentinel.finops / finops-daily-ingest` - Daily AWS data fetch
- `cloudsentinel.finops / finops-weekly-report` - Weekly AI report
- `cloudsentinel.finops / finops-backfill` - Regenerate historical reports

**Note**: Flow files use the naming convention `main_<namespace>.<flow_id>.yml` for auto-sync.

### Script Files (Namespace Storage)

Python scripts and prompt templates are automatically synced to Kestra's namespace storage on container startup. This allows flows to use `{{ read('scripts/...') }}` to embed script content.

If you update scripts after startup, re-sync with:
```bash
./scripts/sync-namespace-files.sh
# Or restart: docker compose restart kestra
```

### Running a Flow

1. Navigate to **Flows** > **cloudsentinel.finops**
2. Select a flow (e.g., `finops-daily-ingest`)
3. Click **Execute** (play button)
4. Optionally modify input parameters
5. Click **Execute** to run

---

## Open WebUI (Chat Interface)

**URL**: http://localhost:3000

### First-Time Setup

1. Open http://localhost:3000
2. Click **Sign up**
3. Enter:
   - Name
   - Email
   - Password
4. Click **Create Account**

> **Note**: The first user to register becomes the admin.

### Subsequent Logins

1. Open http://localhost:3000
2. Enter email and password
3. Click **Sign in**

### Using Open WebUI

- Select a model from the dropdown (models come from LiteLLM)
- Available models:
  - `cost-analyzer` (Claude - primary)
  - `cost-analyzer-gpt` (GPT-4)
  - `cost-analyzer-fallback` (GPT-4o-mini)
- Type your message and press Enter

---

## LiteLLM (AI Proxy)

**URL**: http://localhost:4000

### API Access

LiteLLM uses API key authentication. Get your key from `.env`:

```bash
grep LITELLM_MASTER_KEY .env
```

### Testing the API

```bash
# Health check (no auth required)
curl http://localhost:4000/health/liveliness

# List models (requires auth)
curl http://localhost:4000/v1/models \
  -H "Authorization: Bearer YOUR_LITELLM_MASTER_KEY"

# Chat completion
curl http://localhost:4000/v1/chat/completions \
  -H "Authorization: Bearer YOUR_LITELLM_MASTER_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "cost-analyzer",
    "messages": [{"role": "user", "content": "Hello!"}]
  }'
```

### Admin UI

LiteLLM has a basic admin UI at http://localhost:4000/ui (requires master key).

---

## PostgreSQL (Database)

**Host**: localhost
**Port**: 5432

### Connection Details

From `.env`:
- **User**: `POSTGRES_USER` (default: `kestra`)
- **Password**: `POSTGRES_PASSWORD`
- **Databases**:
  - `kestra` - Kestra internal state
  - `finops_data` - FinOps business data

### Connect via CLI

```bash
# Connect to finops_data database
docker exec -it kestra-postgres psql -U kestra -d finops_data

# List tables
\dt

# Sample query
SELECT * FROM cost_snapshots LIMIT 5;

# Exit
\q
```

### Connect via GUI (DBeaver, pgAdmin, etc.)

| Setting | Value |
|---------|-------|
| Host | localhost |
| Port | 5432 |
| Database | finops_data |
| Username | kestra |
| Password | (from .env POSTGRES_PASSWORD) |

---

## Quick Start Checklist

1. [ ] Configure AWS credentials in `.env` (copy from `.env.example`)
2. [ ] Start services: `docker compose up -d`
3. [ ] Wait for all services to be healthy: `docker compose ps`
4. [ ] Create Kestra account at http://localhost:8080
5. [ ] Verify flows appear under `cloudsentinel.finops` namespace
6. [ ] Create Open WebUI account at http://localhost:3000
7. [ ] Test a flow execution in Kestra UI

---

## Troubleshooting

### "Cannot connect to service"

```bash
# Check if containers are running
docker ps

# Check container logs
docker logs kestra
docker logs open-webui
docker logs litellm
```

### "401 Unauthorized" in Kestra API

Kestra has basic auth enabled. Use the UI or provide credentials:

```bash
curl -u "username:password" http://localhost:8080/api/v1/flows
```

### Open WebUI shows no models

1. Verify LiteLLM is running: `docker ps | grep litellm`
2. Check Open WebUI config points to LiteLLM
3. Verify `LITELLM_MASTER_KEY` matches in both services

### Reset credentials

To reset all data and start fresh:

```bash
docker-compose down -v
docker-compose up -d
```

> **Warning**: This deletes all data including databases!
