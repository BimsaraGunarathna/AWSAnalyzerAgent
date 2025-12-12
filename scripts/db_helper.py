"""
CloudSentinel Database Helper Module

Provides database operations for the FinOps pipeline.
Constitution Principle VI: Data Sovereignty - Raw data stored before AI processing.

Usage:
    from db_helper import (
        get_connection,
        save_snapshot,
        get_historical_trend,
        save_waste_metric,
        save_analysis_report
    )
"""

import os
import sys
import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Optional
from contextlib import contextmanager

import psycopg2
from psycopg2 import pool, sql
from psycopg2.extras import RealDictCursor, Json

# Configure logging
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="[%(asctime)s] [%(levelname)s] %(name)s - %(message)s"
)
logger = logging.getLogger(__name__)

# ============================================================================
# Connection Pool Configuration
# ============================================================================

# Global connection pool (initialized on first use)
_connection_pool: Optional[pool.ThreadedConnectionPool] = None


def _get_db_config() -> dict:
    """Get database configuration from environment variables."""
    return {
        "host": os.getenv("POSTGRES_HOST", "kestra-postgres"),
        "port": int(os.getenv("POSTGRES_PORT", "5432")),
        "dbname": os.getenv("FINOPS_DB", "finops_data"),
        "user": os.getenv("POSTGRES_USER", "kestra"),
        "password": os.getenv("POSTGRES_PASSWORD"),
    }


def _init_pool() -> pool.ThreadedConnectionPool:
    """Initialize the connection pool."""
    global _connection_pool
    if _connection_pool is None:
        config = _get_db_config()
        logger.info(f"Initializing connection pool to {config['host']}:{config['port']}/{config['dbname']}")
        _connection_pool = pool.ThreadedConnectionPool(
            minconn=1,
            maxconn=10,
            **config
        )
    return _connection_pool


@contextmanager
def get_connection():
    """
    Get a database connection from the pool.

    Usage:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")

    Yields:
        psycopg2.connection: Database connection
    """
    pool_instance = _init_pool()
    conn = pool_instance.getconn()
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error(f"Database error: {e}")
        raise
    finally:
        pool_instance.putconn(conn)


# ============================================================================
# T012: save_snapshot - Store cost data with raw JSON
# ============================================================================

def save_snapshot(
    account_id: str,
    scan_date: date,
    total_spend: float,
    data: dict,
    account_name: Optional[str] = None,
    currency: str = "USD",
    services: Optional[dict] = None
) -> bool:
    """
    Save or update a cost snapshot for an account.

    Uses UPSERT (INSERT ... ON CONFLICT UPDATE) to handle re-ingestion.

    Args:
        account_id: 12-digit AWS account ID
        scan_date: Date of the cost snapshot
        total_spend: Total spend amount
        data: Raw AWS API response (stored as JSONB for data sovereignty)
        account_name: Human-readable account name (optional)
        currency: Currency code (default: USD)
        services: Service-level cost breakdown (optional)

    Returns:
        bool: True if successful, False otherwise
    """
    query = sql.SQL("""
        INSERT INTO cost_snapshots
            (scan_date, account_id, account_name, total_spend, currency, services_json, raw_response)
        VALUES
            (%(scan_date)s, %(account_id)s, %(account_name)s, %(total_spend)s,
             %(currency)s, %(services_json)s, %(raw_response)s)
        ON CONFLICT (scan_date, account_id)
        DO UPDATE SET
            account_name = EXCLUDED.account_name,
            total_spend = EXCLUDED.total_spend,
            currency = EXCLUDED.currency,
            services_json = EXCLUDED.services_json,
            raw_response = EXCLUDED.raw_response,
            updated_at = NOW()
        RETURNING id
    """)

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, {
                    "scan_date": scan_date,
                    "account_id": account_id,
                    "account_name": account_name,
                    "total_spend": Decimal(str(total_spend)),
                    "currency": currency,
                    "services_json": Json(services) if services else None,
                    "raw_response": Json(data)
                })
                result = cur.fetchone()
                logger.info(f"Saved snapshot for account {account_id} on {scan_date}: id={result[0]}")
                return True
    except Exception as e:
        logger.error(f"Failed to save snapshot for {account_id} on {scan_date}: {e}")
        return False


# ============================================================================
# T013: get_historical_trend - Query cost data for comparison
# ============================================================================

def get_historical_trend(
    account_id: Optional[str] = None,
    days: int = 7,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None
) -> list[dict]:
    """
    Get historical cost trend data for comparison reports.

    Args:
        account_id: Filter by specific account (optional, None = all accounts)
        days: Number of days to look back from today (default: 7)
        start_date: Explicit start date (overrides days if provided)
        end_date: Explicit end date (default: today)

    Returns:
        List of cost records with daily totals
    """
    # Calculate date range
    if end_date is None:
        end_date = date.today()
    if start_date is None:
        start_date = end_date - timedelta(days=days)

    # Build query with optional account filter
    query = """
        SELECT
            scan_date,
            account_id,
            account_name,
            total_spend,
            currency,
            services_json,
            created_at
        FROM cost_snapshots
        WHERE scan_date BETWEEN %(start_date)s AND %(end_date)s
    """
    params = {"start_date": start_date, "end_date": end_date}

    if account_id:
        query += " AND account_id = %(account_id)s"
        params["account_id"] = account_id

    query += " ORDER BY scan_date DESC, account_id"

    try:
        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query, params)
                results = cur.fetchall()

                # Convert to serializable format
                records = []
                for row in results:
                    record = dict(row)
                    record["scan_date"] = record["scan_date"].isoformat()
                    record["total_spend"] = float(record["total_spend"])
                    record["created_at"] = record["created_at"].isoformat()
                    records.append(record)

                logger.info(f"Retrieved {len(records)} records from {start_date} to {end_date}")
                return records
    except Exception as e:
        logger.error(f"Failed to get historical trend: {e}")
        return []


def get_comparison_data(current_days: int = 7) -> dict:
    """
    Get data for week-over-week comparison report.

    Returns:
        dict with 'current_week', 'previous_week', and computed 'deltas'
    """
    today = date.today()

    # Current period (last 7 days)
    current_end = today
    current_start = today - timedelta(days=current_days)

    # Previous period (7 days before current)
    previous_end = current_start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=current_days)

    current_data = get_historical_trend(start_date=current_start, end_date=current_end)
    previous_data = get_historical_trend(start_date=previous_start, end_date=previous_end)

    # Aggregate by account
    def aggregate_by_account(records: list) -> dict:
        totals = {}
        for record in records:
            aid = record["account_id"]
            if aid not in totals:
                totals[aid] = {
                    "account_id": aid,
                    "account_name": record.get("account_name"),
                    "total_spend": 0.0,
                    "days": 0
                }
            totals[aid]["total_spend"] += record["total_spend"]
            totals[aid]["days"] += 1
        return totals

    current_totals = aggregate_by_account(current_data)
    previous_totals = aggregate_by_account(previous_data)

    # Compute deltas
    deltas = {}
    all_accounts = set(current_totals.keys()) | set(previous_totals.keys())
    for aid in all_accounts:
        current = current_totals.get(aid, {}).get("total_spend", 0.0)
        previous = previous_totals.get(aid, {}).get("total_spend", 0.0)
        delta = current - previous
        pct_change = (delta / previous * 100) if previous > 0 else 0.0
        deltas[aid] = {
            "account_id": aid,
            "account_name": current_totals.get(aid, {}).get("account_name")
                           or previous_totals.get(aid, {}).get("account_name"),
            "current_spend": current,
            "previous_spend": previous,
            "delta": delta,
            "pct_change": round(pct_change, 2)
        }

    return {
        "current_period": {
            "start_date": current_start.isoformat(),
            "end_date": current_end.isoformat(),
            "accounts": list(current_totals.values())
        },
        "previous_period": {
            "start_date": previous_start.isoformat(),
            "end_date": previous_end.isoformat(),
            "accounts": list(previous_totals.values())
        },
        "deltas": list(deltas.values())
    }


# ============================================================================
# T014: save_waste_metric - Store waste/hygiene data
# ============================================================================

def save_waste_metric(
    account_id: str,
    scan_date: date,
    resource_type: str,
    resource_id: str,
    data: dict,
    resource_name: Optional[str] = None,
    estimated_waste: Optional[float] = None
) -> bool:
    """
    Save a waste/hygiene metric.

    Args:
        account_id: 12-digit AWS account ID
        scan_date: Date the waste was detected
        resource_type: Type of waste (unused_ec2, unattached_ebs, etc.)
        resource_id: AWS resource identifier
        data: Raw AWS API response
        resource_name: Human-readable name/tag (optional)
        estimated_waste: Estimated monthly cost if unchanged (optional)

    Returns:
        bool: True if successful
    """
    valid_types = [
        # Original types
        "unused_ec2", "unattached_ebs", "idle_rds",
        "stale_snapshot", "unused_eip", "idle_nat_gateway",
        # Types from fetch_waste_metrics.py
        "ec2_stopped_instance", "ebs_unattached_volume",
        "ec2_unused_eip", "ebs_old_snapshot"
    ]
    if resource_type not in valid_types:
        logger.error(f"Invalid resource_type: {resource_type}. Must be one of {valid_types}")
        return False

    query = sql.SQL("""
        INSERT INTO waste_metrics
            (scan_date, account_id, resource_type, resource_id, resource_name,
             estimated_monthly_cost, raw_response)
        VALUES
            (%(scan_date)s, %(account_id)s, %(resource_type)s, %(resource_id)s,
             %(resource_name)s, %(estimated_monthly_cost)s, %(raw_response)s)
        ON CONFLICT (scan_date, account_id, resource_type, resource_id)
        DO UPDATE SET
            resource_name = EXCLUDED.resource_name,
            estimated_monthly_cost = EXCLUDED.estimated_monthly_cost,
            raw_response = EXCLUDED.raw_response
        RETURNING id
    """)

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, {
                    "scan_date": scan_date,
                    "account_id": account_id,
                    "resource_type": resource_type,
                    "resource_id": resource_id,
                    "resource_name": resource_name,
                    "estimated_monthly_cost": Decimal(str(estimated_waste)) if estimated_waste else None,
                    "raw_response": Json(data)
                })
                result = cur.fetchone()
                logger.info(f"Saved waste metric: {resource_type}/{resource_id} in {account_id}")
                return True
    except Exception as e:
        logger.error(f"Failed to save waste metric: {e}")
        return False


def get_waste_summary(scan_date: Optional[date] = None) -> list[dict]:
    """
    Get waste summary grouped by account and type.

    Args:
        scan_date: Date to query (default: today)

    Returns:
        List of waste summaries by account/type
    """
    if scan_date is None:
        scan_date = date.today()

    query = """
        SELECT
            account_id,
            resource_type,
            COUNT(*) as resource_count,
            SUM(estimated_monthly_cost) as total_waste
        FROM waste_metrics
        WHERE scan_date = %(scan_date)s
        GROUP BY account_id, resource_type
        ORDER BY total_waste DESC NULLS LAST
    """

    try:
        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query, {"scan_date": scan_date})
                results = cur.fetchall()

                records = []
                for row in results:
                    record = dict(row)
                    record["total_waste"] = float(record["total_waste"]) if record["total_waste"] else 0.0
                    records.append(record)

                return records
    except Exception as e:
        logger.error(f"Failed to get waste summary: {e}")
        return []


# ============================================================================
# T015: save_analysis_report - Store AI-generated reports
# ============================================================================

def save_analysis_report(
    report_date: date,
    period_start: date,
    period_end: date,
    model_used: str,
    markdown: str,
    prompt_hash: Optional[str] = None,
    generation_time_ms: Optional[int] = None
) -> Optional[str]:
    """
    Save an AI-generated analysis report.

    Reports are NEVER updated - regeneration creates new records for model comparison.

    Args:
        report_date: Date the report was generated
        period_start: Start of the analysis period
        period_end: End of the analysis period
        model_used: AI model identifier (e.g., 'claude-3-5-sonnet-20241022')
        markdown: Generated Markdown content
        prompt_hash: SHA-256 hash of the prompt (for reproducibility)
        generation_time_ms: Time to generate in milliseconds

    Returns:
        UUID of the created report, or None on failure
    """
    query = sql.SQL("""
        INSERT INTO analysis_reports
            (report_date, period_start, period_end, model_used,
             prompt_hash, report_markdown, generation_time_ms)
        VALUES
            (%(report_date)s, %(period_start)s, %(period_end)s, %(model_used)s,
             %(prompt_hash)s, %(markdown)s, %(generation_time_ms)s)
        RETURNING id
    """)

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query, {
                    "report_date": report_date,
                    "period_start": period_start,
                    "period_end": period_end,
                    "model_used": model_used,
                    "prompt_hash": prompt_hash,
                    "markdown": markdown,
                    "generation_time_ms": generation_time_ms
                })
                result = cur.fetchone()
                report_id = str(result[0])
                logger.info(f"Saved analysis report: id={report_id}, model={model_used}")
                return report_id
    except Exception as e:
        logger.error(f"Failed to save analysis report: {e}")
        return None


def get_reports(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    model_used: Optional[str] = None
) -> list[dict]:
    """
    Retrieve analysis reports with optional filters.

    Args:
        start_date: Filter by period_start >= start_date
        end_date: Filter by period_end <= end_date
        model_used: Filter by specific model

    Returns:
        List of report records (without full markdown for listing)
    """
    query = """
        SELECT
            id, report_date, period_start, period_end,
            model_used, prompt_hash, generation_time_ms, created_at,
            LENGTH(report_markdown) as report_length
        FROM analysis_reports
        WHERE 1=1
    """
    params = {}

    if start_date:
        query += " AND period_start >= %(start_date)s"
        params["start_date"] = start_date
    if end_date:
        query += " AND period_end <= %(end_date)s"
        params["end_date"] = end_date
    if model_used:
        query += " AND model_used = %(model_used)s"
        params["model_used"] = model_used

    query += " ORDER BY report_date DESC, created_at DESC"

    try:
        with get_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(query, params)
                results = cur.fetchall()

                records = []
                for row in results:
                    record = dict(row)
                    record["id"] = str(record["id"])
                    record["report_date"] = record["report_date"].isoformat()
                    record["period_start"] = record["period_start"].isoformat()
                    record["period_end"] = record["period_end"].isoformat()
                    record["created_at"] = record["created_at"].isoformat()
                    records.append(record)

                return records
    except Exception as e:
        logger.error(f"Failed to get reports: {e}")
        return []


# ============================================================================
# Health Check
# ============================================================================

def health_check() -> dict:
    """
    Check database connectivity and return status.

    Returns:
        dict with 'healthy' boolean and 'message'
    """
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.execute("SELECT COUNT(*) FROM cost_snapshots")
                snapshot_count = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM waste_metrics")
                waste_count = cur.fetchone()[0]
                cur.execute("SELECT COUNT(*) FROM analysis_reports")
                report_count = cur.fetchone()[0]

        return {
            "healthy": True,
            "message": "Database connection successful",
            "stats": {
                "cost_snapshots": snapshot_count,
                "waste_metrics": waste_count,
                "analysis_reports": report_count
            }
        }
    except Exception as e:
        return {
            "healthy": False,
            "message": f"Database connection failed: {e}",
            "stats": None
        }


# ============================================================================
# CLI for testing
# ============================================================================

# Only run health check when executed directly (not when concatenated with other scripts)
# This check prevents premature sys.exit() when used as part of a larger script
def _run_standalone_health_check():
    print("CloudSentinel DB Helper - Health Check")
    print("=" * 40)

    status = health_check()
    print(f"Healthy: {status['healthy']}")
    print(f"Message: {status['message']}")

    if status['stats']:
        print(f"Stats: {json.dumps(status['stats'], indent=2)}")

    return 0 if status['healthy'] else 1


# When running this file directly from command line, use: python db_helper.py --run-health-check
if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--run-health-check":
    sys.exit(_run_standalone_health_check())
