"""
CloudSentinel FinOps Query Function for Open WebUI

This function allows the AI to query cost and waste data from the PostgreSQL database
to answer user questions about their AWS spending.

To install in Open WebUI:
1. Go to Workspace > Functions
2. Click "+" to create a new function
3. Paste this code
4. Save and enable the function

Author: CloudSentinel
Version: 1.0.0
"""

import os
import json
from datetime import datetime, timedelta
from typing import Optional
from pydantic import BaseModel, Field


class Tools:
    """
    FinOps Database Query Tools for CloudSentinel.
    Allows querying AWS cost and waste data stored in PostgreSQL.
    """

    class Valves(BaseModel):
        """Configuration for the function."""
        POSTGRES_HOST: str = Field(
            default="kestra-postgres",
            description="PostgreSQL host"
        )
        POSTGRES_PORT: int = Field(
            default=5432,
            description="PostgreSQL port"
        )
        POSTGRES_USER: str = Field(
            default="kestra",
            description="PostgreSQL username"
        )
        POSTGRES_PASSWORD: str = Field(
            default="",
            description="PostgreSQL password"
        )
        POSTGRES_DB: str = Field(
            default="finops_data",
            description="FinOps database name"
        )

    def __init__(self):
        self.valves = self.Valves()
        self._conn = None

    def _get_connection(self):
        """Get or create database connection."""
        if self._conn is None or self._conn.closed:
            import psycopg2
            self._conn = psycopg2.connect(
                host=self.valves.POSTGRES_HOST,
                port=self.valves.POSTGRES_PORT,
                user=self.valves.POSTGRES_USER,
                password=self.valves.POSTGRES_PASSWORD,
                dbname=self.valves.POSTGRES_DB
            )
        return self._conn

    def get_cost_summary(
        self,
        days: int = 7,
        account_id: Optional[str] = None
    ) -> str:
        """
        Get a summary of AWS costs for the specified period.

        :param days: Number of days to look back (default: 7)
        :param account_id: Optional specific AWS account ID to filter
        :return: JSON string with cost summary
        """
        try:
            conn = self._get_connection()
            cursor = conn.cursor()

            query = """
                SELECT
                    account_id,
                    SUM(total_spend) as total_cost,
                    COUNT(*) as data_points,
                    MIN(scan_date) as earliest_date,
                    MAX(scan_date) as latest_date
                FROM cost_snapshots
                WHERE scan_date >= CURRENT_DATE - INTERVAL '%s days'
            """
            params = [days]

            if account_id:
                query += " AND account_id = %s"
                params.append(account_id)

            query += " GROUP BY account_id ORDER BY total_cost DESC"

            cursor.execute(query, params)
            rows = cursor.fetchall()
            cursor.close()

            if not rows:
                return json.dumps({
                    "message": f"No cost data found for the last {days} days",
                    "accounts": []
                })

            accounts = []
            total = 0
            for row in rows:
                cost = float(row[1])
                total += cost
                accounts.append({
                    "account_id": row[0],
                    "total_cost": round(cost, 2),
                    "data_points": row[2],
                    "period": f"{row[3]} to {row[4]}"
                })

            return json.dumps({
                "period_days": days,
                "total_cost": round(total, 2),
                "accounts": accounts
            }, indent=2)

        except Exception as e:
            return json.dumps({"error": str(e)})

    def get_service_breakdown(
        self,
        days: int = 7,
        limit: int = 10
    ) -> str:
        """
        Get cost breakdown by AWS service.

        :param days: Number of days to analyze (default: 7)
        :param limit: Maximum number of services to return (default: 10)
        :return: JSON string with service costs
        """
        try:
            conn = self._get_connection()
            cursor = conn.cursor()

            # Query raw_response JSONB for service breakdown
            cursor.execute("""
                SELECT raw_response
                FROM cost_snapshots
                WHERE scan_date >= CURRENT_DATE - INTERVAL %s
                  AND raw_response IS NOT NULL
                ORDER BY scan_date DESC
            """, (f'{days} days',))

            rows = cursor.fetchall()
            cursor.close()

            service_totals = {}
            for row in rows:
                raw_response = row[0]
                if not raw_response:
                    continue

                results_by_time = raw_response.get('ResultsByTime', [])
                for time_period in results_by_time:
                    for group in time_period.get('Groups', []):
                        keys = group.get('Keys', [])
                        if keys:
                            service = keys[0]
                            metrics = group.get('Metrics', {})
                            cost = float(metrics.get('UnblendedCost', {}).get('Amount', 0))
                            service_totals[service] = service_totals.get(service, 0) + cost

            sorted_services = sorted(
                service_totals.items(),
                key=lambda x: x[1],
                reverse=True
            )[:limit]

            return json.dumps({
                "period_days": days,
                "services": [
                    {"service": s, "cost": round(c, 2)}
                    for s, c in sorted_services
                ],
                "total": round(sum(service_totals.values()), 2)
            }, indent=2)

        except Exception as e:
            return json.dumps({"error": str(e)})

    def get_waste_summary(
        self,
        days: int = 7
    ) -> str:
        """
        Get summary of identified waste/optimization opportunities.

        :param days: Number of days to look back (default: 7)
        :return: JSON string with waste metrics
        """
        try:
            conn = self._get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT
                    resource_type,
                    COUNT(*) as count,
                    COALESCE(SUM(estimated_monthly_cost), 0) as total_monthly_cost
                FROM waste_metrics
                WHERE scan_date >= CURRENT_DATE - INTERVAL %s
                GROUP BY resource_type
                ORDER BY total_monthly_cost DESC
            """, (f'{days} days',))

            rows = cursor.fetchall()
            cursor.close()

            waste_by_type = []
            total_savings = 0
            total_items = 0

            for row in rows:
                cost = float(row[2])
                total_savings += cost
                total_items += row[1]
                waste_by_type.append({
                    "type": row[0],
                    "count": row[1],
                    "potential_monthly_savings": round(cost, 2)
                })

            return json.dumps({
                "period_days": days,
                "total_waste_items": total_items,
                "total_potential_monthly_savings": round(total_savings, 2),
                "by_type": waste_by_type
            }, indent=2)

        except Exception as e:
            return json.dumps({"error": str(e)})

    def get_top_waste_items(
        self,
        limit: int = 10
    ) -> str:
        """
        Get the top waste items that should be addressed.

        :param limit: Maximum items to return (default: 10)
        :return: JSON string with top waste items
        """
        try:
            conn = self._get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT DISTINCT ON (resource_id)
                    resource_type,
                    resource_id,
                    region,
                    recommendation,
                    estimated_monthly_cost,
                    scan_date
                FROM waste_metrics
                WHERE scan_date >= CURRENT_DATE - INTERVAL '7 days'
                ORDER BY resource_id, scan_date DESC, estimated_monthly_cost DESC
                LIMIT %s
            """, (limit,))

            rows = cursor.fetchall()
            cursor.close()

            items = []
            for row in rows:
                items.append({
                    "type": row[0],
                    "resource_id": row[1],
                    "region": row[2],
                    "recommendation": row[3],
                    "monthly_cost": round(float(row[4]) if row[4] else 0, 2),
                    "last_seen": str(row[5])
                })

            # Sort by cost descending
            items.sort(key=lambda x: x['monthly_cost'], reverse=True)

            return json.dumps({
                "top_waste_items": items[:limit],
                "total_potential_savings": round(sum(i['monthly_cost'] for i in items), 2)
            }, indent=2)

        except Exception as e:
            return json.dumps({"error": str(e)})

    def get_latest_report(self) -> str:
        """
        Get the most recent FinOps analysis report.

        :return: The latest report markdown content
        """
        try:
            conn = self._get_connection()
            cursor = conn.cursor()

            cursor.execute("""
                SELECT
                    report_date,
                    period_start,
                    period_end,
                    model_used,
                    report_markdown,
                    created_at
                FROM analysis_reports
                ORDER BY created_at DESC
                LIMIT 1
            """)

            row = cursor.fetchone()
            cursor.close()

            if not row:
                return json.dumps({"message": "No reports found"})

            return json.dumps({
                "report_date": str(row[0]),
                "period": f"{row[1]} to {row[2]}",
                "model_used": row[3],
                "report": row[4],
                "generated_at": str(row[5])
            }, indent=2)

        except Exception as e:
            return json.dumps({"error": str(e)})

    def compare_periods(
        self,
        current_days: int = 7,
        compare_days: int = 7
    ) -> str:
        """
        Compare costs between current period and previous period.

        :param current_days: Days in current period (default: 7)
        :param compare_days: Days in comparison period (default: 7)
        :return: JSON string with comparison data
        """
        try:
            conn = self._get_connection()
            cursor = conn.cursor()

            # Current period
            cursor.execute("""
                SELECT COALESCE(SUM(total_spend), 0)
                FROM cost_snapshots
                WHERE scan_date >= CURRENT_DATE - INTERVAL %s
            """, (f'{current_days} days',))
            current_total = float(cursor.fetchone()[0])

            # Previous period
            cursor.execute("""
                SELECT COALESCE(SUM(total_spend), 0)
                FROM cost_snapshots
                WHERE scan_date >= CURRENT_DATE - INTERVAL %s
                  AND scan_date < CURRENT_DATE - INTERVAL %s
            """, (f'{current_days + compare_days} days', f'{current_days} days'))
            previous_total = float(cursor.fetchone()[0])

            cursor.close()

            if previous_total > 0:
                change_pct = ((current_total - previous_total) / previous_total) * 100
            else:
                change_pct = 0 if current_total == 0 else 100

            return json.dumps({
                "current_period": {
                    "days": current_days,
                    "total": round(current_total, 2)
                },
                "previous_period": {
                    "days": compare_days,
                    "total": round(previous_total, 2)
                },
                "change": {
                    "absolute": round(current_total - previous_total, 2),
                    "percentage": round(change_pct, 1)
                },
                "trend": "increasing" if change_pct > 5 else "decreasing" if change_pct < -5 else "stable"
            }, indent=2)

        except Exception as e:
            return json.dumps({"error": str(e)})
