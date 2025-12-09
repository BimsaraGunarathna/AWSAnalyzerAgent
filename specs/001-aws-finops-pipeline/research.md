# Research: AWS FinOps Cost & Hygiene Pipeline

**Date**: 2025-12-09
**Branch**: `001-aws-finops-pipeline`
**Status**: Complete

## Executive Summary

This document captures technical research and decisions for implementing the CloudSentinel FinOps pipeline. All decisions align with the project constitution's 6 core principles, particularly emphasizing data sovereignty (raw data before AI) and single-file deployment.

---

## 1. AWS Data Collection Strategy

### Decision: Use Cost Explorer API + EC2 Describe APIs

**Rationale:**
- Cost Explorer API provides aggregated billing data by account, service, and time period
- EC2 Describe APIs enable waste detection (unused instances, unattached volumes)
- Both APIs support read-only access via assumed roles

**Alternatives Considered:**

| Option | Pros | Cons | Verdict |
|--------|------|------|---------|
| Cost Explorer API | Official billing data, accurate | 24-48hr lag, API costs ($0.01/request) | ✅ Selected |
| CloudWatch Metrics | Real-time, no extra cost | No billing data, complex aggregation | ❌ Rejected |
| AWS Billing Reports (S3) | Raw CSV, no API costs | Requires S3 bucket setup, parsing complexity | ❌ Rejected |

**Implementation Notes:**
- Use `ce:GetCostAndUsage` for spend data
- Use `ce:GetReservationUtilization` for RI waste detection
- Use `ec2:DescribeInstances` + `ec2:DescribeVolumes` for resource hygiene
- Batch requests by date range to minimize API costs

---

## 2. Cross-Account Access Pattern

### Decision: IAM Role Assumption via STS

**Rationale:**
- Constitution Principle I mandates: "Single IAM User with `sts:AssumeRole` only"
- Each member account has `KestraAuditorRole` with read-only permissions
- Kestra host uses a single IAM user that can only assume these roles

**Architecture:**

```text
┌─────────────────┐     AssumeRole      ┌─────────────────┐
│  Management     │ ─────────────────── │  Member Account │
│  Account        │                     │  (prod, dev)    │
│                 │                     │                 │
│  IAM User:      │                     │  Role:          │
│  kestra-agent   │                     │  KestraAuditor  │
│  (sts:AssumeRole│                     │  Role           │
│   only)         │                     │  (read-only)    │
└─────────────────┘                     └─────────────────┘
```

**Trust Policy (KestraAuditorRole):**
```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Principal": {"AWS": "arn:aws:iam::MANAGEMENT_ACCOUNT:user/kestra-agent"},
    "Action": "sts:AssumeRole",
    "Condition": {"StringEquals": {"sts:ExternalId": "cloudsentinel"}}
  }]
}
```

**Alternatives Considered:**

| Option | Pros | Cons | Verdict |
|--------|------|------|---------|
| STS AssumeRole | Short-lived creds, audit trail | Terraform setup per account | ✅ Selected |
| Long-lived access keys | Simple setup | FORBIDDEN by constitution | ❌ Rejected |
| AWS Organizations delegated admin | Centralized | Requires Org admin access | ❌ Rejected |

---

## 3. Database Schema Design

### Decision: Single PostgreSQL Instance, Two Databases

**Rationale:**
- Constitution Principle V mandates PostgreSQL
- Sharing instance reduces operational complexity (single backup, single container)
- Logical separation via databases ensures Kestra state doesn't mix with business data

**Database Layout:**

| Database | Purpose | Owner |
|----------|---------|-------|
| `kestra` | Kestra internal state (flows, executions, logs) | Kestra container |
| `finops_data` | Business data (cost snapshots, waste metrics, reports) | Python scripts |

**Schema: `finops_data.cost_snapshots`**
```sql
CREATE TABLE cost_snapshots (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scan_date       DATE NOT NULL,
    account_id      VARCHAR(12) NOT NULL,
    account_name    VARCHAR(255),
    total_spend     DECIMAL(12,2) NOT NULL,
    currency        VARCHAR(3) DEFAULT 'USD',
    services_json   JSONB,           -- Service-level breakdown
    raw_response    JSONB NOT NULL,  -- Full AWS API response (data sovereignty)
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW(),

    CONSTRAINT unique_scan UNIQUE(scan_date, account_id)
);

CREATE INDEX idx_cost_snapshots_date ON cost_snapshots(scan_date);
CREATE INDEX idx_cost_snapshots_account ON cost_snapshots(account_id);
```

**Schema: `finops_data.waste_metrics`**
```sql
CREATE TABLE waste_metrics (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scan_date       DATE NOT NULL,
    account_id      VARCHAR(12) NOT NULL,
    resource_type   VARCHAR(50) NOT NULL,  -- 'unused_ec2', 'unattached_ebs', 'idle_rds'
    resource_id     VARCHAR(255) NOT NULL,
    resource_name   VARCHAR(255),
    estimated_waste DECIMAL(10,2),         -- Monthly cost if left running
    raw_response    JSONB NOT NULL,
    created_at      TIMESTAMP DEFAULT NOW(),

    CONSTRAINT unique_waste UNIQUE(scan_date, account_id, resource_type, resource_id)
);
```

**Schema: `finops_data.analysis_reports`**
```sql
CREATE TABLE analysis_reports (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    report_date     DATE NOT NULL,
    period_start    DATE NOT NULL,
    period_end      DATE NOT NULL,
    model_used      VARCHAR(100) NOT NULL,  -- e.g., 'claude-3-sonnet', 'gpt-4'
    prompt_hash     VARCHAR(64),            -- SHA256 of prompt for reproducibility
    markdown_report TEXT NOT NULL,
    generation_time_ms INTEGER,
    created_at      TIMESTAMP DEFAULT NOW()
);
```

---

## 4. Kestra Flow Architecture

### Decision: Three Flows (Daily Ingest, Weekly Report, Backfill)

**Rationale:**
- Separation of concerns: data collection vs. analysis vs. regeneration
- Daily ingestion ensures data freshness for ad-hoc queries
- Weekly report matches business requirement (FinOps Manager story)
- Backfill flow enables model swap without code changes (Architect story)

**Flow Definitions:**

**1. `finops-daily-ingest.yml`** (Schedule: 0 2 * * *)
```yaml
id: finops-daily-ingest
namespace: cloudsentinel
triggers:
  - id: daily
    type: io.kestra.core.models.triggers.types.Schedule
    cron: "0 2 * * *"  # 2 AM daily

tasks:
  - id: fetch_costs
    type: io.kestra.plugin.scripts.python.Script
    script: |
      # Calls fetch_aws_costs.py

  - id: store_to_db
    type: io.kestra.plugin.scripts.python.Script
    script: |
      # Calls store_metrics.py
    dependsOn: [fetch_costs]
```

**2. `finops-weekly-report.yml`** (Schedule: 0 8 * * 1)
```yaml
id: finops-weekly-report
namespace: cloudsentinel
triggers:
  - id: weekly
    type: io.kestra.core.models.triggers.types.Schedule
    cron: "0 8 * * 1"  # Monday 8 AM

tasks:
  - id: query_history
    type: io.kestra.plugin.scripts.python.Script
    script: |
      # Calls query_history.py (this week + last week)

  - id: generate_report
    type: io.kestra.plugin.scripts.python.Script
    script: |
      # Calls generate_report.py -> LiteLLM
    dependsOn: [query_history]

  - id: publish_to_webui
    type: io.kestra.plugin.scripts.python.Script
    script: |
      # Calls publish_to_webui.py
    dependsOn: [generate_report]
```

**3. `finops-backfill.yml`** (Manual trigger)
```yaml
id: finops-backfill
namespace: cloudsentinel
inputs:
  - id: start_date
    type: DATE
  - id: end_date
    type: DATE
  - id: model_override
    type: STRING
    defaults: null  # Use config default if not specified

tasks:
  - id: query_historical
    type: io.kestra.plugin.scripts.python.Script
    # Query DB for date range

  - id: regenerate_reports
    type: io.kestra.plugin.scripts.python.Script
    # Call LiteLLM with historical data
```

---

## 5. LiteLLM Configuration

### Decision: Budget-Capped Proxy with Model Routing

**Rationale:**
- Constitution Principle III mandates all LLM calls via LiteLLM
- $50/month hard cap prevents runaway costs
- Model routing enables A/B testing and easy provider swaps

**Configuration (`litellm-config.yaml`):**
```yaml
model_list:
  - model_name: cost-analyzer
    litellm_params:
      model: claude-3-5-sonnet-20241022
      api_key: os.environ/ANTHROPIC_API_KEY
    model_info:
      max_tokens: 4096

  - model_name: cost-analyzer-fallback
    litellm_params:
      model: gpt-4o-mini
      api_key: os.environ/OPENAI_API_KEY

general_settings:
  master_key: os.environ/LITELLM_MASTER_KEY

litellm_settings:
  max_budget: 50.00        # $50/month hard cap
  budget_duration: monthly
  num_retries: 2
  request_timeout: 120

router_settings:
  routing_strategy: cost-based-routing  # Prefer cheaper models first
  fallbacks:
    - cost-analyzer: [cost-analyzer-fallback]
```

---

## 6. Open WebUI Integration

### Decision: Markdown Upload via API + RAG Collection

**Rationale:**
- Open WebUI supports document upload and RAG queries
- Weekly reports become searchable knowledge base
- Users can ask follow-up questions about historical reports

**Integration Pattern:**
```python
# publish_to_webui.py
import requests

def publish_report(markdown_content: str, report_date: str):
    response = requests.post(
        f"{OPENWEBUI_URL}/api/v1/files/",
        headers={"Authorization": f"Bearer {OPENWEBUI_API_KEY}"},
        files={
            "file": (f"finops-report-{report_date}.md", markdown_content, "text/markdown")
        },
        data={"collection_name": "finops-reports"}
    )
    return response.json()
```

---

## 7. Error Handling & Resilience

### Decision: Fail-Fast with Checkpoint Commits

**Rationale:**
- Constitution Principle VI: "Data MUST be stored before AI processing"
- If AI fails, data is already in PostgreSQL
- Kestra provides execution history for debugging

**Error Handling Matrix:**

| Stage | Failure Mode | Recovery Action |
|-------|--------------|-----------------|
| AWS API Fetch | Auth error | Log + alert, skip account, continue others |
| AWS API Fetch | Rate limit | Exponential backoff (3 retries) |
| DB Insert | Connection error | Fail task, Kestra will retry flow |
| DB Insert | Constraint violation | Log duplicate, continue (upsert handles) |
| LiteLLM Call | Budget exceeded | Log warning, skip report, data preserved |
| LiteLLM Call | Model unavailable | Fallback to secondary model |
| Open WebUI | Upload fails | Log error, report still in DB |

---

## 8. Testing Strategy

### Decision: Integration Tests with Testcontainers

**Rationale:**
- PostgreSQL and API behavior need real integration testing
- Testcontainers provides ephemeral Postgres for CI
- Mock AWS APIs with moto library

**Test Categories:**

| Type | Scope | Tools |
|------|-------|-------|
| Unit | Python functions, data transformations | pytest |
| Contract | DB schema, API response parsing | pytest + schema validators |
| Integration | Full pipeline Fetch→Store→Query | testcontainers + moto |
| E2E | Kestra flow execution | Manual + Kestra test mode |

---

## Decisions Summary

| Topic | Decision | Constitution Alignment |
|-------|----------|----------------------|
| AWS Data Source | Cost Explorer + EC2 APIs | Principle I (read-only) |
| Access Pattern | STS AssumeRole | Principle I (no admin keys) |
| Database | Single Postgres, two DBs | Principle V (mandated stack) |
| Orchestration | Kestra YAML flows | Principle IV (config as code) |
| AI Proxy | LiteLLM with $50 cap | Principle III (cost guardrails) |
| UI | Open WebUI RAG | Principle V (mandated stack) |
| Data Flow | Fetch→Store→Read→Analyze | Principle VI (raw data first) |

**All NEEDS CLARIFICATION items resolved. Ready for Phase 1.**
