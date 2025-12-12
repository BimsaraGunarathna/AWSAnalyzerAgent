-- CloudSentinel FinOps Database Initialization
-- This script creates the finops_data database and all required tables
-- Run automatically by Docker Compose on first startup

-- ============================================================================
-- DATABASE CREATION
-- ============================================================================

-- Create the finops_data database for business data
-- Note: Kestra's internal database is created separately by Kestra itself
CREATE DATABASE finops_data;

-- Connect to the new database
\c finops_data

-- Enable UUID extension for primary keys
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================================
-- TABLE: cost_snapshots
-- Purpose: Stores daily AWS cost data per account with raw API responses
-- Data Sovereignty: raw_response column preserves full AWS API response
-- ============================================================================

CREATE TABLE cost_snapshots (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scan_date       DATE NOT NULL,
    account_id      VARCHAR(12) NOT NULL,
    account_name    VARCHAR(255),
    total_spend     DECIMAL(12,2) NOT NULL CHECK (total_spend >= 0),
    currency        VARCHAR(3) DEFAULT 'USD',
    services_json   JSONB,                    -- Service-level cost breakdown
    raw_response    JSONB NOT NULL,           -- Full AWS Cost Explorer response (DATA SOVEREIGNTY)
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW(),

    -- One snapshot per account per day
    CONSTRAINT unique_cost_scan UNIQUE(scan_date, account_id),
    -- Account ID must be exactly 12 digits
    CONSTRAINT valid_account_id CHECK (account_id ~ '^\d{12}$')
);

-- Indexes for common query patterns
CREATE INDEX idx_cost_snapshots_date ON cost_snapshots(scan_date);
CREATE INDEX idx_cost_snapshots_account ON cost_snapshots(account_id);
CREATE INDEX idx_cost_snapshots_date_account ON cost_snapshots(scan_date, account_id);

-- ============================================================================
-- TABLE: waste_metrics
-- Purpose: Tracks identified waste/hygiene issues (unused resources, idle instances)
-- ============================================================================

CREATE TABLE waste_metrics (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scan_date               DATE NOT NULL,
    account_id              VARCHAR(12) NOT NULL,
    resource_type           VARCHAR(50) NOT NULL,
    resource_id             VARCHAR(255) NOT NULL,
    resource_name           VARCHAR(255),
    region                  VARCHAR(50),             -- AWS region
    recommendation          TEXT,                    -- Actionable recommendation
    estimated_monthly_cost  DECIMAL(10,2) CHECK (estimated_monthly_cost >= 0),  -- Potential savings
    raw_response            JSONB NOT NULL,          -- Full AWS API response (DATA SOVEREIGNTY)
    created_at              TIMESTAMP DEFAULT NOW(),

    -- One entry per resource per day
    CONSTRAINT unique_waste_scan UNIQUE(scan_date, account_id, resource_type, resource_id),
    -- Validate resource type enum
    CONSTRAINT valid_resource_type CHECK (resource_type IN (
        'ec2_stopped_instance',
        'ebs_unattached_volume',
        'ec2_unused_eip',
        'ebs_old_snapshot',
        'idle_rds',
        'idle_nat_gateway'
    ))
);

-- Indexes for waste queries and audit (T030)
CREATE INDEX idx_waste_metrics_date ON waste_metrics(scan_date);
CREATE INDEX idx_waste_metrics_account ON waste_metrics(account_id);
CREATE INDEX idx_waste_metrics_type ON waste_metrics(resource_type);
CREATE INDEX idx_waste_metrics_date_account ON waste_metrics(scan_date, account_id);
CREATE INDEX idx_waste_metrics_region ON waste_metrics(region);

-- ============================================================================
-- TABLE: analysis_reports
-- Purpose: Stores AI-generated reports with model provenance for reproducibility
-- Supports US2 (Model Swap): Reports can be regenerated with different models
-- ============================================================================

CREATE TABLE analysis_reports (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    report_date         DATE NOT NULL,
    period_start        DATE NOT NULL,
    period_end          DATE NOT NULL,
    model_used          VARCHAR(100) NOT NULL,   -- e.g., 'claude-3-5-sonnet-20241022'
    prompt_hash         VARCHAR(64),             -- SHA-256 of prompt for reproducibility
    report_markdown     TEXT NOT NULL CHECK (length(report_markdown) > 0),
    generation_time_ms  INTEGER,
    created_at          TIMESTAMP DEFAULT NOW(),

    -- Period validation
    CONSTRAINT valid_period CHECK (period_start <= period_end)
);

-- Indexes for report queries and audit (T030)
CREATE INDEX idx_analysis_reports_date ON analysis_reports(report_date);
CREATE INDEX idx_analysis_reports_period ON analysis_reports(period_start, period_end);
CREATE INDEX idx_analysis_reports_model ON analysis_reports(model_used);
CREATE INDEX idx_analysis_reports_prompt_hash ON analysis_reports(prompt_hash);

-- ============================================================================
-- TRIGGER: auto-update updated_at timestamp
-- ============================================================================

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE 'plpgsql';

CREATE TRIGGER update_cost_snapshots_updated_at
    BEFORE UPDATE ON cost_snapshots
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- SAMPLE QUERIES (for reference - also in docs/audit-queries.md)
-- ============================================================================

-- Weekly Comparison Query (FinOps Manager - US1)
-- WITH current_week AS (
--     SELECT account_id, account_name, SUM(total_spend) as spend
--     FROM cost_snapshots
--     WHERE scan_date BETWEEN CURRENT_DATE - INTERVAL '7 days' AND CURRENT_DATE
--     GROUP BY account_id, account_name
-- ),
-- previous_week AS (
--     SELECT account_id, SUM(total_spend) as spend
--     FROM cost_snapshots
--     WHERE scan_date BETWEEN CURRENT_DATE - INTERVAL '14 days' AND CURRENT_DATE - INTERVAL '7 days'
--     GROUP BY account_id
-- )
-- SELECT
--     c.account_id,
--     c.account_name,
--     c.spend as current_spend,
--     p.spend as previous_spend,
--     ROUND((c.spend - p.spend) / NULLIF(p.spend, 0) * 100, 2) as pct_change
-- FROM current_week c
-- LEFT JOIN previous_week p ON c.account_id = p.account_id
-- ORDER BY c.spend DESC;

-- Audit Query (Compliance - US3)
-- SELECT scan_date, account_id, total_spend, services_json, created_at
-- FROM cost_snapshots
-- WHERE scan_date BETWEEN '2025-07-01' AND '2025-09-30'
-- ORDER BY scan_date, account_id;

-- ============================================================================
-- GRANT PERMISSIONS
-- ============================================================================

-- Grant all privileges to kestra user (matches docker-compose POSTGRES_USER)
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO kestra;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO kestra;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO kestra;

-- Log completion
DO $$
BEGIN
    RAISE NOTICE 'CloudSentinel finops_data database initialized successfully';
END $$;

-- ============================================================================
-- DATABASE: litellm (for LiteLLM Proxy internal tables)
-- LiteLLM manages its own schema via Prisma migrations
-- ============================================================================

-- Switch back to default database to create litellm database
\c postgres

-- Create litellm database
CREATE DATABASE litellm;

-- Grant full access to kestra user for litellm database
GRANT ALL PRIVILEGES ON DATABASE litellm TO kestra;

-- Connect to litellm database and set up permissions
\c litellm

-- Grant schema permissions so LiteLLM can create its tables
GRANT ALL ON SCHEMA public TO kestra;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO kestra;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO kestra;

DO $$
BEGIN
    RAISE NOTICE 'LiteLLM database created successfully';
END $$;
