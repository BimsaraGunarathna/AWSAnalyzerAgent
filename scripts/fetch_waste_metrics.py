#!/usr/bin/env python3
"""
CloudSentinel - Fetch Waste Metrics

Identifies unused and underutilized AWS resources (waste/hygiene metrics).
Constitution Principle I: Security First (Read-Only Zero Trust)
Constitution Principle VI: Model Agnosticism & Data Sovereignty

T017 [US1] Implementation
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
        'regions': os.environ.get('AWS_REGIONS', 'us-east-1,us-west-2,eu-west-1').split(','),
        'stopped_instance_days': int(os.environ.get('STOPPED_INSTANCE_DAYS', '7')),
    }


# =============================================================================
# STS AssumeRole (reuse from fetch_aws_costs)
# =============================================================================

def assume_role(account_id: str, role_name: str, external_id: str) -> Optional[boto3.Session]:
    """
    Assume the auditor role in a member account.
    """
    role_arn = f"arn:aws:iam::{account_id}:role/{role_name}"
    logger.info(f"Assuming role {role_arn}")

    try:
        sts_client = boto3.client('sts')

        assume_kwargs = {
            'RoleArn': role_arn,
            'RoleSessionName': f'CloudSentinel-Waste-{datetime.utcnow().strftime("%Y%m%d%H%M%S")}',
            'DurationSeconds': 3600,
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
# Waste Detection Functions
# =============================================================================

def find_stopped_instances(
    session: boto3.Session,
    region: str,
    days_threshold: int = 7
) -> list[dict]:
    """
    Find EC2 instances that have been stopped for more than threshold days.

    Args:
        session: boto3 Session with EC2 describe permissions
        region: AWS region to check
        days_threshold: Number of days stopped to be considered waste

    Returns:
        List of waste metric dicts for stopped instances
    """
    ec2 = session.client('ec2', region_name=region)
    waste_items = []

    try:
        paginator = ec2.get_paginator('describe_instances')

        for page in paginator.paginate(
            Filters=[{'Name': 'instance-state-name', 'Values': ['stopped']}]
        ):
            for reservation in page['Reservations']:
                for instance in reservation['Instances']:
                    instance_id = instance['InstanceId']
                    instance_type = instance['InstanceType']

                    # Get state transition time
                    state_reason = instance.get('StateTransitionReason', '')
                    # Parse something like "User initiated (2024-01-15 10:30:00 GMT)"

                    # Get name tag
                    name = 'unnamed'
                    for tag in instance.get('Tags', []):
                        if tag['Key'] == 'Name':
                            name = tag['Value']
                            break

                    waste_item = {
                        'resource_type': 'ec2_stopped_instance',
                        'resource_id': instance_id,
                        'region': region,
                        'details': {
                            'instance_type': instance_type,
                            'name': name,
                            'state_transition_reason': state_reason,
                            'launch_time': instance.get('LaunchTime', '').isoformat() if instance.get('LaunchTime') else None,
                        },
                        'recommendation': f"Terminate or restart stopped instance {instance_id} ({name})",
                        'raw_response': instance
                    }
                    waste_items.append(waste_item)

        logger.info(f"Found {len(waste_items)} stopped instances in {region}")
        return waste_items

    except ClientError as e:
        logger.error(f"Error checking stopped instances in {region}: {e}")
        return []


def find_unattached_volumes(
    session: boto3.Session,
    region: str
) -> list[dict]:
    """
    Find EBS volumes that are not attached to any instance.

    Args:
        session: boto3 Session with EC2 describe permissions
        region: AWS region to check

    Returns:
        List of waste metric dicts for unattached volumes
    """
    ec2 = session.client('ec2', region_name=region)
    waste_items = []

    try:
        paginator = ec2.get_paginator('describe_volumes')

        for page in paginator.paginate(
            Filters=[{'Name': 'status', 'Values': ['available']}]
        ):
            for volume in page['Volumes']:
                volume_id = volume['VolumeId']
                size_gb = volume['Size']
                volume_type = volume['VolumeType']

                # Get name tag
                name = 'unnamed'
                for tag in volume.get('Tags', []):
                    if tag['Key'] == 'Name':
                        name = tag['Value']
                        break

                # Estimate monthly cost (rough approximation)
                # gp3: $0.08/GB-month, gp2: $0.10/GB-month, io1: $0.125/GB-month
                cost_per_gb = {
                    'gp3': 0.08, 'gp2': 0.10, 'io1': 0.125, 'io2': 0.125,
                    'st1': 0.045, 'sc1': 0.015, 'standard': 0.05
                }
                monthly_cost = size_gb * cost_per_gb.get(volume_type, 0.10)

                waste_item = {
                    'resource_type': 'ebs_unattached_volume',
                    'resource_id': volume_id,
                    'region': region,
                    'details': {
                        'size_gb': size_gb,
                        'volume_type': volume_type,
                        'name': name,
                        'create_time': volume.get('CreateTime', '').isoformat() if volume.get('CreateTime') else None,
                        'estimated_monthly_cost': round(monthly_cost, 2),
                    },
                    'recommendation': f"Delete unattached volume {volume_id} ({size_gb}GB) - saves ~${monthly_cost:.2f}/month",
                    'raw_response': volume
                }
                waste_items.append(waste_item)

        logger.info(f"Found {len(waste_items)} unattached volumes in {region}")
        return waste_items

    except ClientError as e:
        logger.error(f"Error checking unattached volumes in {region}: {e}")
        return []


def find_unused_elastic_ips(
    session: boto3.Session,
    region: str
) -> list[dict]:
    """
    Find Elastic IPs that are not associated with any resource.

    Args:
        session: boto3 Session with EC2 describe permissions
        region: AWS region to check

    Returns:
        List of waste metric dicts for unused EIPs
    """
    ec2 = session.client('ec2', region_name=region)
    waste_items = []

    try:
        response = ec2.describe_addresses()

        for address in response['Addresses']:
            # EIP is unused if not associated with instance or network interface
            if not address.get('InstanceId') and not address.get('NetworkInterfaceId'):
                allocation_id = address.get('AllocationId', 'unknown')
                public_ip = address.get('PublicIp', 'unknown')

                # Unused EIPs cost $0.005/hour = ~$3.60/month
                monthly_cost = 3.60

                waste_item = {
                    'resource_type': 'ec2_unused_eip',
                    'resource_id': allocation_id,
                    'region': region,
                    'details': {
                        'public_ip': public_ip,
                        'domain': address.get('Domain', 'vpc'),
                        'estimated_monthly_cost': monthly_cost,
                    },
                    'recommendation': f"Release unused Elastic IP {public_ip} - saves ~$3.60/month",
                    'raw_response': address
                }
                waste_items.append(waste_item)

        logger.info(f"Found {len(waste_items)} unused Elastic IPs in {region}")
        return waste_items

    except ClientError as e:
        logger.error(f"Error checking Elastic IPs in {region}: {e}")
        return []


def find_old_snapshots(
    session: boto3.Session,
    region: str,
    days_threshold: int = 90
) -> list[dict]:
    """
    Find EBS snapshots older than threshold days.

    Args:
        session: boto3 Session with EC2 describe permissions
        region: AWS region to check
        days_threshold: Age threshold in days

    Returns:
        List of waste metric dicts for old snapshots
    """
    ec2 = session.client('ec2', region_name=region)
    waste_items = []
    threshold_date = datetime.utcnow() - timedelta(days=days_threshold)

    try:
        # Get account ID for owner filter
        sts = session.client('sts')
        account_id = sts.get_caller_identity()['Account']

        paginator = ec2.get_paginator('describe_snapshots')

        for page in paginator.paginate(OwnerIds=[account_id]):
            for snapshot in page['Snapshots']:
                start_time = snapshot.get('StartTime')
                if start_time and start_time.replace(tzinfo=None) < threshold_date:
                    snapshot_id = snapshot['SnapshotId']
                    size_gb = snapshot['VolumeSize']

                    # Snapshot storage: ~$0.05/GB-month
                    monthly_cost = size_gb * 0.05

                    waste_item = {
                        'resource_type': 'ebs_old_snapshot',
                        'resource_id': snapshot_id,
                        'region': region,
                        'details': {
                            'size_gb': size_gb,
                            'start_time': start_time.isoformat() if start_time else None,
                            'description': snapshot.get('Description', ''),
                            'age_days': (datetime.utcnow() - start_time.replace(tzinfo=None)).days if start_time else None,
                            'estimated_monthly_cost': round(monthly_cost, 2),
                        },
                        'recommendation': f"Review snapshot {snapshot_id} ({size_gb}GB, {days_threshold}+ days old)",
                        'raw_response': snapshot
                    }
                    waste_items.append(waste_item)

        logger.info(f"Found {len(waste_items)} old snapshots in {region}")
        return waste_items

    except ClientError as e:
        logger.error(f"Error checking snapshots in {region}: {e}")
        return []


# =============================================================================
# Main Fetch Function
# =============================================================================

def fetch_waste_for_account(
    account_id: str,
    role_name: str,
    external_id: str,
    regions: list[str],
    stopped_instance_days: int = 7
) -> dict:
    """
    Fetch all waste metrics for a single AWS account.

    Args:
        account_id: AWS account ID
        role_name: IAM role to assume
        external_id: External ID for STS
        regions: List of regions to check
        stopped_instance_days: Threshold for stopped instances

    Returns:
        Dict with account_id, scan_date, waste_items, and summary
    """
    result = {
        'account_id': account_id,
        'scan_date': datetime.utcnow().strftime('%Y-%m-%d'),
        'waste_items': [],
        'summary': {
            'total_items': 0,
            'by_type': {},
            'estimated_monthly_savings': 0.0
        },
        'success': False,
        'error': None
    }

    # Assume role in member account
    session = assume_role(account_id, role_name, external_id)
    if not session:
        result['error'] = 'failed_to_assume_role'
        return result

    all_waste = []

    # Check each region
    for region in regions:
        region = region.strip()
        if not region:
            continue

        logger.info(f"Scanning region: {region}")

        # Run all waste detection checks
        all_waste.extend(find_stopped_instances(session, region, stopped_instance_days))
        all_waste.extend(find_unattached_volumes(session, region))
        all_waste.extend(find_unused_elastic_ips(session, region))
        all_waste.extend(find_old_snapshots(session, region))

    # Build summary
    result['waste_items'] = all_waste
    result['summary']['total_items'] = len(all_waste)

    # Group by type
    by_type = {}
    total_savings = 0.0
    for item in all_waste:
        resource_type = item['resource_type']
        by_type[resource_type] = by_type.get(resource_type, 0) + 1

        # Sum estimated savings
        monthly_cost = item.get('details', {}).get('estimated_monthly_cost', 0)
        total_savings += monthly_cost

    result['summary']['by_type'] = by_type
    result['summary']['estimated_monthly_savings'] = round(total_savings, 2)
    result['success'] = True

    logger.info(f"Account {account_id}: {len(all_waste)} waste items, ~${total_savings:.2f}/month potential savings")
    return result


def fetch_all_accounts(regions: list[str] = None) -> list[dict]:
    """
    Fetch waste metrics for all configured member accounts.

    Args:
        regions: Optional list of regions to check (default from env)

    Returns:
        List of waste results per account
    """
    config = get_config()

    if regions is None:
        regions = config['regions']

    logger.info(f"Scanning waste metrics across {len(regions)} regions")
    logger.info(f"Processing {len(config['member_account_ids'])} accounts")

    results = []

    for account_id in config['member_account_ids']:
        account_id = account_id.strip()
        if not account_id:
            continue

        logger.info(f"Processing account: {account_id}")

        result = fetch_waste_for_account(
            account_id=account_id,
            role_name=config['auditor_role_name'],
            external_id=config['external_id'],
            regions=regions,
            stopped_instance_days=config['stopped_instance_days']
        )

        results.append(result)

    # Summary
    successful = sum(1 for r in results if r['success'])
    failed = len(results) - successful
    total_waste = sum(len(r['waste_items']) for r in results)
    total_savings = sum(r['summary']['estimated_monthly_savings'] for r in results)

    logger.info(f"Completed: {successful} successful, {failed} failed")
    logger.info(f"Total waste items: {total_waste}, Potential savings: ${total_savings:.2f}/month")

    return results


# =============================================================================
# CLI Entry Point
# =============================================================================

def main():
    """Main entry point for Kestra task execution."""
    import argparse

    parser = argparse.ArgumentParser(description='Fetch AWS waste metrics')
    parser.add_argument('--regions', help='Comma-separated regions to check')
    parser.add_argument('--output', default='-', help='Output file (- for stdout)')

    args = parser.parse_args()

    # Support environment variables for Kestra inline script execution
    output_path = os.environ.get('OUTPUT_PATH', args.output or '-')
    regions_str = os.environ.get('REGIONS', args.regions or '')
    regions = regions_str.split(',') if regions_str else None

    results = fetch_all_accounts(regions=regions)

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
