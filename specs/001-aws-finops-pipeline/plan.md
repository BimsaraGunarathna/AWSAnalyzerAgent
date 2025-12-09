# Implementation Plan: AWS FinOps Cost & Hygiene Pipeline

**Branch**: `001-aws-finops-pipeline` | **Date**: 2025-12-09 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/001-aws-finops-pipeline/spec.md`

## Summary

Build an automated, stateful AWS cost and hygiene reporting system that persists raw metrics to PostgreSQL before AI analysis. The system follows a "Fetch-Store-Analyze" pipeline pattern using Kestra for orchestration, ensuring data sovereignty and AI model independence. Weekly reports compare stored historical data, enabling model swaps without data loss.

## Technical Context

**Language/Version**: Python 3.11+ (Boto3 for AWS, psycopg for PostgreSQL)
**Primary Dependencies**: Kestra (orchestration), LiteLLM (AI proxy), Open WebUI (chat), Boto3, psycopg2/asyncpg
**Storage**: PostgreSQL 15+ (shared instance: `kestra` db for state, `finops_data` db for business data)
**Testing**: pytest with testcontainers for integration tests
**Target Platform**: Linux server (Docker containers, on-premise deployment)
**Project Type**: Single project (Kestra flows + Python scripts + Docker Compose)
**Performance Goals**: Pipeline completes within 15 minutes for 10 AWS accounts
**Constraints**: $50/month AI budget cap enforced at LiteLLM proxy level
**Scale/Scope**: Up to 10 AWS accounts, 2 years data retention, weekly report generation

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Requirement | Compliance | Notes |
|-----------|-------------|------------|-------|
| I. Security First | Single IAM User with `sts:AssumeRole` only | ✅ PASS | Uses `KestraAuditorRole` cross-account assumption |
| I. Security First | No long-lived admin keys | ✅ PASS | STS tokens via role assumption |
| II. Single-File Deployment | All services in one `docker-compose.yml` | ✅ PASS | Kestra, Postgres, LiteLLM, Open WebUI in single compose |
| III. Cost Guardrails | All LLM calls via LiteLLM proxy | ✅ PASS | Kestra flows call LiteLLM endpoint only |
| III. Cost Guardrails | $50/month hard cap | ✅ PASS | Configured in `litellm-config.yaml` |
| IV. Configuration as Code | Workflows in YAML | ✅ PASS | Kestra flows are YAML definitions |
| IV. Configuration as Code | Infrastructure in Terraform | ✅ PASS | AWS IAM roles/policies in Terraform |
| V. Tech Stack Mandate | Kestra, LiteLLM, Open WebUI, PostgreSQL | ✅ PASS | Exact mandated stack |
| VI. Data Sovereignty | Raw data to DB before AI | ✅ PASS | Pipeline: Fetch → Store → Read → Analyze |
| VI. Data Sovereignty | Reports regenerable from DB | ✅ PASS | Historical data stored with raw JSON blobs |

**Gate Status**: ✅ ALL PRINCIPLES SATISFIED - Proceed to Phase 0

## Project Structure

### Documentation (this feature)

```text
specs/001-aws-finops-pipeline/
├── plan.md              # This file
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output (API schemas)
├── checklists/          # Quality validation
└── tasks.md             # Phase 2 output (/speckit.tasks command)
```

### Source Code (repository root)

```text
# Infrastructure
docker-compose.yml           # Single-file deployment (Kestra, Postgres, LiteLLM, Open WebUI)
.env.example                 # Environment variables template

# Kestra Flows
flows/
├── finops-daily-ingest.yml  # Daily AWS data fetch and store
├── finops-weekly-report.yml # Weekly comparison report generation
└── finops-backfill.yml      # Re-generate reports from historical data

# Python Scripts (called by Kestra)
scripts/
├── fetch_aws_costs.py       # Boto3: Cost Explorer + EC2 API calls
├── store_metrics.py         # Insert/upsert to finops_data.cost_snapshots
├── query_history.py         # Select current + historical data for comparison
├── generate_report.py       # Call LiteLLM, format Markdown
└── publish_to_webui.py      # Upload report to Open WebUI

# Terraform (AWS IAM)
terraform/
├── main.tf                  # Provider and backend config
├── iam-auditor-role.tf      # KestraAuditorRole per member account
├── iam-kestra-user.tf       # Single IAM user with sts:AssumeRole
└── variables.tf             # Account IDs, role names

# Configuration
config/
├── litellm-config.yaml      # Model routing, budget caps
├── kestra-application.yml   # Kestra server config
└── openwebui-config.json    # Open WebUI settings

# Tests
tests/
├── integration/
│   ├── test_pipeline_e2e.py # Full Fetch→Store→Analyze cycle
│   └── test_db_queries.py   # Historical data retrieval
└── unit/
    ├── test_fetch_aws.py    # Mock Boto3 responses
    └── test_store_metrics.py # DB insertion logic
```

**Structure Decision**: Single project with Kestra-centric architecture. Python scripts are stateless workers invoked by Kestra flow steps. All state lives in PostgreSQL. No separate frontend/backend - Open WebUI serves as the user interface.

## Complexity Tracking

> No violations requiring justification. Design adheres to all constitution principles.

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| N/A | N/A | N/A |
