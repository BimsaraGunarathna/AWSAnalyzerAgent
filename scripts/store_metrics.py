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
from pathlib import Path

# Import db_helper functions
# When running inline (Kestra concatenates scripts), functions are already defined
# When running as standalone module, import normally
try:
    # Check if functions are already defined (inline concatenation mode)
    save_snapshot
    save_waste_metric
    health_check
except NameError:
    # Functions not defined, import from module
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
# Input Validation
# =============================================================================

def validate_input_file(file_path: str, file_type: str) -> tuple[bool, str, any]:
    """
    Validate that an input file exists, is readable, and contains valid JSON.

    Args:
        file_path: Path to the file to validate
        file_type: Human-readable type for error messages (e.g., "cost", "waste")

    Returns:
        Tuple of (is_valid, error_message, parsed_data)
        - is_valid: True if file is valid
        - error_message: Description of the error if invalid, None if valid
        - parsed_data: Parsed JSON data if valid, None if invalid
    """
    if not file_path:
        return False, f"No {file_type} file path provided", None

    path = Path(file_path)

    # Check if file exists
    if not path.exists():
        cwd = os.getcwd()
        available_files = list(Path(cwd).glob('*.json'))
        available_list = ', '.join([f.name for f in available_files[:10]]) or 'none'
        return False, (
            f"{file_type.capitalize()} file not found: '{file_path}'\n"
            f"  Working directory: {cwd}\n"
            f"  Available JSON files: {available_list}"
        ), None

    # Check if it's a file (not directory)
    if not path.is_file():
        return False, f"{file_type.capitalize()} path is not a file: '{file_path}'", None

    # Check file size
    file_size = path.stat().st_size
    if file_size == 0:
        return False, f"{file_type.capitalize()} file is empty: '{file_path}'", None

    # Try to read and parse JSON
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()

        # Try to parse JSON
        try:
            data = json.loads(content)
        except json.JSONDecodeError as e:
            # Show first 200 chars of content for debugging
            preview = content[:200] + ('...' if len(content) > 200 else '')
            return False, (
                f"{file_type.capitalize()} file contains invalid JSON: '{file_path}'\n"
                f"  Parse error: {e}\n"
                f"  File size: {file_size} bytes\n"
                f"  Content preview: {preview}"
            ), None

        # Validate expected structure (should be a list)
        if not isinstance(data, list):
            return False, (
                f"{file_type.capitalize()} file has unexpected structure: '{file_path}'\n"
                f"  Expected: list (array) of results\n"
                f"  Got: {type(data).__name__}"
            ), None

        logger.info(f"Validated {file_type} file: '{file_path}' ({file_size} bytes, {len(data)} items)")
        return True, None, data

    except PermissionError:
        return False, f"Permission denied reading {file_type} file: '{file_path}'", None
    except Exception as e:
        return False, f"Error reading {file_type} file '{file_path}': {e}", None


def log_directory_contents(directory: str = '.'):
    """Log the contents of a directory for debugging."""
    path = Path(directory)
    if not path.exists():
        logger.warning(f"Directory does not exist: {directory}")
        return

    logger.info(f"Contents of '{path.absolute()}':")
    for item in sorted(path.iterdir()):
        item_type = 'DIR' if item.is_dir() else 'FILE'
        size = item.stat().st_size if item.is_file() else '-'
        logger.info(f"  [{item_type}] {item.name} ({size} bytes)")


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
            # Convert scan_date string to date object
            scan_date_str = result.get('scan_date', datetime.utcnow().strftime('%Y-%m-%d'))
            scan_date_obj = datetime.strptime(scan_date_str, '%Y-%m-%d').date() if isinstance(scan_date_str, str) else scan_date_str

            success = save_snapshot(
                account_id=account_id,
                scan_date=scan_date_obj,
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
                # Note: save_waste_metric expects: account_id, scan_date, resource_type,
                # resource_id, data, resource_name (optional), estimated_waste (optional)
                success = save_waste_metric(
                    account_id=account_id,
                    scan_date=datetime.strptime(scan_date, '%Y-%m-%d').date() if isinstance(scan_date, str) else scan_date,
                    resource_type=item.get('resource_type', 'unknown'),
                    resource_id=item.get('resource_id', 'unknown'),
                    data=item.get('raw_response', {}),
                    resource_name=item.get('details', {}).get('name'),
                    estimated_waste=item.get('details', {}).get('estimated_monthly_cost')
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
    # Log working directory and input parameters for debugging
    logger.info("=" * 60)
    logger.info("Store Metrics - Starting")
    logger.info(f"  Working directory: {os.getcwd()}")
    logger.info(f"  Cost file: {cost_file or 'not provided'}")
    logger.info(f"  Waste file: {waste_file or 'not provided'}")
    logger.info("=" * 60)

    # Log directory contents for debugging
    log_directory_contents('.')

    results = {
        'success': True,
        'cost_storage': None,
        'waste_storage': None,
        'timestamp': datetime.utcnow().isoformat(),
        'input_validation': {}
    }

    # Validate and load cost data from file if provided
    if cost_file and not cost_data:
        is_valid, error_msg, cost_data = validate_input_file(cost_file, 'cost')
        results['input_validation']['cost_file'] = {
            'path': cost_file,
            'valid': is_valid,
            'error': error_msg
        }
        if not is_valid:
            logger.error(f"Cost file validation failed:\n{error_msg}")
            results['success'] = False
            results['cost_storage'] = {'error': error_msg, 'processed': 0, 'succeeded': 0, 'failed': 0}

    # Validate and load waste data from file if provided
    if waste_file and not waste_data:
        is_valid, error_msg, waste_data = validate_input_file(waste_file, 'waste')
        results['input_validation']['waste_file'] = {
            'path': waste_file,
            'valid': is_valid,
            'error': error_msg
        }
        if not is_valid:
            # Waste file errors are warnings, not failures (waste is optional)
            logger.warning(f"Waste file validation failed (continuing with cost only):\n{error_msg}")
            results['waste_storage'] = {'error': error_msg, 'processed': 0, 'succeeded': 0, 'failed': 0}
            waste_data = None  # Don't try to process invalid data

    # Check database health
    db_status = health_check()
    if not db_status['healthy']:
        logger.error(f"Database unhealthy: {db_status}")
        return {
            'success': False,
            'error': 'database_unhealthy',
            'db_status': db_status,
            'input_validation': results['input_validation']
        }

    logger.info("Database connection healthy, proceeding with storage")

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

    # Support environment variables for Kestra inline script execution
    cost_file = os.environ.get('COST_FILE', args.cost_file)
    waste_file = os.environ.get('WASTE_FILE', args.waste_file)
    output_path = os.environ.get('OUTPUT_PATH', args.output or '-')

    # Log startup information for debugging
    logger.info("=" * 60)
    logger.info("Store Metrics Script - Startup")
    logger.info("=" * 60)
    logger.info("Environment Variables:")
    logger.info(f"  COST_FILE: {os.environ.get('COST_FILE', 'not set')}")
    logger.info(f"  WASTE_FILE: {os.environ.get('WASTE_FILE', 'not set')}")
    logger.info(f"  OUTPUT_PATH: {os.environ.get('OUTPUT_PATH', 'not set')}")
    logger.info(f"  POSTGRES_HOST: {os.environ.get('POSTGRES_HOST', 'not set')}")
    logger.info(f"  POSTGRES_PORT: {os.environ.get('POSTGRES_PORT', 'not set')}")
    logger.info(f"  FINOPS_DB: {os.environ.get('FINOPS_DB', 'not set')}")
    logger.info("Resolved Parameters:")
    logger.info(f"  cost_file: {cost_file}")
    logger.info(f"  waste_file: {waste_file}")
    logger.info(f"  output_path: {output_path}")
    logger.info("=" * 60)

    if not cost_file and not waste_file:
        logger.error("At least one of COST_FILE or WASTE_FILE env var (or --cost-file/--waste-file arg) required")
        log_directory_contents('.')
        sys.exit(1)

    results = store_all_metrics(
        cost_file=cost_file,
        waste_file=waste_file
    )

    output = json.dumps(results, indent=2, default=str)

    if output_path == '-':
        print(output)
    else:
        # Ensure directory exists (if path has a directory component)
        parent_dir = os.path.dirname(output_path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        with open(output_path, 'w') as f:
            f.write(output)
        logger.info(f"Results written to {output_path}")

    # Exit with error code if storage failed
    if not results['success']:
        sys.exit(1)

    return results


if __name__ == '__main__':
    main()
