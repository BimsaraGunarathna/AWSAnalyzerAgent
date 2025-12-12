#!/usr/bin/env python3
"""
CloudSentinel - Query Historical Data

Queries PostgreSQL for historical cost and waste data for AI analysis.
Computes week-over-week deltas for comparison reports.

T019 [US1] Implementation
"""

import json
import logging
import os
import sys
from datetime import datetime, timedelta
from decimal import Decimal

# Import db_helper functions
# When running inline (Kestra concatenates scripts), functions are already defined
# When running as standalone module, import normally
try:
    # Check if functions are already defined (inline concatenation mode)
    get_historical_trend
    get_comparison_data
    get_connection
    health_check
except NameError:
    # Functions not defined, import from module
    from db_helper import (
        get_historical_trend,
        get_comparison_data,
        get_connection,
        health_check,
    )

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(name)s - %(message)s'
)
logger = logging.getLogger(__name__)


# =============================================================================
# Custom JSON Encoder
# =============================================================================

class DecimalEncoder(json.JSONEncoder):
    """JSON encoder that handles Decimal types."""
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        if isinstance(obj, datetime):
            return obj.isoformat()
        return super().default(obj)


# =============================================================================
# Query Functions
# =============================================================================

def get_weekly_comparison(account_id: str = None) -> dict:
    """
    Get current week vs previous week cost comparison.

    Args:
        account_id: Optional filter by account (None for all accounts)

    Returns:
        Comparison data structure for AI analysis
    """
    try:
        comparison = get_comparison_data(current_days=7)
        return comparison
    except Exception as e:
        logger.error(f"Failed to get comparison data: {e}")
        return {
            'current_week': {'total': 0, 'accounts': []},
            'previous_week': {'total': 0, 'accounts': []},
            'delta': {'absolute': 0, 'percentage': 0},
            'error': str(e)
        }


def get_waste_summary(days: int = 7, account_id: str = None) -> dict:
    """
    Get waste metrics summary for the specified period.

    Args:
        days: Number of days to look back
        account_id: Optional filter by account

    Returns:
        Waste metrics summary
    """
    try:
        with get_connection() as conn:
            cursor = conn.cursor()

            # Build query
            sql = """
                SELECT
                    resource_type,
                    COUNT(*) as count,
                    COALESCE(SUM(estimated_monthly_cost), 0) as total_estimated_cost
                FROM waste_metrics
                WHERE scan_date >= CURRENT_DATE - INTERVAL '%s days'
            """
            params = [days]

            if account_id:
                sql += " AND account_id = %s"
                params.append(account_id)

            sql += " GROUP BY resource_type ORDER BY total_estimated_cost DESC"

            cursor.execute(sql, params)
            rows = cursor.fetchall()

            by_type = {}
            total_items = 0
            total_savings = 0.0

            for row in rows:
                resource_type = row[0]
                count = row[1]
                estimated_cost = float(row[2])

                by_type[resource_type] = {
                    'count': count,
                    'estimated_monthly_cost': estimated_cost
                }
                total_items += count
                total_savings += estimated_cost

            # Get detailed waste items for the most recent scan
            cursor.execute("""
                SELECT DISTINCT ON (resource_type, resource_id)
                    resource_type, resource_id, region, recommendation, estimated_monthly_cost
                FROM waste_metrics
                WHERE scan_date >= CURRENT_DATE - INTERVAL '1 day'
                ORDER BY resource_type, resource_id, scan_date DESC
                LIMIT 50
            """)
            recent_items = cursor.fetchall()

            items = []
            for row in recent_items:
                items.append({
                    'resource_type': row[0],
                    'resource_id': row[1],
                    'region': row[2],
                    'recommendation': row[3],
                    'estimated_monthly_cost': float(row[4]) if row[4] else 0
                })

            cursor.close()

            return {
                'period_days': days,
                'total_items': total_items,
                'estimated_monthly_savings': round(total_savings, 2),
                'by_type': by_type,
                'recent_items': items
            }

    except Exception as e:
        logger.error(f"Failed to get waste summary: {e}")
        return {
            'period_days': days,
            'total_items': 0,
            'estimated_monthly_savings': 0,
            'by_type': {},
            'recent_items': [],
            'error': str(e)
        }


def get_service_breakdown(days: int = 7, account_id: str = None) -> dict:
    """
    Get cost breakdown by AWS service from stored data.

    Args:
        days: Number of days to analyze
        account_id: Optional filter by account

    Returns:
        Service breakdown from raw_response data
    """
    try:
        with get_connection() as conn:
            cursor = conn.cursor()

            # Query raw_response JSONB for service breakdown
            sql = """
                SELECT
                    account_id,
                    scan_date,
                    raw_response
                FROM cost_snapshots
                WHERE scan_date >= CURRENT_DATE - INTERVAL '%s days'
            """
            params = [days]

            if account_id:
                sql += " AND account_id = %s"
                params.append(account_id)

            sql += " ORDER BY scan_date DESC"

            cursor.execute(sql, params)
            rows = cursor.fetchall()

            # Aggregate service costs from raw responses
            service_totals = {}

            for row in rows:
                raw_response = row[2]
                if not raw_response:
                    continue

                # Parse Cost Explorer response structure
                results_by_time = raw_response.get('ResultsByTime', [])
                for time_period in results_by_time:
                    for group in time_period.get('Groups', []):
                        keys = group.get('Keys', [])
                        if len(keys) >= 1:
                            service = keys[0]  # First key is SERVICE
                            metrics = group.get('Metrics', {})
                            cost = float(metrics.get('UnblendedCost', {}).get('Amount', 0))

                            if service not in service_totals:
                                service_totals[service] = 0.0
                            service_totals[service] += cost

            cursor.close()

            # Sort by cost descending
            sorted_services = sorted(
                service_totals.items(),
                key=lambda x: x[1],
                reverse=True
            )

            return {
                'period_days': days,
                'services': [
                    {'service': s, 'total_cost': round(c, 2)}
                    for s, c in sorted_services[:20]  # Top 20 services
                ],
                'total': round(sum(service_totals.values()), 2)
            }

    except Exception as e:
        logger.error(f"Failed to get service breakdown: {e}")
        return {
            'period_days': days,
            'services': [],
            'total': 0,
            'error': str(e)
        }


def build_ai_context(account_id: str = None) -> dict:
    """
    Build the full context payload for AI report generation.

    Args:
        account_id: Optional filter by account

    Returns:
        Complete context structure for generate_report.py
    """
    logger.info("Building AI context from historical data...")

    # Check database health
    db_status = health_check()
    if not db_status['healthy']:
        logger.error("Database unhealthy")
        return {'error': 'database_unhealthy', 'db_status': db_status}

    # Gather all context data
    weekly_comparison = get_weekly_comparison(account_id)
    waste_summary = get_waste_summary(days=7, account_id=account_id)
    service_breakdown = get_service_breakdown(days=7, account_id=account_id)

    # Build context structure
    context = {
        'generated_at': datetime.utcnow().isoformat(),
        'period': {
            'current_week': {
                'start': (datetime.utcnow() - timedelta(days=7)).strftime('%Y-%m-%d'),
                'end': datetime.utcnow().strftime('%Y-%m-%d')
            },
            'previous_week': {
                'start': (datetime.utcnow() - timedelta(days=14)).strftime('%Y-%m-%d'),
                'end': (datetime.utcnow() - timedelta(days=7)).strftime('%Y-%m-%d')
            }
        },
        'current_week': weekly_comparison.get('current_week', {}),
        'previous_week': weekly_comparison.get('previous_week', {}),
        'delta': weekly_comparison.get('delta', {}),
        'waste_metrics': waste_summary,
        'service_breakdown': service_breakdown,
        'organization': os.environ.get('ORGANIZATION_NAME', 'CloudSentinel')
    }

    logger.info(f"Context built: current=${context['current_week'].get('total', 0):.2f}, previous=${context['previous_week'].get('total', 0):.2f}")
    logger.info(f"Waste items: {waste_summary.get('total_items', 0)}, potential savings: ${waste_summary.get('estimated_monthly_savings', 0):.2f}/mo")

    return context


# =============================================================================
# CLI Entry Point
# =============================================================================

def main():
    """Main entry point for Kestra task execution."""
    import argparse

    parser = argparse.ArgumentParser(description='Query historical FinOps data')
    parser.add_argument('--account-id', help='Filter by specific account ID')
    parser.add_argument('--output', default='-', help='Output file (- for stdout)')
    parser.add_argument('--query', choices=['comparison', 'waste', 'services', 'context'],
                        default='context', help='Type of query to run')

    args = parser.parse_args()

    # Run the appropriate query
    if args.query == 'comparison':
        result = get_weekly_comparison(args.account_id)
    elif args.query == 'waste':
        result = get_waste_summary(account_id=args.account_id)
    elif args.query == 'services':
        result = get_service_breakdown(account_id=args.account_id)
    else:  # context (default)
        result = build_ai_context(args.account_id)

    # Output
    output = json.dumps(result, indent=2, cls=DecimalEncoder)

    if args.output == '-':
        print(output)
    else:
        with open(args.output, 'w') as f:
            f.write(output)
        logger.info(f"Results written to {args.output}")

    # Exit with error if there was an issue
    if 'error' in result:
        sys.exit(1)

    return result


if __name__ == '__main__':
    main()
