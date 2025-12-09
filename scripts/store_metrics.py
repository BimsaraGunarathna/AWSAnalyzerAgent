#!/usr/bin/env python3
"""
CloudSentinel - Store Metrics

Persists fetched AWS cost and waste data to PostgreSQL.
Constitution Principle VI: Data stored BEFORE AI processing.

T018 [US1] Implementation
CRITICAL: This script commits data BEFORE any AI processing occurs.
"""

import json
import logging
import os
import sys
from datetime import datetime

# Import db_helper functions
from db_helper import (
    save_snapshot,
    save_waste_metric,
    health_check,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(name)s - %(message)s'
)
logger = logging.getLogger(__name__)


# =============================================================================
# Store Cost Snapshots
# =============================================================================

def store_cost_data(cost_results: list[dict]) -> dict:
    """
    Store cost data from fetch_aws_costs.py into cost_snapshots table.

    Args:
        cost_results: List of cost result dicts from fetch_aws_costs.py

    Returns:
        Summary dict with success/failure counts
    """
    summary = {
        'processed': 0,
        'succeeded': 0,
        'failed': 0,
        'accounts': []
    }

    for result in cost_results:
        summary['processed'] += 1
        account_id = result.get('account_id', 'unknown')

        account_result = {
            'account_id': account_id,
            'success': False,
            'error': None
        }

        # Skip failed fetches
        if not result.get('success'):
            logger.warning(f"Skipping account {account_id}: fetch failed")
            account_result['error'] = result.get('error', 'fetch_failed')
            summary['failed'] += 1
            summary['accounts'].append(account_result)
            continue

        try:
            # Save snapshot to database
            success = save_snapshot(
                account_id=account_id,
                scan_date=result.get('scan_date', datetime.utcnow().strftime('%Y-%m-%d')),
                total_spend=result.get('total_spend', 0.0),
                data=result.get('raw_response', {})
            )

            if success:
                logger.info(f"Stored cost snapshot for account {account_id}")
                account_result['success'] = True
                summary['succeeded'] += 1
            else:
                logger.error(f"Failed to store snapshot for account {account_id}")
                account_result['error'] = 'db_save_failed'
                summary['failed'] += 1

        except Exception as e:
            logger.error(f"Exception storing cost data for {account_id}: {e}")
            account_result['error'] = str(e)
            summary['failed'] += 1

        summary['accounts'].append(account_result)

    logger.info(f"Cost storage complete: {summary['succeeded']}/{summary['processed']} succeeded")
    return summary


# =============================================================================
# Store Waste Metrics
# =============================================================================

def store_waste_data(waste_results: list[dict]) -> dict:
    """
    Store waste metrics from fetch_waste_metrics.py into waste_metrics table.

    Args:
        waste_results: List of waste result dicts from fetch_waste_metrics.py

    Returns:
        Summary dict with success/failure counts
    """
    summary = {
        'processed': 0,
        'succeeded': 0,
        'failed': 0,
        'items': []
    }

    for result in waste_results:
        account_id = result.get('account_id', 'unknown')
        scan_date = result.get('scan_date', datetime.utcnow().strftime('%Y-%m-%d'))

        # Skip failed fetches
        if not result.get('success'):
            logger.warning(f"Skipping waste data for account {account_id}: fetch failed")
            continue

        # Process each waste item
        for item in result.get('waste_items', []):
            summary['processed'] += 1

            item_result = {
                'account_id': account_id,
                'resource_id': item.get('resource_id', 'unknown'),
                'success': False,
                'error': None
            }

            try:
                # Save waste metric to database
                success = save_waste_metric(
                    account_id=account_id,
                    scan_date=scan_date,
                    resource_type=item.get('resource_type', 'unknown'),
                    resource_id=item.get('resource_id', 'unknown'),
                    data=item.get('raw_response', {}),
                    region=item.get('region'),
                    recommendation=item.get('recommendation'),
                    estimated_monthly_cost=item.get('details', {}).get('estimated_monthly_cost')
                )

                if success:
                    logger.debug(f"Stored waste metric: {item.get('resource_id')}")
                    item_result['success'] = True
                    summary['succeeded'] += 1
                else:
                    logger.warning(f"Failed to store waste metric: {item.get('resource_id')}")
                    item_result['error'] = 'db_save_failed'
                    summary['failed'] += 1

            except Exception as e:
                logger.error(f"Exception storing waste metric: {e}")
                item_result['error'] = str(e)
                summary['failed'] += 1

            summary['items'].append(item_result)

    logger.info(f"Waste storage complete: {summary['succeeded']}/{summary['processed']} succeeded")
    return summary


# =============================================================================
# Main Entry Point
# =============================================================================

def store_all_metrics(
    cost_file: str = None,
    waste_file: str = None,
    cost_data: list[dict] = None,
    waste_data: list[dict] = None
) -> dict:
    """
    Store all fetched metrics to database.

    Args:
        cost_file: Path to JSON file with cost results
        waste_file: Path to JSON file with waste results
        cost_data: Direct cost results (alternative to file)
        waste_data: Direct waste results (alternative to file)

    Returns:
        Combined summary of all storage operations
    """
    # Check database health first
    db_status = health_check()
    if not db_status['healthy']:
        logger.error(f"Database unhealthy: {db_status}")
        return {
            'success': False,
            'error': 'database_unhealthy',
            'db_status': db_status
        }

    logger.info("Database connection healthy, proceeding with storage")

    results = {
        'success': True,
        'cost_storage': None,
        'waste_storage': None,
        'timestamp': datetime.utcnow().isoformat()
    }

    # Load cost data from file if provided
    if cost_file and not cost_data:
        try:
            with open(cost_file, 'r') as f:
                cost_data = json.load(f)
            logger.info(f"Loaded cost data from {cost_file}")
        except Exception as e:
            logger.error(f"Failed to load cost file: {e}")
            results['success'] = False
            results['cost_storage'] = {'error': str(e)}

    # Load waste data from file if provided
    if waste_file and not waste_data:
        try:
            with open(waste_file, 'r') as f:
                waste_data = json.load(f)
            logger.info(f"Loaded waste data from {waste_file}")
        except Exception as e:
            logger.error(f"Failed to load waste file: {e}")
            results['success'] = False
            results['waste_storage'] = {'error': str(e)}

    # Store cost data
    if cost_data:
        logger.info("Storing cost snapshots...")
        results['cost_storage'] = store_cost_data(cost_data)
        if results['cost_storage']['failed'] > 0:
            results['success'] = False

    # Store waste data
    if waste_data:
        logger.info("Storing waste metrics...")
        results['waste_storage'] = store_waste_data(waste_data)
        if results['waste_storage']['failed'] > 0:
            results['success'] = False

    # Log summary
    logger.info("=" * 60)
    logger.info("Storage Summary:")
    if results['cost_storage']:
        cs = results['cost_storage']
        logger.info(f"  Cost snapshots: {cs['succeeded']}/{cs['processed']} stored")
    if results['waste_storage']:
        ws = results['waste_storage']
        logger.info(f"  Waste metrics: {ws['succeeded']}/{ws['processed']} stored")
    logger.info(f"  Overall success: {results['success']}")
    logger.info("=" * 60)

    return results


# =============================================================================
# CLI Entry Point
# =============================================================================

def main():
    """Main entry point for Kestra task execution."""
    import argparse

    parser = argparse.ArgumentParser(description='Store AWS metrics to database')
    parser.add_argument('--cost-file', help='Path to cost data JSON file')
    parser.add_argument('--waste-file', help='Path to waste data JSON file')
    parser.add_argument('--output', default='-', help='Output file for results (- for stdout)')

    args = parser.parse_args()

    if not args.cost_file and not args.waste_file:
        logger.error("At least one of --cost-file or --waste-file required")
        sys.exit(1)

    results = store_all_metrics(
        cost_file=args.cost_file,
        waste_file=args.waste_file
    )

    output = json.dumps(results, indent=2, default=str)

    if args.output == '-':
        print(output)
    else:
        with open(args.output, 'w') as f:
            f.write(output)
        logger.info(f"Results written to {args.output}")

    # Exit with error code if storage failed
    if not results['success']:
        sys.exit(1)

    return results


if __name__ == '__main__':
    main()
