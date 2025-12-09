# Quickstart: CloudSentinel AWS FinOps Pipeline

**Date**: 2025-12-09
**Branch**: `001-aws-finops-pipeline`
**Time to Deploy**: ~15 minutes

## Prerequisites

- Docker & Docker Compose installed
- AWS account(s) with Cost Explorer enabled
- API keys for at least one LLM provider (Anthropic or OpenAI)

---

## Step 1: Clone and Configure

```bash
# Clone the repository
git clone <repository-url>
cd cloudsentinel

# Copy environment template
cp .env.example .env
```

Edit `.env` with your configuration:

```bash
# AWS Credentials (IAM user with sts:AssumeRole only)
AWS_ACCESS_KEY_ID=AKIA...
AWS_SECRET_ACCESS_KEY=...
AWS_REGION=us-east-1

# Target AWS Accounts (comma-separated)
AWS_ACCOUNT_IDS=123456789012,234567890123

# PostgreSQL
POSTGRES_USER=kestra
POSTGRES_PASSWORD=<generate-strong-password>

# LiteLLM
LITELLM_MASTER_KEY=<generate-strong-key>
ANTHROPIC_API_KEY=sk-ant-...    # Optional: for Claude
OPENAI_API_KEY=sk-...           # Optional: for GPT

# Open WebUI
OPENWEBUI_SECRET_KEY=<generate-strong-key>
```

---

## Step 2: Deploy AWS IAM Roles (Terraform)

```bash
cd terraform

# Initialize Terraform
terraform init

# Review the plan
terraform plan -var="management_account_id=YOUR_MGMT_ACCOUNT"

# Apply (creates KestraAuditorRole in each target account)
terraform apply
```

This creates:
- `KestraAuditorRole` in each member account (read-only access)
- Trust policy allowing your IAM user to assume the role

---

## Step 3: Start the Stack

```bash
# Return to root directory
cd ..

# Start all services
docker compose up -d

# Verify all containers are running
docker compose ps
```

Expected output:
```
NAME                STATUS
kestra              running
kestra-postgres     running
litellm             running
open-webui          running
```

---

## Step 4: Access the UIs

| Service | URL | Purpose |
|---------|-----|---------|
| Kestra | http://localhost:8080 | Flow management & execution logs |
| LiteLLM | http://localhost:4000/ui | Budget monitoring & model config |
| Open WebUI | http://localhost:3000 | Chat interface for reports |

---

## Step 5: Run Your First Pipeline

### Option A: Manual Trigger (Recommended for first run)

1. Open Kestra UI: http://localhost:8080
2. Navigate to Flows → `cloudsentinel` namespace
3. Select `finops-daily-ingest`
4. Click "Execute" → "Submit"
5. Watch the execution logs

### Option B: Wait for Scheduled Run

The daily ingest runs automatically at 2 AM UTC.
The weekly report generates every Monday at 8 AM UTC.

---

## Step 6: Verify Data Storage

Connect to PostgreSQL and check the data:

```bash
# Connect to the database
docker compose exec kestra-postgres psql -U kestra -d finops_data

# Check cost snapshots
SELECT scan_date, account_id, total_spend
FROM cost_snapshots
ORDER BY scan_date DESC
LIMIT 5;

# Check waste metrics
SELECT scan_date, resource_type, COUNT(*)
FROM waste_metrics
GROUP BY scan_date, resource_type;

# Exit psql
\q
```

---

## Step 7: View Reports in Open WebUI

1. Open http://localhost:3000
2. Log in (first user becomes admin)
3. Look for uploaded reports in the "finops-reports" collection
4. Ask questions like:
   - "What was our spend last week?"
   - "Which accounts have the most waste?"
   - "Compare EC2 costs month over month"

---

## Troubleshooting

### AWS Authentication Errors

```bash
# Check if role assumption works
aws sts assume-role \
  --role-arn arn:aws:iam::123456789012:role/KestraAuditorRole \
  --role-session-name test \
  --external-id cloudsentinel
```

### Database Connection Issues

```bash
# Check PostgreSQL logs
docker compose logs kestra-postgres

# Test connection
docker compose exec kestra-postgres pg_isready
```

### LiteLLM Budget Errors

```bash
# Check current spend
curl http://localhost:4000/budget/info \
  -H "Authorization: Bearer $LITELLM_MASTER_KEY"
```

### Kestra Flow Failures

1. Check Kestra UI → Executions
2. Click on failed execution
3. Expand task logs for error details

---

## Common Operations

### Regenerate a Report with Different Model

```bash
# Via Kestra UI: Execute finops-backfill flow with inputs:
# - start_date: 2025-11-01
# - end_date: 2025-11-30
# - model_override: gpt-4o-mini
```

### Export Cost Data

```bash
docker compose exec kestra-postgres psql -U kestra -d finops_data -c \
  "COPY (SELECT * FROM cost_snapshots WHERE scan_date >= '2025-01-01')
   TO STDOUT WITH CSV HEADER" > costs_2025.csv
```

### Backup the Database

```bash
docker compose exec kestra-postgres pg_dump -U kestra finops_data > backup.sql
```

---

## Architecture Diagram

```text
┌─────────────────────────────────────────────────────────────────┐
│                        docker-compose.yml                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐         │
│  │   Kestra    │───►│  PostgreSQL │◄───│   LiteLLM   │         │
│  │   :8080     │    │   :5432     │    │   :4000     │         │
│  └──────┬──────┘    │             │    └──────┬──────┘         │
│         │           │  ┌────────┐ │           │                 │
│         │           │  │ kestra │ │           │                 │
│         │           │  │   db   │ │           │                 │
│         │           │  ├────────┤ │           │                 │
│         │           │  │finops_ │ │           │                 │
│         │           │  │ data   │ │           │                 │
│         │           │  └────────┘ │           │                 │
│         │           └─────────────┘           │                 │
│         │                                     │                 │
│         ▼                                     ▼                 │
│  ┌─────────────┐                     ┌─────────────┐           │
│  │ Python      │                     │  Claude /   │           │
│  │ Scripts     │                     │  GPT API    │           │
│  └──────┬──────┘                     └─────────────┘           │
│         │                                                       │
│         │         ┌─────────────┐                              │
│         └────────►│ Open WebUI  │                              │
│                   │   :3000     │                              │
│                   └─────────────┘                              │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
                            │
                            │ STS AssumeRole
                            ▼
                    ┌───────────────┐
                    │  AWS Accounts │
                    │  (read-only)  │
                    └───────────────┘
```

---

## Next Steps

1. **Customize Report Prompts**: Edit `config/prompts/weekly-report.md`
2. **Add More Accounts**: Update `AWS_ACCOUNT_IDS` and run Terraform
3. **Adjust Budget**: Edit `config/litellm-config.yaml` → `max_budget`
4. **Enable Alerts**: Configure Kestra notifications for failed flows

---

## Support

- **Logs**: `docker compose logs -f <service-name>`
- **Kestra Docs**: https://kestra.io/docs
- **LiteLLM Docs**: https://docs.litellm.ai
- **Open WebUI Docs**: https://docs.openwebui.com
