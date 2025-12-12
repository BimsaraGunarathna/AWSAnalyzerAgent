# Tasks: AWS FinOps Cost & Hygiene Pipeline

**Input**: Design documents from `/specs/001-aws-finops-pipeline/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: Manual validation tasks included per user request.

**Organization**: Tasks grouped by functional area, mapped to user stories for traceability.

## Format: `[ID] [P?] [Story?] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

```text
# Infrastructure
docker-compose.yml
.env.example
postgres-init/init.sql

# Kestra Flows (auto-synced on docker compose up)
# File naming: main_<namespace>.<flow_id>.yml
flows/
├── main_cloudsentinel.finops.finops-daily-ingest.yml
├── main_cloudsentinel.finops.finops-weekly-report.yml
└── main_cloudsentinel.finops.finops-backfill.yml

# Python Scripts
scripts/
├── db_helper.py
├── fetch_aws_costs.py
├── store_metrics.py
├── query_history.py
├── generate_report.py
└── publish_to_webui.py

# Terraform
terraform/
├── main.tf
├── iam-auditor-role.tf
├── iam-kestra-user.tf
└── variables.tf

# Configuration
config/
├── litellm-config.yaml
└── kestra-application.yml
```

---

## Phase 1: Database Initialization

**Purpose**: Create PostgreSQL schema for FinOps data with raw JSON storage for future-proofing.

- [x] T001 Create postgres-init directory structure at postgres-init/
- [x] T002 Create database initialization script in postgres-init/init.sql with:
  - `finops_data` database creation
  - `cost_snapshots` table with JSONB `raw_response` column
  - `waste_metrics` table with JSONB `raw_response` column
  - `analysis_reports` table for AI-generated reports
  - All indexes and constraints from data-model.md
  - `updated_at` trigger function

**Checkpoint**: SQL script ready for Docker Compose volume mount

---

## Phase 2: Infrastructure & Configuration

**Purpose**: Docker Compose stack and AWS IAM infrastructure (Terraform)

### Docker Compose Stack

- [x] T003 Create .env.example with all required environment variables
- [x] T004 Create docker-compose.yml with services:
  - `kestra-postgres` (PostgreSQL 15+, mounts postgres-init/init.sql)
  - `kestra` (Kestra orchestrator, depends on postgres)
  - `litellm` (AI proxy with budget caps)
  - `open-webui` (Chat UI for reports)
- [x] T005 [P] Create config/litellm-config.yaml with:
  - Model routing (cost-analyzer alias)
  - $50/month budget cap
  - Fallback model configuration
- [x] T006 [P] Create config/kestra-application.yml for Kestra server settings

### Terraform AWS IAM

- [x] T007 [P] Create terraform/main.tf with AWS provider and backend config
- [x] T008 [P] Create terraform/variables.tf with account IDs and role names
- [x] T009 Create terraform/iam-kestra-user.tf for single IAM user with sts:AssumeRole only
- [x] T010 Create terraform/iam-auditor-role.tf for KestraAuditorRole in member accounts

**Checkpoint**: `docker compose up -d` starts all services; Terraform plan succeeds

---

## Phase 3: Data Access Layer (DAL)

**Purpose**: Python helper module for database operations (used by all Kestra flows)

- [x] T011 Create scripts/db_helper.py with:
  - `get_connection()` function using psycopg2
  - Connection pooling configuration
  - Environment variable handling (POSTGRES_HOST, POSTGRES_USER, etc.)
- [x] T012 Implement `save_snapshot(account_id, scan_date, data)` function in scripts/db_helper.py:
  - Upsert logic (INSERT ... ON CONFLICT UPDATE)
  - Stores raw JSON in `raw_response` column
  - Returns success/failure status
- [x] T013 Implement `get_historical_trend(account_id, days=7)` function in scripts/db_helper.py:
  - Queries cost_snapshots for date range
  - Returns list of daily records with totals
  - Supports comparison queries (current vs previous period)
- [x] T014 Implement `save_waste_metric(account_id, scan_date, resource_type, resource_id, data)` in scripts/db_helper.py
- [x] T015 Implement `save_analysis_report(report_date, period_start, period_end, model_used, markdown)` in scripts/db_helper.py

**Checkpoint**: DAL functions can be imported and tested standalone

---

## Phase 4: User Story 1 - Weekly Cost Comparison Report (Priority: P1) 🎯 MVP

**Goal**: FinOps Manager receives weekly report comparing current vs previous week costs from stored data.

**Independent Test**: Run flow twice with sample data, verify report shows accurate delta.

### Kestra Workflow Tasks

#### Task A: Fetch AWS Data

- [x] T016 [US1] Create scripts/fetch_aws_costs.py with:
  - Boto3 Cost Explorer API calls (ce:GetCostAndUsage)
  - STS AssumeRole for cross-account access
  - Returns structured cost data per account
  - Error handling for auth failures and rate limits
- [x] T017 [P] [US1] Create scripts/fetch_waste_metrics.py with:
  - EC2 DescribeInstances for unused instances
  - EC2 DescribeVolumes for unattached EBS
  - Returns structured waste data

#### Task B: Persist Raw Data

- [x] T018 [US1] Create scripts/store_metrics.py that:
  - Imports db_helper functions
  - Calls `save_snapshot()` for each account's cost data
  - Calls `save_waste_metric()` for each waste item
  - Logs success/failure per account
  - **CRITICAL**: Commits data BEFORE any AI processing

#### Task C: Query Historical Context

- [x] T019 [US1] Create scripts/query_history.py that:
  - Calls `get_historical_trend()` for current week
  - Calls `get_historical_trend()` for previous week
  - Computes week-over-week deltas
  - Returns comparison JSON payload

#### Task D: Generate AI Report

- [x] T020 [US1] Create scripts/generate_report.py that:
  - Constructs prompt with current data + historical context
  - Calls LiteLLM API (http://litellm:4000/chat/completions)
  - Handles budget exceeded errors gracefully
  - Returns Markdown report content
  - Computes prompt_hash for reproducibility
- [x] T021 [P] [US1] Create config/prompts/weekly-report.md with system prompt template

#### Task E: Publish to Open WebUI

- [x] T022 [US1] Create scripts/publish_to_webui.py that:
  - Uploads Markdown to Open WebUI API
  - Adds to "finops-reports" collection
  - Returns file_id for tracking
- [x] T023 [US1] Implement `save_analysis_report()` call in publish flow to persist report metadata

### Kestra Flow Definition

- [x] T024 [US1] Create flows/finops-daily-ingest.yml with:
  - Schedule trigger (0 2 * * * - daily at 2 AM)
  - Task: fetch_aws_costs.py
  - Task: fetch_waste_metrics.py (parallel with above)
  - Task: store_metrics.py (depends on fetch tasks)
  - Error handling and logging
- [x] T025 [US1] Create flows/finops-weekly-report.yml with:
  - Schedule trigger (0 8 * * 1 - Monday 8 AM)
  - Task: query_history.py
  - Task: generate_report.py (depends on query)
  - Task: publish_to_webui.py (depends on generate)
  - Task: save report to analysis_reports table

**Checkpoint**: US1 complete - Weekly report generates from stored data

---

## Phase 5: User Story 2 - AI Model Swap Without Data Loss (Priority: P2)

**Goal**: Architect can swap AI model via config and regenerate reports from historical DB data.

**Independent Test**: Change model in litellm-config.yaml, run backfill flow, verify new model output.

- [x] T026 [US2] Create flows/finops-backfill.yml with:
  - Manual trigger (no schedule)
  - Input parameters: start_date, end_date, model_override
  - Task: query historical data for date range
  - Task: call generate_report.py with model_override
  - Task: save new report (preserves original)
- [x] T027 [US2] Add model_override parameter support to scripts/generate_report.py
- [x] T028 [US2] Update config/litellm-config.yaml to support multiple model aliases:
  - `cost-analyzer` (default: Claude)
  - `cost-analyzer-gpt` (GPT-4)
  - `cost-analyzer-llama` (Llama)

**Checkpoint**: US2 complete - Historical reports regenerable with different models

---

## Phase 6: User Story 3 - Compliance Audit Trail (Priority: P3)

**Goal**: Auditor can query DB directly for cost/waste records without AI.

**Independent Test**: Run SQL queries against finops_data to retrieve historical records.

- [x] T029 [US3] Create docs/audit-queries.md with example SQL queries:
  - Daily spend by account for date range
  - Waste metrics summary
  - Month-over-month comparison
- [x] T030 [US3] Add database indexes optimization in postgres-init/init.sql for audit query performance
- [x] T031 [US3] Create scripts/export_audit_data.py for CSV export functionality

**Checkpoint**: US3 complete - Auditor can query DB independently of AI

---

## Phase 7: Validation

**Purpose**: End-to-end verification that system works as designed

### Manual Validation Steps

- [x] T032 Run `docker compose up -d` and verify all 4 containers start
- [x] T033 Verify PostgreSQL init: `docker exec -it kestra-postgres psql -U kestra -d finops_data -c '\dt'`
- [ ] T034 Trigger finops-daily-ingest flow manually in Kestra UI
- [ ] T035 Verify data persisted: `docker exec -it kestra-postgres psql -U kestra -d finops_data -c 'SELECT * FROM cost_snapshots LIMIT 5'`
- [ ] T036 Trigger finops-weekly-report flow manually
- [ ] T037 Verify Open WebUI has report in finops-reports collection
- [ ] T038 Test AI failure resilience: Stop litellm container, run ingest, verify data still saved
- [ ] T039 Test model swap: Change litellm-config.yaml, run backfill flow

**Checkpoint**: All validation tests pass

---

## Phase 8: Documentation

**Purpose**: Operational documentation for production use

- [x] T040 [P] Create docs/backup-restore.md documenting:
  - PostgreSQL volume location (kestra_db_data)
  - Backup command: `docker exec kestra-postgres pg_dump -U kestra finops_data > backup.sql`
  - Restore command: `cat backup.sql | docker exec -i kestra-postgres psql -U kestra -d finops_data`
  - Volume backup for disaster recovery
- [x] T041 [P] Create docs/troubleshooting.md with common issues and solutions
- [x] T042 Update README.md with quickstart instructions and architecture diagram

**Checkpoint**: Documentation complete for operations handoff

---

## Dependencies & Execution Order

### Phase Dependencies

```text
Phase 1: Database Init
    ↓
Phase 2: Infrastructure (Docker + Terraform)
    ↓
Phase 3: Data Access Layer
    ↓
Phase 4: User Story 1 (P1) ← MVP
    ↓
Phase 5: User Story 2 (P2)
    ↓
Phase 6: User Story 3 (P3)
    ↓
Phase 7: Validation
    ↓
Phase 8: Documentation
```

### User Story Dependencies

| Story | Depends On | Can Start After |
|-------|------------|-----------------|
| US1 (P1) | Phase 1-3 | DAL complete |
| US2 (P2) | US1 | Weekly report flow works |
| US3 (P3) | Phase 1-2 | DB schema exists |

### Parallel Opportunities

**Phase 2 (parallel tasks):**
```bash
# These can run simultaneously:
T005: config/litellm-config.yaml
T006: config/kestra-application.yml
T007: terraform/main.tf
T008: terraform/variables.tf
```

**Phase 4 (parallel tasks):**
```bash
# These can run simultaneously:
T016: fetch_aws_costs.py
T017: fetch_waste_metrics.py
T021: prompts/weekly-report.md
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Database Init (T001-T002)
2. Complete Phase 2: Infrastructure (T003-T010)
3. Complete Phase 3: DAL (T011-T015)
4. Complete Phase 4: User Story 1 (T016-T025)
5. **STOP and VALIDATE**: Run T032-T038
6. Deploy if ready

### Incremental Delivery

1. **MVP**: Phases 1-4 → Weekly reports from stored data
2. **Model Flexibility**: Phase 5 → Backfill with different AI
3. **Compliance Ready**: Phase 6 → Direct DB audit capability
4. **Production Ready**: Phases 7-8 → Validated and documented

---

## Task Summary

| Phase | Tasks | Parallel | Description |
|-------|-------|----------|-------------|
| 1 | 2 | 0 | Database initialization |
| 2 | 8 | 4 | Infrastructure & config |
| 3 | 5 | 0 | Data access layer |
| 4 (US1) | 10 | 3 | Weekly report pipeline |
| 5 (US2) | 3 | 0 | Model swap capability |
| 6 (US3) | 3 | 0 | Audit trail queries |
| 7 | 8 | 0 | Validation |
| 8 | 3 | 2 | Documentation |
| **Total** | **42** | **9** | |

---

## Notes

- [P] tasks = different files, no dependencies
- [US#] label maps task to specific user story
- Constitution compliance verified in plan.md
- All data persists to PostgreSQL BEFORE AI processing (Principle VI)
- Single docker-compose.yml deployment (Principle II)
- No long-lived admin keys - STS AssumeRole only (Principle I)
