# CloudSentinel Audit Queries

T029 [US3] Implementation - SQL queries for compliance auditing.

This document provides SQL queries for auditors to directly query the `finops_data` database without requiring AI analysis.

## Connection Information

```bash
# Connect via Docker
docker exec -it kestra-postgres psql -U kestra -d finops_data

# Or with connection string
psql "postgresql://kestra:password@localhost:5432/finops_data"
```

---

## Cost Snapshots Queries

### 1. Daily Spend by Account (Date Range)

```sql
-- Get daily spend per account for a specific date range
SELECT
    account_id,
    scan_date,
    total_spend,
    created_at
FROM cost_snapshots
WHERE scan_date BETWEEN '2024-01-01' AND '2024-01-31'
ORDER BY scan_date, account_id;
```

### 2. Total Spend Summary by Account

```sql
-- Aggregate total spend per account for a period
SELECT
    account_id,
    COUNT(*) as days_recorded,
    SUM(total_spend) as total_spend,
    AVG(total_spend) as avg_daily_spend,
    MIN(total_spend) as min_daily_spend,
    MAX(total_spend) as max_daily_spend
FROM cost_snapshots
WHERE scan_date BETWEEN '2024-01-01' AND '2024-01-31'
GROUP BY account_id
ORDER BY total_spend DESC;
```

### 3. Month-over-Month Comparison

```sql
-- Compare spend between two months
WITH current_month AS (
    SELECT
        account_id,
        SUM(total_spend) as spend
    FROM cost_snapshots
    WHERE scan_date >= DATE_TRUNC('month', CURRENT_DATE)
      AND scan_date < DATE_TRUNC('month', CURRENT_DATE) + INTERVAL '1 month'
    GROUP BY account_id
),
previous_month AS (
    SELECT
        account_id,
        SUM(total_spend) as spend
    FROM cost_snapshots
    WHERE scan_date >= DATE_TRUNC('month', CURRENT_DATE) - INTERVAL '1 month'
      AND scan_date < DATE_TRUNC('month', CURRENT_DATE)
    GROUP BY account_id
)
SELECT
    COALESCE(c.account_id, p.account_id) as account_id,
    COALESCE(p.spend, 0) as previous_month_spend,
    COALESCE(c.spend, 0) as current_month_spend,
    COALESCE(c.spend, 0) - COALESCE(p.spend, 0) as delta,
    CASE
        WHEN COALESCE(p.spend, 0) = 0 THEN NULL
        ELSE ROUND(((COALESCE(c.spend, 0) - COALESCE(p.spend, 0)) / p.spend * 100)::numeric, 2)
    END as percent_change
FROM current_month c
FULL OUTER JOIN previous_month p ON c.account_id = p.account_id
ORDER BY delta DESC;
```

### 4. Week-over-Week Trend

```sql
-- Weekly spend trend for the last 8 weeks
SELECT
    DATE_TRUNC('week', scan_date)::date as week_start,
    account_id,
    SUM(total_spend) as weekly_spend
FROM cost_snapshots
WHERE scan_date >= CURRENT_DATE - INTERVAL '8 weeks'
GROUP BY DATE_TRUNC('week', scan_date), account_id
ORDER BY week_start DESC, account_id;
```

### 5. Service Breakdown from Raw Response

```sql
-- Extract service-level costs from raw JSONB data
SELECT
    account_id,
    scan_date,
    jsonb_array_elements(raw_response->'ResultsByTime')->'Groups' as groups
FROM cost_snapshots
WHERE scan_date = CURRENT_DATE - INTERVAL '1 day'
LIMIT 10;

-- More detailed service extraction
WITH service_data AS (
    SELECT
        account_id,
        scan_date,
        jsonb_array_elements(
            jsonb_array_elements(raw_response->'ResultsByTime')->'Groups'
        ) as service_group
    FROM cost_snapshots
    WHERE scan_date >= CURRENT_DATE - INTERVAL '7 days'
)
SELECT
    account_id,
    scan_date,
    service_group->'Keys'->>0 as service,
    (service_group->'Metrics'->'UnblendedCost'->>'Amount')::decimal as cost
FROM service_data
ORDER BY cost DESC
LIMIT 50;
```

---

## Waste Metrics Queries

### 6. Waste Metrics Summary

```sql
-- Summary of all waste metrics by type
SELECT
    resource_type,
    COUNT(*) as total_items,
    COUNT(DISTINCT account_id) as affected_accounts,
    SUM(COALESCE(estimated_monthly_cost, 0)) as total_monthly_savings,
    AVG(COALESCE(estimated_monthly_cost, 0)) as avg_item_cost
FROM waste_metrics
WHERE scan_date >= CURRENT_DATE - INTERVAL '7 days'
GROUP BY resource_type
ORDER BY total_monthly_savings DESC;
```

### 7. Waste Items by Account

```sql
-- List waste items per account
SELECT
    account_id,
    resource_type,
    resource_id,
    region,
    recommendation,
    estimated_monthly_cost,
    scan_date
FROM waste_metrics
WHERE scan_date = (SELECT MAX(scan_date) FROM waste_metrics)
ORDER BY account_id, estimated_monthly_cost DESC;
```

### 8. Stopped EC2 Instances

```sql
-- All stopped EC2 instances
SELECT
    account_id,
    resource_id as instance_id,
    region,
    raw_response->>'InstanceType' as instance_type,
    raw_response->'Tags' as tags,
    recommendation,
    scan_date
FROM waste_metrics
WHERE resource_type = 'ec2_stopped_instance'
  AND scan_date >= CURRENT_DATE - INTERVAL '7 days'
ORDER BY account_id, scan_date DESC;
```

### 9. Unattached EBS Volumes with Cost

```sql
-- Unattached EBS volumes sorted by cost
SELECT
    account_id,
    resource_id as volume_id,
    region,
    raw_response->>'VolumeType' as volume_type,
    (raw_response->>'Size')::int as size_gb,
    estimated_monthly_cost,
    recommendation
FROM waste_metrics
WHERE resource_type = 'ebs_unattached_volume'
  AND scan_date = (SELECT MAX(scan_date) FROM waste_metrics WHERE resource_type = 'ebs_unattached_volume')
ORDER BY estimated_monthly_cost DESC;
```

### 10. Waste Trend Over Time

```sql
-- Track waste metrics over time
SELECT
    scan_date,
    resource_type,
    COUNT(*) as item_count,
    SUM(COALESCE(estimated_monthly_cost, 0)) as potential_savings
FROM waste_metrics
WHERE scan_date >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY scan_date, resource_type
ORDER BY scan_date DESC, resource_type;
```

---

## Analysis Reports Queries

### 11. List Generated Reports

```sql
-- View all generated AI reports
SELECT
    id,
    report_date,
    period_start,
    period_end,
    model_used,
    prompt_hash,
    created_at,
    LENGTH(report_markdown) as report_length_chars
FROM analysis_reports
ORDER BY created_at DESC
LIMIT 20;
```

### 12. Compare Reports from Different Models

```sql
-- Find reports generated for the same period with different models
SELECT
    a.id as report_a_id,
    a.model_used as model_a,
    b.id as report_b_id,
    b.model_used as model_b,
    a.period_start,
    a.period_end
FROM analysis_reports a
JOIN analysis_reports b ON a.period_start = b.period_start
                       AND a.period_end = b.period_end
                       AND a.model_used != b.model_used
                       AND a.id < b.id
ORDER BY a.period_start DESC;
```

### 13. View Report Content

```sql
-- Get full report content
SELECT
    report_date,
    model_used,
    report_markdown
FROM analysis_reports
WHERE id = 'YOUR-REPORT-UUID-HERE';
```

---

## Combined Audit Queries

### 14. Daily Operations Summary

```sql
-- Full daily summary for compliance reporting
SELECT
    cs.scan_date,
    COUNT(DISTINCT cs.account_id) as accounts_scanned,
    SUM(cs.total_spend) as total_daily_spend,
    (SELECT COUNT(*) FROM waste_metrics wm WHERE wm.scan_date = cs.scan_date) as waste_items_found,
    (SELECT SUM(COALESCE(estimated_monthly_cost, 0)) FROM waste_metrics wm WHERE wm.scan_date = cs.scan_date) as potential_monthly_savings
FROM cost_snapshots cs
WHERE cs.scan_date >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY cs.scan_date
ORDER BY cs.scan_date DESC;
```

### 15. Compliance Report Export

```sql
-- Comprehensive data export for compliance
\copy (
    SELECT
        'cost_snapshot' as record_type,
        scan_date,
        account_id,
        total_spend::text as amount,
        NULL as resource_type,
        NULL as resource_id,
        created_at
    FROM cost_snapshots
    WHERE scan_date >= CURRENT_DATE - INTERVAL '90 days'
    UNION ALL
    SELECT
        'waste_metric' as record_type,
        scan_date,
        account_id,
        estimated_monthly_cost::text as amount,
        resource_type,
        resource_id,
        created_at
    FROM waste_metrics
    WHERE scan_date >= CURRENT_DATE - INTERVAL '90 days'
    ORDER BY scan_date DESC, record_type
) TO '/tmp/compliance_export.csv' WITH CSV HEADER;
```

---

## Performance Tips

1. **Use date filters**: Always filter by `scan_date` to leverage indexes
2. **Limit results**: Use `LIMIT` for exploratory queries
3. **Avoid SELECT ***: Only select columns you need
4. **Index usage**: The following indexes exist for optimal query performance:
   - `idx_cost_snapshots_scan_date` - for date-based queries
   - `idx_cost_snapshots_account` - for account filtering
   - `idx_waste_metrics_scan_date` - for date-based queries
   - `idx_waste_metrics_account` - for account filtering
   - `idx_waste_metrics_type` - for resource type filtering

---

## Notes

- All timestamps are in UTC
- `total_spend` values are in USD
- `estimated_monthly_cost` represents projected savings if waste is remediated
- `raw_response` contains full AWS API responses as JSONB
- Constitution Principle VI: This data exists independently of AI processing
