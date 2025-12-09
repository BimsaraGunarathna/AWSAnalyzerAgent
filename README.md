# CloudSentinel - AWS FinOps Cost & Hygiene Pipeline

An on-premise AWS FinOps agent that provides weekly cost analysis and hygiene reporting with AI-powered insights.

## Features

- **Weekly Cost Comparison Reports** - AI-generated analysis comparing current vs previous week spend
- **Waste Detection** - Identifies stopped EC2 instances, unattached EBS volumes, unused Elastic IPs
- **Multi-Account Support** - Cross-account access via STS AssumeRole
- **Model Agnostic** - Swap AI models without losing historical data
- **Audit Ready** - SQL-queryable data for compliance auditing
- **Budget Controlled** - $50/month LiteLLM budget cap

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        CloudSentinel Stack                          │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────────────┐  │
│  │    Kestra    │───▶│   LiteLLM    │───▶│   Anthropic/OpenAI   │  │
│  │ Orchestrator │    │   AI Proxy   │    │        APIs          │  │
│  └──────┬───────┘    └──────────────┘    └──────────────────────┘  │
│         │                                                           │
│         ▼                                                           │
│  ┌──────────────┐    ┌──────────────┐                              │
│  │  PostgreSQL  │◀───│   Python     │───▶  AWS Cost Explorer      │
│  │   finops_db  │    │   Scripts    │───▶  AWS EC2/EBS APIs       │
│  └──────────────┘    └──────────────┘                              │
│         │                                                           │
│         ▼                                                           │
│  ┌──────────────┐                                                  │
│  │  Open WebUI  │  ◀── View Reports                                │
│  └──────────────┘                                                  │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
          ┌─────────────────────────────────────────┐
          │         AWS Member Accounts             │
          │  ┌─────────┐  ┌─────────┐  ┌─────────┐  │
          │  │ Acct A  │  │ Acct B  │  │ Acct C  │  │
          │  │ Auditor │  │ Auditor │  │ Auditor │  │
          │  │  Role   │  │  Role   │  │  Role   │  │
          │  └─────────┘  └─────────┘  └─────────┘  │
          └─────────────────────────────────────────┘
```

## Prerequisites

- Docker & Docker Compose
- AWS account(s) with Cost Explorer enabled
- Terraform (for IAM setup)
- Anthropic and/or OpenAI API keys

## Quick Start

### 1. Clone and Configure

```bash
# Clone the repository
git clone <repository-url>
cd AWSCostAnalyserAgent

# Copy environment template
cp .env.example .env

# Edit .env with your credentials
# Required: POSTGRES_PASSWORD, ANTHROPIC_API_KEY or OPENAI_API_KEY
# Required: AWS credentials and account IDs
```

### 2. Deploy AWS IAM (Terraform)

```bash
cd terraform

# Initialize Terraform
terraform init

# Review the plan
terraform plan

# Apply IAM resources
terraform apply

# Note the outputs for kestra_access_key_id
# Store kestra_secret_access_key securely
terraform output -raw kestra_secret_access_key
```

### 3. Start the Stack

```bash
# Return to project root
cd ..

# Start all services
docker compose up -d

# Verify all containers are running
docker compose ps
```

### 4. Verify Installation

```bash
# Check PostgreSQL initialization
docker exec -it kestra-postgres psql -U kestra -d finops_data -c '\dt'

# Access Kestra UI
open http://localhost:8080

# Access Open WebUI
open http://localhost:3000
```

### 5. Run Your First Flow

1. Open Kestra UI at http://localhost:8080
2. Navigate to Flows > cloudsentinel.finops
3. Find `finops-daily-ingest` and click "Execute"
4. Monitor execution progress

## Services

| Service | Port | Purpose |
|---------|------|---------|
| Kestra | 8080 | Workflow orchestration UI |
| PostgreSQL | 5432 | Data storage (finops_data) |
| LiteLLM | 4000 | AI proxy with budget control |
| Open WebUI | 3000 | View generated reports |

## Scheduled Flows

| Flow | Schedule | Purpose |
|------|----------|---------|
| `finops-daily-ingest` | Daily 2 AM UTC | Fetch & store AWS data |
| `finops-weekly-report` | Monday 8 AM UTC | Generate AI report |

## Configuration

### Environment Variables (.env)

```bash
# PostgreSQL
POSTGRES_USER=kestra
POSTGRES_PASSWORD=<secure-password>

# AWS
AWS_ACCESS_KEY_ID=<from-terraform>
AWS_SECRET_ACCESS_KEY=<from-terraform>
AWS_EXTERNAL_ID=<your-external-id>
MEMBER_ACCOUNT_IDS=123456789012,234567890123

# AI
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-...
```

### Budget Control (config/litellm-config.yaml)

The default budget is $50/month. To modify:

```yaml
litellm_settings:
  max_budget: 50.00
  budget_duration: monthly
```

## User Stories

### US1: FinOps Manager - Weekly Cost Report

- View weekly cost comparison in Open WebUI
- See spend trends across all AWS accounts
- Get actionable waste recommendations

### US2: Architect - Model Swap

- Change AI model without data loss
- Regenerate historical reports with different models
- Use `finops-backfill` flow for regeneration

### US3: Auditor - Compliance Queries

- Query PostgreSQL directly for raw data
- Export to CSV using `scripts/export_audit_data.py`
- See `docs/audit-queries.md` for SQL examples

## Documentation

- [Audit Queries](docs/audit-queries.md) - SQL queries for compliance
- [Backup & Restore](docs/backup-restore.md) - Data management
- [Troubleshooting](docs/troubleshooting.md) - Common issues

## Project Structure

```
.
├── config/
│   ├── litellm-config.yaml     # AI proxy configuration
│   ├── kestra-application.yml  # Kestra settings
│   └── prompts/                # AI prompt templates
├── docs/                       # Documentation
├── flows/                      # Kestra workflow definitions
├── postgres-init/              # Database initialization
├── scripts/                    # Python scripts
├── terraform/                  # AWS IAM infrastructure
├── docker-compose.yml          # Service definitions
└── .env.example                # Environment template
```

## Security

- **Zero Trust**: Single IAM user with only `sts:AssumeRole` permission
- **Cross-Account**: KestraAuditorRole in each member account
- **Read-Only**: All AWS permissions are read-only
- **External ID**: Additional STS security for role assumption
- **Budget Cap**: LiteLLM enforces $50/month limit

## License

[Your License Here]

## Constitution

This project follows the CloudSentinel Constitution:

1. **Security First** - Read-only, zero trust
2. **Single-File Deployment** - docker-compose.yml
3. **Cost Guardrails** - LiteLLM budget cap
4. **Configuration as Code** - YAML/Terraform
5. **Tech Stack Mandate** - Kestra, LiteLLM, Open WebUI, PostgreSQL
6. **Model Agnosticism & Data Sovereignty** - Data stored before AI processing
