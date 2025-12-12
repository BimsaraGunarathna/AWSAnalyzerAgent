#!/usr/bin/env python3
"""
CloudSentinel - Fetch AWS Costs

Fetches cost data from AWS Cost Explorer API using cross-account STS AssumeRole.
Constitution Principle I: Security First (Read-Only Zero Trust)
Constitution Principle VI: Model Agnosticism & Data Sovereignty

T016 [US1] Implementation
"""

import json
import logging
import os
import sys
from datetime import datetime, timedelta
from typing import Optional

import boto3
from botocore.exceptions import ClientError, BotoCoreError

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(name)s - %(message)s'
)
logger = logging.getLogger(__name__)


# =============================================================================
# Configuration
# =============================================================================

def get_config() -> dict:
    """Load configuration from environment variables."""
    return {
        'external_id': os.environ.get('AWS_EXTERNAL_ID', ''),
        'auditor_role_name': os.environ.get('AWS_ASSUME_ROLE_NAME', 'KestraAuditorRole'),
        'member_account_ids': os.environ.get('AWS_MEMBER_ACCOUNT_IDS', '').split(','),
        'granularity': os.environ.get('COST_GRANULARITY', 'DAILY'),
        'metrics': os.environ.get('COST_METRICS', 'UnblendedCost,UsageQuantity').split(','),
    }


# =============================================================================
# STS AssumeRole for Cross-Account Access
# =============================================================================

def assume_role(account_id: str, role_name: str, external_id: str) -> Optional[boto3.Session]:
    """
    Assume the auditor role in a member account.

    Constitution Principle I: Uses STS AssumeRole with external ID.
    No long-lived admin credentials - only sts:AssumeRole permission.

    Args:
        account_id: AWS account ID to assume role in
        role_name: Name of the role to assume (e.g., KestraAuditorRole)
        external_id: External ID for additional security

    Returns:
        boto3.Session configured with assumed role credentials, or None on failure
    """
    role_arn = f"arn:aws:iam::{account_id}:role/{role_name}"
    logger.info(f"Assuming role {role_arn}")

    try:
        sts_client = boto3.client('sts')

        assume_kwargs = {
            'RoleArn': role_arn,
            'RoleSessionName': f'CloudSentinel-{datetime.utcnow().strftime("%Y%m%d%H%M%S")}',
            'DurationSeconds': 3600,  # 1 hour
        }

        if external_id:
            assume_kwargs['ExternalId'] = external_id

        response = sts_client.assume_role(**assume_kwargs)
        credentials = response['Credentials']

        session = boto3.Session(
            aws_access_key_id=credentials['AccessKeyId'],
            aws_secret_access_key=credentials['SecretAccessKey'],
            aws_session_token=credentials['SessionToken'],
        )

        logger.info(f"Successfully assumed role in account {account_id}")
        return session

    except ClientError as e:
        logger.error(f"Failed to assume role in account {account_id}: {e}")
        return None
    except BotoCoreError as e:
        logger.error(f"AWS error assuming role in account {account_id}: {e}")
        return None


# =============================================================================
# Cost Explorer API
# =============================================================================

def get_cost_and_usage(
    session: boto3.Session,
    start_date: str,
    end_date: str,
    granularity: str = 'DAILY',
    metrics: list[str] = None
) -> dict:
    """
    Fetch cost and usage data from AWS Cost Explorer.

    Args:
        session: boto3 Session with Cost Explorer permissions
        start_date: Start date in YYYY-MM-DD format
        end_date: End date in YYYY-MM-DD format
        granularity: DAILY, MONTHLY, or HOURLY
        metrics: List of metrics (default: UnblendedCost, UsageQuantity)

    Returns:
        Raw Cost Explorer response as dict
    """
    if metrics is None:
        metrics = ['UnblendedCost', 'UsageQuantity']

    ce_client = session.client('ce', region_name='us-east-1')  # Cost Explorer is us-east-1 only

    try:
        response = ce_client.get_cost_and_usage(
            TimePeriod={
                'Start': start_date,
                'End': end_date
            },
            Granularity=granularity,
            Metrics=metrics,
            GroupBy=[
                {'Type': 'DIMENSION', 'Key': 'SERVICE'},
                {'Type': 'DIMENSION', 'Key': 'REGION'}
            ]
        )

        logger.info(f"Retrieved cost data from {start_date} to {end_date}")
        return response

    except ClientError as e:
        error_code = e.response.get('Error', {}).get('Code', '')
        if error_code == 'DataUnavailableException':
            logger.warning(f"Cost data not yet available for period {start_date} to {end_date}")
            return {'ResultsByTime': [], 'error': 'data_unavailable'}
        elif error_code == 'LimitExceededException':
            logger.error(f"Rate limit exceeded for Cost Explorer API")
            return {'ResultsByTime': [], 'error': 'rate_limit'}
        else:
            logger.error(f"Cost Explorer API error: {e}")
            return {'ResultsByTime': [], 'error': str(e)}


def calculate_total_spend(cost_response: dict) -> float:
    """
    Calculate total spend from Cost Explorer response.

    Args:
        cost_response: Raw response from get_cost_and_usage

    Returns:
        Total spend as float
    """
    total = 0.0

    for time_period in cost_response.get('ResultsByTime', []):
        for group in time_period.get('Groups', []):
            metrics = group.get('Metrics', {})
            unblended = metrics.get('UnblendedCost', {})
            amount = float(unblended.get('Amount', 0))
            total += amount

    return round(total, 2)


# =============================================================================
# Main Fetch Function
# =============================================================================

def fetch_costs_for_account(
    account_id: str,
    role_name: str,
    external_id: str,
    start_date: str,
    end_date: str,
    granularity: str = 'DAILY',
    metrics: list[str] = None
) -> dict:
    """
    Fetch cost data for a single AWS account.

    Args:
        account_id: AWS account ID
        role_name: IAM role to assume
        external_id: External ID for STS
        start_date: Start date (YYYY-MM-DD)
        end_date: End date (YYYY-MM-DD)
        granularity: DAILY, MONTHLY, HOURLY
        metrics: Cost metrics to fetch

    Returns:
        Dict with account_id, scan_date, total_spend, and raw_response
    """
    result = {
        'account_id': account_id,
        'scan_date': datetime.utcnow().strftime('%Y-%m-%d'),
        'total_spend': 0.0,
        'raw_response': None,
        'success': False,
        'error': None
    }

    # Assume role in member account
    session = assume_role(account_id, role_name, external_id)
    if not session:
        result['error'] = 'failed_to_assume_role'
        return result

    # Fetch cost data
    cost_response = get_cost_and_usage(
        session=session,
        start_date=start_date,
        end_date=end_date,
        granularity=granularity,
        metrics=metrics
    )

    if 'error' in cost_response and cost_response['error']:
        result['error'] = cost_response['error']
        result['raw_response'] = cost_response
        return result

    # Calculate total and store raw response
    result['total_spend'] = calculate_total_spend(cost_response)
    result['raw_response'] = cost_response
    result['success'] = True

    logger.info(f"Account {account_id}: Total spend = ${result['total_spend']}")
    return result


def fetch_all_accounts(
    start_date: str = None,
    end_date: str = None,
    days_back: int = 7
) -> list[dict]:
    """
    Fetch cost data for all configured member accounts.

    Args:
        start_date: Optional start date (default: days_back days ago)
        end_date: Optional end date (default: today)
        days_back: Number of days to look back if dates not specified

    Returns:
        List of cost results per account
    """
    config = get_config()

    # Calculate date range
    if not end_date:
        end_date = datetime.utcnow().strftime('%Y-%m-%d')
    if not start_date:
        start = datetime.utcnow() - timedelta(days=days_back)
        start_date = start.strftime('%Y-%m-%d')

    logger.info(f"Fetching costs for period {start_date} to {end_date}")
    logger.info(f"Processing {len(config['member_account_ids'])} accounts")

    results = []

    for account_id in config['member_account_ids']:
        account_id = account_id.strip()
        if not account_id:
            continue

        logger.info(f"Processing account: {account_id}")

        result = fetch_costs_for_account(
            account_id=account_id,
            role_name=config['auditor_role_name'],
            external_id=config['external_id'],
            start_date=start_date,
            end_date=end_date,
            granularity=config['granularity'],
            metrics=config['metrics']
        )

        results.append(result)

    # Summary
    successful = sum(1 for r in results if r['success'])
    failed = len(results) - successful
    logger.info(f"Completed: {successful} successful, {failed} failed")

    return results


# =============================================================================
# CLI Entry Point
# =============================================================================

def main():
    """Main entry point for Kestra task execution."""
    import argparse

    parser = argparse.ArgumentParser(description='Fetch AWS cost data')
    parser.add_argument('--start-date', help='Start date (YYYY-MM-DD)')
    parser.add_argument('--end-date', help='End date (YYYY-MM-DD)')
    parser.add_argument('--days-back', type=int, default=7, help='Days to look back')
    parser.add_argument('--output', default='-', help='Output file (- for stdout)')

    args = parser.parse_args()

    # Support environment variables for Kestra inline script execution
    days_back = int(os.environ.get('DAYS_BACK', args.days_back or 7))
    output_path = os.environ.get('OUTPUT_PATH', args.output or '-')
    start_date = os.environ.get('START_DATE', args.start_date)
    end_date = os.environ.get('END_DATE', args.end_date)

    results = fetch_all_accounts(
        start_date=start_date if start_date else None,
        end_date=end_date if end_date else None,
        days_back=days_back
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

    # Exit with error if any account failed
    if any(not r['success'] for r in results):
        sys.exit(1)

    return results


if __name__ == '__main__':
    main()
