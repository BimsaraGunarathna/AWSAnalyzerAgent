# Data Model: AWS FinOps Cost & Hygiene Pipeline

**Date**: 2025-12-09
**Branch**: `001-aws-finops-pipeline`
**Database**: PostgreSQL 15+ (`finops_data` database)

## Entity Relationship Diagram

```text
┌─────────────────────┐       ┌─────────────────────┐
│   cost_snapshots    │       │   waste_metrics     │
├─────────────────────┤       ├─────────────────────┤
│ id (PK)             │       │ id (PK)             │
│ scan_date           │───┐   │ scan_date           │───┐
│ account_id          │   │   │ account_id          │   │
│ account_name        │   │   │ resource_type       │   │
│ total_spend         │   │   │ resource_id         │   │
│ currency            │   │   │ resource_name       │   │
│ services_json       │   │   │ estimated_monthly_cost     │   │
│ raw_response        │   │   │ raw_response        │   │
│ created_at          │   │   │ created_at          │   │
│ updated_at          │   │   └─────────────────────┘   │
└─────────────────────┘   │                             │
                          │   ┌─────────────────────┐   │
                          │   │  analysis_reports   │   │
                          │   ├─────────────────────┤   │
                          └──►│ period_start        │◄──┘
                              │ period_end          │
                              │ id (PK)             │
                              │ report_date         │
                              │ model_used          │
                              │ prompt_hash         │
                              │ markdown_report     │
                              │ generation_time_ms  │
                              │ created_at          │
                              └─────────────────────┘
```

## Entities

### 1. CostSnapshot

**Purpose**: Stores daily AWS cost data per account with raw API responses for data sovereignty.

**Table**: `finops_data.cost_snapshots`

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | UUID | PK, DEFAULT gen_random_uuid() | Unique identifier |
| `scan_date` | DATE | NOT NULL | Date of the cost snapshot |
| `account_id` | VARCHAR(12) | NOT NULL | AWS account ID |
| `account_name` | VARCHAR(255) | | Human-readable account name |
| `total_spend` | DECIMAL(12,2) | NOT NULL | Total spend in dollars |
| `currency` | VARCHAR(3) | DEFAULT 'USD' | Currency code |
| `services_json` | JSONB | | Service-level cost breakdown |
| `raw_response` | JSONB | NOT NULL | Full AWS Cost Explorer response |
| `created_at` | TIMESTAMP | DEFAULT NOW() | Record creation time |
| `updated_at` | TIMESTAMP | DEFAULT NOW() | Last update time |

**Constraints**:
- `UNIQUE(scan_date, account_id)` - One snapshot per account per day

**Indexes**:
- `idx_cost_snapshots_date` on `scan_date`
- `idx_cost_snapshots_account` on `account_id`

**Example `services_json`**:
```json
{
  "EC2": 1234.56,
  "S3": 89.01,
  "RDS": 456.78,
  "Lambda": 12.34
}
```

**Validation Rules**:
- `account_id` must be exactly 12 digits
- `total_spend` must be >= 0
- `scan_date` cannot be in the future
- `raw_response` must be valid JSON

---

### 2. WasteMetric

**Purpose**: Tracks identified waste/hygiene issues (unused resources, idle instances).

**Table**: `finops_data.waste_metrics`

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | UUID | PK, DEFAULT gen_random_uuid() | Unique identifier |
| `scan_date` | DATE | NOT NULL | Date waste was detected |
| `account_id` | VARCHAR(12) | NOT NULL | AWS account ID |
| `resource_type` | VARCHAR(50) | NOT NULL | Type of waste |
| `resource_id` | VARCHAR(255) | NOT NULL | AWS resource identifier |
| `resource_name` | VARCHAR(255) | | Human-readable name/tag |
| `estimated_monthly_cost` | DECIMAL(10,2) | | Monthly cost if unchanged |
| `raw_response` | JSONB | NOT NULL | Full AWS API response |
| `created_at` | TIMESTAMP | DEFAULT NOW() | Record creation time |

**Constraints**:
- `UNIQUE(scan_date, account_id, resource_type, resource_id)`

**Resource Types** (enum-like values):
| Value | Description |
|-------|-------------|
| `unused_ec2` | EC2 instance with <5% avg CPU over 14 days |
| `unattached_ebs` | EBS volume not attached to any instance |
| `idle_rds` | RDS instance with no connections for 7+ days |
| `stale_snapshot` | EBS snapshot older than 90 days |
| `unused_eip` | Elastic IP not associated with running instance |
| `idle_nat_gateway` | NAT Gateway with no data processed |

**Validation Rules**:
- `resource_type` must be one of the defined values
- `estimated_monthly_cost` must be >= 0 when provided

---

### 3. AnalysisReport

**Purpose**: Stores AI-generated reports with model provenance for reproducibility.

**Table**: `finops_data.analysis_reports`

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | UUID | PK, DEFAULT gen_random_uuid() | Unique identifier |
| `report_date` | DATE | NOT NULL | Date report was generated |
| `period_start` | DATE | NOT NULL | Start of analysis period |
| `period_end` | DATE | NOT NULL | End of analysis period |
| `model_used` | VARCHAR(100) | NOT NULL | AI model identifier |
| `prompt_hash` | VARCHAR(64) | | SHA-256 of prompt template |
| `markdown_report` | TEXT | NOT NULL | Generated Markdown content |
| `generation_time_ms` | INTEGER | | Time to generate (milliseconds) |
| `created_at` | TIMESTAMP | DEFAULT NOW() | Record creation time |

**Indexes**:
- `idx_analysis_reports_date` on `report_date`
- `idx_analysis_reports_period` on `(period_start, period_end)`

**Model Identifier Format**:
- `claude-3-5-sonnet-20241022`
- `gpt-4o-mini`
- `llama-3.1-70b`

**Validation Rules**:
- `period_start` must be <= `period_end`
- `model_used` must follow `provider-model-version` format
- `markdown_report` must not be empty

---

## Database Initialization SQL

```sql
-- Create database (run as postgres superuser)
CREATE DATABASE finops_data;

-- Connect to finops_data and create schema
\c finops_data

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Create tables
CREATE TABLE cost_snapshots (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scan_date       DATE NOT NULL,
    account_id      VARCHAR(12) NOT NULL,
    account_name    VARCHAR(255),
    total_spend     DECIMAL(12,2) NOT NULL CHECK (total_spend >= 0),
    currency        VARCHAR(3) DEFAULT 'USD',
    services_json   JSONB,
    raw_response    JSONB NOT NULL,
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW(),

    CONSTRAINT unique_cost_scan UNIQUE(scan_date, account_id),
    CONSTRAINT valid_account_id CHECK (account_id ~ '^\d{12}$')
);

CREATE TABLE waste_metrics (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scan_date       DATE NOT NULL,
    account_id      VARCHAR(12) NOT NULL,
    resource_type   VARCHAR(50) NOT NULL,
    resource_id     VARCHAR(255) NOT NULL,
    resource_name   VARCHAR(255),
    estimated_monthly_cost DECIMAL(10,2) CHECK (estimated_monthly_cost >= 0),
    raw_response    JSONB NOT NULL,
    created_at      TIMESTAMP DEFAULT NOW(),

    CONSTRAINT unique_waste_scan UNIQUE(scan_date, account_id, resource_type, resource_id),
    CONSTRAINT valid_resource_type CHECK (resource_type IN (
        'unused_ec2', 'unattached_ebs', 'idle_rds',
        'stale_snapshot', 'unused_eip', 'idle_nat_gateway'
    ))
);

CREATE TABLE analysis_reports (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    report_date         DATE NOT NULL,
    period_start        DATE NOT NULL,
    period_end          DATE NOT NULL,
    model_used          VARCHAR(100) NOT NULL,
    prompt_hash         VARCHAR(64),
    markdown_report     TEXT NOT NULL CHECK (length(markdown_report) > 0),
    generation_time_ms  INTEGER,
    created_at          TIMESTAMP DEFAULT NOW(),

    CONSTRAINT valid_period CHECK (period_start <= period_end)
);

-- Create indexes
CREATE INDEX idx_cost_snapshots_date ON cost_snapshots(scan_date);
CREATE INDEX idx_cost_snapshots_account ON cost_snapshots(account_id);
CREATE INDEX idx_waste_metrics_date ON waste_metrics(scan_date);
CREATE INDEX idx_waste_metrics_account ON waste_metrics(account_id);
CREATE INDEX idx_analysis_reports_date ON analysis_reports(report_date);
CREATE INDEX idx_analysis_reports_period ON analysis_reports(period_start, period_end);

-- Create updated_at trigger for cost_snapshots
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TRIGGER update_cost_snapshots_updated_at
    BEFORE UPDATE ON cost_snapshots
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();
```

---

## Common Queries

### Weekly Comparison (FinOps Manager)
```sql
WITH current_week AS (
    SELECT account_id, account_name, SUM(total_spend) as spend
    FROM cost_snapshots
    WHERE scan_date BETWEEN CURRENT_DATE - INTERVAL '7 days' AND CURRENT_DATE
    GROUP BY account_id, account_name
),
previous_week AS (
    SELECT account_id, SUM(total_spend) as spend
    FROM cost_snapshots
    WHERE scan_date BETWEEN CURRENT_DATE - INTERVAL '14 days' AND CURRENT_DATE - INTERVAL '7 days'
    GROUP BY account_id
)
SELECT
    c.account_id,
    c.account_name,
    c.spend as current_spend,
    p.spend as previous_spend,
    ROUND((c.spend - p.spend) / NULLIF(p.spend, 0) * 100, 2) as pct_change
FROM current_week c
LEFT JOIN previous_week p ON c.account_id = p.account_id
ORDER BY c.spend DESC;
```

### Audit Query (Compliance)
```sql
SELECT
    scan_date,
    account_id,
    total_spend,
    services_json,
    created_at
FROM cost_snapshots
WHERE scan_date BETWEEN '2025-07-01' AND '2025-09-30'
ORDER BY scan_date, account_id;
```

### Waste Summary
```sql
SELECT
    account_id,
    resource_type,
    COUNT(*) as resource_count,
    SUM(estimated_monthly_cost) as total_monthly_waste
FROM waste_metrics
WHERE scan_date = CURRENT_DATE
GROUP BY account_id, resource_type
ORDER BY total_monthly_waste DESC;
```

---

## State Transitions

### CostSnapshot Lifecycle
```text
┌─────────┐     INSERT      ┌──────────┐
│ (none)  │ ───────────────►│ Created  │
└─────────┘                 └──────────┘
                                 │
                                 │ UPDATE (re-ingestion)
                                 ▼
                            ┌──────────┐
                            │ Updated  │
                            └──────────┘
```

### AnalysisReport Lifecycle
```text
┌─────────┐    generate_report.py    ┌───────────┐
│ (none)  │ ────────────────────────►│ Generated │
└─────────┘                          └───────────┘
                                          │
                                          │ Backfill flow (re-generate)
                                          ▼
                                     ┌───────────┐
                                     │ New entry │ (original preserved)
                                     └───────────┘
```

**Note**: Reports are never updated. Regeneration creates new records, preserving history for model comparison.
