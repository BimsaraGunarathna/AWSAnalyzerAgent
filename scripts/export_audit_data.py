#!/usr/bin/env python3
"""
CloudSentinel - Export Audit Data

Exports cost and waste data to CSV format for compliance auditing.
Constitution Principle VI: Data accessible independently of AI processing.

T031 [US3] Implementation
"""

import csv
import json
import logging
import os
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from io import StringIO

# Import db_helper functions
# When running inline (Kestra concatenates scripts), functions are already defined
# When running as standalone module, import normally
try:
    # Check if functions are already defined (inline concatenation mode)
    get_connection
    health_check
except NameError:
    # Functions not defined, import from module
    from db_helper import get_connection, health_check

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(name)s - %(message)s'
)
logger = logging.getLogger(__name__)


# =============================================================================
# Export Functions
# =============================================================================

def export_cost_snapshots(
    start_date: str,
    end_date: str,
    account_id: str = None,
    output_file: str = None
) -> str:
    """
    Export cost snapshots to CSV.

    Args:
        start_date: Start date (YYYY-MM-DD)
        end_date: End date (YYYY-MM-DD)
        account_id: Optional filter by account
        output_file: Output file path (None for StringIO)

    Returns:
        CSV content as string or file path
    """
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()

        sql = """
            SELECT
                id,
                scan_date,
                account_id,
                total_spend,
                created_at,
                updated_at
            FROM cost_snapshots
            WHERE scan_date BETWEEN %s AND %s
        """
        params = [start_date, end_date]

        if account_id:
            sql += " AND account_id = %s"
            params.append(account_id)

        sql += " ORDER BY scan_date, account_id"

        cursor.execute(sql, params)
        rows = cursor.fetchall()
        cursor.close()

        # Write to CSV
        output = StringIO() if not output_file else open(output_file, 'w', newline='')

        writer = csv.writer(output)
        writer.writerow([
            'id', 'scan_date', 'account_id', 'total_spend_usd',
            'created_at', 'updated_at'
        ])

        for row in rows:
            writer.writerow([
                str(row[0]),  # UUID
                str(row[1]),  # date
                row[2],       # account_id
                float(row[3]) if row[3] else 0,  # Decimal to float
                row[4].isoformat() if row[4] else '',
                row[5].isoformat() if row[5] else ''
            ])

        if output_file:
            output.close()
            logger.info(f"Exported {len(rows)} cost snapshots to {output_file}")
            return output_file
        else:
            result = output.getvalue()
            output.close()
            return result

    except Exception as e:
        logger.error(f"Failed to export cost snapshots: {e}")
        raise
    finally:
        if conn:
            conn.close()


def export_waste_metrics(
    start_date: str,
    end_date: str,
    account_id: str = None,
    resource_type: str = None,
    output_file: str = None
) -> str:
    """
    Export waste metrics to CSV.

    Args:
        start_date: Start date (YYYY-MM-DD)
        end_date: End date (YYYY-MM-DD)
        account_id: Optional filter by account
        resource_type: Optional filter by resource type
        output_file: Output file path (None for StringIO)

    Returns:
        CSV content as string or file path
    """
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()

        sql = """
            SELECT
                id,
                scan_date,
                account_id,
                resource_type,
                resource_id,
                region,
                recommendation,
                estimated_monthly_cost,
                created_at
            FROM waste_metrics
            WHERE scan_date BETWEEN %s AND %s
        """
        params = [start_date, end_date]

        if account_id:
            sql += " AND account_id = %s"
            params.append(account_id)

        if resource_type:
            sql += " AND resource_type = %s"
            params.append(resource_type)

        sql += " ORDER BY scan_date, account_id, resource_type"

        cursor.execute(sql, params)
        rows = cursor.fetchall()
        cursor.close()

        # Write to CSV
        output = StringIO() if not output_file else open(output_file, 'w', newline='')

        writer = csv.writer(output)
        writer.writerow([
            'id', 'scan_date', 'account_id', 'resource_type', 'resource_id',
            'region', 'recommendation', 'estimated_monthly_cost_usd', 'created_at'
        ])

        for row in rows:
            writer.writerow([
                str(row[0]),  # UUID
                str(row[1]),  # date
                row[2],       # account_id
                row[3],       # resource_type
                row[4],       # resource_id
                row[5] or '',  # region
                row[6] or '',  # recommendation
                float(row[7]) if row[7] else 0,  # Decimal to float
                row[8].isoformat() if row[8] else ''
            ])

        if output_file:
            output.close()
            logger.info(f"Exported {len(rows)} waste metrics to {output_file}")
            return output_file
        else:
            result = output.getvalue()
            output.close()
            return result

    except Exception as e:
        logger.error(f"Failed to export waste metrics: {e}")
        raise
    finally:
        if conn:
            conn.close()


def export_analysis_reports(
    start_date: str = None,
    end_date: str = None,
    model_used: str = None,
    output_file: str = None,
    include_content: bool = False
) -> str:
    """
    Export analysis reports metadata to CSV.

    Args:
        start_date: Optional start date filter
        end_date: Optional end date filter
        model_used: Optional filter by model
        output_file: Output file path (None for StringIO)
        include_content: Include full report markdown (large!)

    Returns:
        CSV content as string or file path
    """
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()

        columns = [
            'id', 'report_date', 'period_start', 'period_end',
            'model_used', 'prompt_hash', 'created_at'
        ]
        if include_content:
            columns.append('report_markdown')

        sql = f"SELECT {', '.join(columns)} FROM analysis_reports WHERE 1=1"
        params = []

        if start_date:
            sql += " AND report_date >= %s"
            params.append(start_date)

        if end_date:
            sql += " AND report_date <= %s"
            params.append(end_date)

        if model_used:
            sql += " AND model_used = %s"
            params.append(model_used)

        sql += " ORDER BY created_at DESC"

        cursor.execute(sql, params)
        rows = cursor.fetchall()
        cursor.close()

        # Write to CSV
        output = StringIO() if not output_file else open(output_file, 'w', newline='')

        writer = csv.writer(output)
        header = [
            'id', 'report_date', 'period_start', 'period_end',
            'model_used', 'prompt_hash', 'created_at'
        ]
        if include_content:
            header.append('report_markdown')
        writer.writerow(header)

        for row in rows:
            csv_row = [
                str(row[0]),  # UUID
                str(row[1]) if row[1] else '',  # report_date
                str(row[2]) if row[2] else '',  # period_start
                str(row[3]) if row[3] else '',  # period_end
                row[4] or '',  # model_used
                row[5] or '',  # prompt_hash
                row[6].isoformat() if row[6] else ''
            ]
            if include_content:
                csv_row.append(row[7] or '')
            writer.writerow(csv_row)

        if output_file:
            output.close()
            logger.info(f"Exported {len(rows)} analysis reports to {output_file}")
            return output_file
        else:
            result = output.getvalue()
            output.close()
            return result

    except Exception as e:
        logger.error(f"Failed to export analysis reports: {e}")
        raise
    finally:
        if conn:
            conn.close()


def export_full_audit(
    start_date: str,
    end_date: str,
    output_dir: str,
    account_id: str = None
) -> dict:
    """
    Export all audit data to a directory.

    Args:
        start_date: Start date (YYYY-MM-DD)
        end_date: End date (YYYY-MM-DD)
        output_dir: Directory for output files
        account_id: Optional filter by account

    Returns:
        Dict with export results
    """
    import os

    # Ensure output directory exists
    os.makedirs(output_dir, exist_ok=True)

    timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')

    results = {
        'timestamp': timestamp,
        'period': {'start': start_date, 'end': end_date},
        'account_filter': account_id,
        'files': {}
    }

    # Export cost snapshots
    costs_file = os.path.join(output_dir, f'cost_snapshots_{timestamp}.csv')
    try:
        export_cost_snapshots(start_date, end_date, account_id, costs_file)
        results['files']['cost_snapshots'] = costs_file
    except Exception as e:
        results['files']['cost_snapshots'] = f'ERROR: {e}'

    # Export waste metrics
    waste_file = os.path.join(output_dir, f'waste_metrics_{timestamp}.csv')
    try:
        export_waste_metrics(start_date, end_date, account_id, None, waste_file)
        results['files']['waste_metrics'] = waste_file
    except Exception as e:
        results['files']['waste_metrics'] = f'ERROR: {e}'

    # Export analysis reports
    reports_file = os.path.join(output_dir, f'analysis_reports_{timestamp}.csv')
    try:
        export_analysis_reports(start_date, end_date, None, reports_file, include_content=False)
        results['files']['analysis_reports'] = reports_file
    except Exception as e:
        results['files']['analysis_reports'] = f'ERROR: {e}'

    # Create manifest
    manifest_file = os.path.join(output_dir, f'audit_manifest_{timestamp}.json')
    with open(manifest_file, 'w') as f:
        json.dump(results, f, indent=2)
    results['files']['manifest'] = manifest_file

    logger.info(f"Full audit export complete: {output_dir}")
    return results


def export_summary_report(
    start_date: str,
    end_date: str,
    output_file: str = None
) -> str:
    """
    Export a summary report for the period.

    Args:
        start_date: Start date (YYYY-MM-DD)
        end_date: End date (YYYY-MM-DD)
        output_file: Output file path

    Returns:
        Summary report as string
    """
    conn = None
    try:
        conn = get_connection()
        cursor = conn.cursor()

        # Get cost summary
        cursor.execute("""
            SELECT
                COUNT(DISTINCT account_id) as accounts,
                COUNT(*) as snapshots,
                SUM(total_spend) as total_spend,
                AVG(total_spend) as avg_daily_spend
            FROM cost_snapshots
            WHERE scan_date BETWEEN %s AND %s
        """, [start_date, end_date])
        cost_row = cursor.fetchone()

        # Get waste summary
        cursor.execute("""
            SELECT
                COUNT(*) as total_items,
                COUNT(DISTINCT resource_type) as types,
                SUM(COALESCE(estimated_monthly_cost, 0)) as total_savings
            FROM waste_metrics
            WHERE scan_date BETWEEN %s AND %s
        """, [start_date, end_date])
        waste_row = cursor.fetchone()

        # Get report count
        cursor.execute("""
            SELECT COUNT(*) FROM analysis_reports
            WHERE period_start >= %s AND period_end <= %s
        """, [start_date, end_date])
        report_count = cursor.fetchone()[0]

        cursor.close()

        summary = f"""# CloudSentinel Audit Summary Report

**Generated**: {datetime.utcnow().isoformat()}
**Period**: {start_date} to {end_date}

## Cost Data Summary

| Metric | Value |
|--------|-------|
| Accounts Tracked | {cost_row[0] or 0} |
| Cost Snapshots | {cost_row[1] or 0} |
| Total Spend | ${float(cost_row[2] or 0):,.2f} |
| Avg Daily Spend | ${float(cost_row[3] or 0):,.2f} |

## Waste Metrics Summary

| Metric | Value |
|--------|-------|
| Total Waste Items | {waste_row[0] or 0} |
| Resource Types | {waste_row[1] or 0} |
| Est. Monthly Savings | ${float(waste_row[2] or 0):,.2f} |

## AI Reports Generated

| Metric | Value |
|--------|-------|
| Reports Generated | {report_count} |

---

*This report was generated directly from PostgreSQL without AI processing.*
*Constitution Principle VI: Data Sovereignty*
"""

        if output_file:
            with open(output_file, 'w') as f:
                f.write(summary)
            logger.info(f"Summary report written to {output_file}")

        return summary

    except Exception as e:
        logger.error(f"Failed to generate summary: {e}")
        raise
    finally:
        if conn:
            conn.close()


# =============================================================================
# CLI Entry Point
# =============================================================================

def main():
    """Main entry point for audit data export."""
    import argparse

    parser = argparse.ArgumentParser(description='Export CloudSentinel audit data to CSV')
    parser.add_argument('--start-date', required=True, help='Start date (YYYY-MM-DD)')
    parser.add_argument('--end-date', required=True, help='End date (YYYY-MM-DD)')
    parser.add_argument('--account-id', help='Filter by account ID')
    parser.add_argument('--output-dir', default='./audit_export', help='Output directory')
    parser.add_argument('--type', choices=['costs', 'waste', 'reports', 'all', 'summary'],
                        default='all', help='Type of data to export')
    parser.add_argument('--format', choices=['csv', 'json'], default='csv', help='Output format')

    args = parser.parse_args()

    # Check database health
    status = health_check()
    if not status['healthy']:
        logger.error(f"Database unhealthy: {status}")
        sys.exit(1)

    logger.info(f"Starting export: {args.type} from {args.start_date} to {args.end_date}")

    try:
        if args.type == 'costs':
            output_file = f"{args.output_dir}/cost_snapshots.csv"
            os.makedirs(args.output_dir, exist_ok=True)
            export_cost_snapshots(args.start_date, args.end_date, args.account_id, output_file)
            print(f"Exported to: {output_file}")

        elif args.type == 'waste':
            output_file = f"{args.output_dir}/waste_metrics.csv"
            os.makedirs(args.output_dir, exist_ok=True)
            export_waste_metrics(args.start_date, args.end_date, args.account_id, None, output_file)
            print(f"Exported to: {output_file}")

        elif args.type == 'reports':
            output_file = f"{args.output_dir}/analysis_reports.csv"
            os.makedirs(args.output_dir, exist_ok=True)
            export_analysis_reports(args.start_date, args.end_date, None, output_file)
            print(f"Exported to: {output_file}")

        elif args.type == 'summary':
            output_file = f"{args.output_dir}/audit_summary.md"
            os.makedirs(args.output_dir, exist_ok=True)
            summary = export_summary_report(args.start_date, args.end_date, output_file)
            print(summary)

        else:  # all
            results = export_full_audit(
                args.start_date,
                args.end_date,
                args.output_dir,
                args.account_id
            )
            print(f"Full audit export complete:")
            for name, path in results['files'].items():
                print(f"  - {name}: {path}")

    except Exception as e:
        logger.error(f"Export failed: {e}")
        sys.exit(1)


# Only auto-execute when running as standalone script (not when inlined by Kestra)
# Kestra inline scripts call main() explicitly after setting sys.argv
if __name__ == '__main__' and not os.environ.get('KESTRA_INLINE_EXECUTION'):
    main()
