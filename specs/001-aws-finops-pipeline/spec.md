# Feature Specification: AWS FinOps Cost & Hygiene Pipeline

**Feature Branch**: `001-aws-finops-pipeline`
**Created**: 2025-12-09
**Status**: Draft
**Input**: Automated, stateful AWS Cost & Hygiene Reporting System with raw metric storage for AI model independence

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Weekly Cost Comparison Report (Priority: P1)

As a **FinOps Manager**, I want to receive a weekly report that compares actual stored cost data from the previous week against the current week, so that I can identify spending trends and anomalies based on verified historical records rather than AI-generated estimates.

**Why this priority**: This is the core value proposition - providing data-backed cost insights that persist independently of the AI layer. Without reliable historical data storage, the entire system lacks credibility.

**Independent Test**: Can be fully tested by running two consecutive weekly data ingestions and verifying the report accurately reflects the delta between stored records.

**Acceptance Scenarios**:

1. **Given** the system has stored cost data for the previous 7 days, **When** the weekly report is generated, **Then** it displays a side-by-side comparison of current week vs. previous week spending by account.
2. **Given** cost data exists for multiple AWS accounts, **When** the report is generated, **Then** each account's spend is itemized with week-over-week change percentages.
3. **Given** the AI summarization service is unavailable, **When** the pipeline runs, **Then** raw cost data is still committed to the database successfully.

---

### User Story 2 - AI Model Swap Without Data Loss (Priority: P2)

As an **Architect**, I want to swap the AI model used for report generation (e.g., from Claude to Llama) via configuration only, so that I can evaluate different models while retaining full access to historical data for re-analysis.

**Why this priority**: Ensures long-term flexibility and avoids vendor lock-in. The system's value increases over time as historical data accumulates, making model independence critical.

**Independent Test**: Can be tested by changing the AI provider configuration and regenerating a report from existing database records, verifying identical source data produces output from the new model.

**Acceptance Scenarios**:

1. **Given** historical cost data exists in the database for the past 3 months, **When** the AI model configuration is changed, **Then** I can regenerate reports for any past period using the new model.
2. **Given** raw metrics are stored in the database, **When** I switch from one AI provider to another, **Then** no data migration or transformation is required.
3. **Given** the system has been running for 6 months, **When** a new AI model is configured, **Then** all historical reports can be regenerated with the new model's analysis style.

---

### User Story 3 - Compliance Audit Trail (Priority: P3)

As an **Auditor**, I need persistent, queryable records of daily spend and unused resources stored in a structured database, so that I can perform compliance checks and trend analysis even when external AI services are offline.

**Why this priority**: Compliance requirements are non-negotiable for enterprise adoption. While the system can function without this for internal use, audit trails are essential for production deployment.

**Independent Test**: Can be tested by querying the database directly with standard queries to retrieve spending records and unused resource metrics for any date range.

**Acceptance Scenarios**:

1. **Given** the system has ingested data for the past 30 days, **When** I run a direct database query for daily spend, **Then** I receive structured records with Date, Account ID, Spend Amount, and Waste Metrics.
2. **Given** the AI service is completely offline, **When** I query the database, **Then** all historical cost and waste data remains accessible and queryable.
3. **Given** I need to audit Q3 spending patterns, **When** I query the database for that date range, **Then** I receive complete records without requiring AI processing.

---

### Edge Cases

- What happens when AWS API credentials expire mid-pipeline? The system fails gracefully, logging the error and preserving any data already fetched.
- How does the system handle partial data ingestion (e.g., 3 of 5 accounts succeed)? Successfully fetched data is committed; failures are logged with account identifiers for retry.
- What happens when the database is unreachable during ingestion? The pipeline halts before AI processing; no data is sent to AI without database confirmation.
- How does the system handle duplicate data ingestion for the same date? Existing records are updated (upsert pattern) rather than duplicated.
- What happens when historical data is requested for a period before the system was deployed? The system returns an empty result set with a clear message indicating no data exists for that range.

## Requirements *(mandatory)*

### Functional Requirements

**Data Ingestion**
- **FR-001**: System MUST fetch cost and usage data from AWS for all configured accounts on a scheduled basis.
- **FR-002**: System MUST store raw billing metrics (Date, Account ID, Total Spend, Service Breakdown) in a persistent database before any AI processing.
- **FR-003**: System MUST store waste/hygiene metrics (Unused Resources, Idle Instances, Unattached Volumes) alongside cost data.
- **FR-004**: System MUST use upsert logic to handle re-ingestion of the same date's data without creating duplicates.

**Data Persistence**
- **FR-005**: System MUST maintain a dedicated database schema for FinOps data, separate from operational/application data.
- **FR-006**: System MUST preserve raw JSON responses from AWS alongside structured extracted metrics.
- **FR-007**: System MUST support querying historical data by date range, account, and metric type.

**AI Analysis**
- **FR-008**: System MUST read data from the database (not directly from AWS) before sending to AI for analysis.
- **FR-009**: System MUST send both current scan data and historical context (previous period) to the AI for comparison.
- **FR-010**: System MUST support swapping AI providers via configuration without code changes.
- **FR-011**: System MUST continue to store data successfully even if AI analysis fails.

**Reporting**
- **FR-012**: System MUST generate Markdown-formatted reports from AI analysis.
- **FR-013**: System MUST push generated reports to a chat interface for interactive querying.
- **FR-014**: System MUST support regenerating reports from historical database data using different AI models.

**Resilience**
- **FR-015**: System MUST log all pipeline stage completions and failures for observability.
- **FR-016**: System MUST implement the pipeline as: Fetch -> Store -> Confirm -> Read -> Analyze -> Report.

### Key Entities

- **DailySpendRecord**: Represents one day's spending for one AWS account. Contains: Date, Account ID, Account Name, Total Spend, Currency, Service-level breakdown, Raw JSON payload.
- **WasteMetric**: Represents identified waste/hygiene issues. Contains: Date, Account ID, Resource Type (unused EC2, unattached EBS, idle RDS), Resource ID, Estimated Monthly Waste, Raw JSON payload.
- **AnalysisReport**: Represents a generated AI analysis. Contains: Report Date, Period Covered, AI Model Used, Generated Markdown, Generation Timestamp.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: If the AI service fails during pipeline execution, 100% of fetched cost data is still persisted to the database.
- **SC-002**: Users can run database queries to retrieve cost trends for any historical period without invoking AI services.
- **SC-003**: Changing the AI provider configuration and regenerating a report from existing data takes less than 5 minutes of operator time.
- **SC-004**: Weekly reports accurately reflect the actual stored data delta between current and previous week (verifiable by database query).
- **SC-005**: Audit queries return complete records for any requested date range within 10 seconds for up to 1 year of data.
- **SC-006**: The pipeline completes the full Fetch-Store-Analyze cycle within 15 minutes for up to 10 AWS accounts.
- **SC-007**: Zero data loss occurs when switching between AI providers - all historical records remain queryable.

## Assumptions

- AWS accounts are pre-configured with appropriate read-only IAM permissions for cost and resource data access.
- The database will be provisioned with sufficient capacity for at least 2 years of daily records across all accounts.
- Network connectivity to AWS APIs is reliable; transient failures are handled with standard retry logic.
- Report frequency is weekly by default; daily ingestion ensures data freshness for on-demand queries.
- The chat interface for report delivery is pre-existing and accepts Markdown input.
