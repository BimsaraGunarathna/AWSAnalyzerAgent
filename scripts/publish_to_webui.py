#!/usr/bin/env python3
"""
CloudSentinel - Publish Report to Open WebUI

Uploads generated reports to Open WebUI for viewing.
Also persists report metadata to analysis_reports table.

T022 [US1] & T023 [US1] Implementation
"""

import json
import logging
import os
import sys
from datetime import datetime
from typing import Optional

import requests

# Import db_helper functions
# When running inline (Kestra concatenates scripts), functions are already defined
# When running as standalone module, import normally
try:
    # Check if functions are already defined (inline concatenation mode)
    save_analysis_report
except NameError:
    # Functions not defined, import from module
    from db_helper import save_analysis_report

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
        'openwebui_url': os.environ.get('OPENWEBUI_URL', 'http://open-webui:8080'),
        'openwebui_api_key': os.environ.get('OPENWEBUI_API_KEY', ''),
        'collection_name': os.environ.get('REPORT_COLLECTION', 'finops-reports'),
    }


# =============================================================================
# Open WebUI API Interaction
# =============================================================================

def upload_to_openwebui(
    markdown_content: str,
    title: str,
    collection: str = None,
    tags: list[str] = None
) -> dict:
    """
    Upload a markdown document to Open WebUI.

    Args:
        markdown_content: The markdown report content
        title: Document title
        collection: Collection/folder name
        tags: Optional tags for categorization

    Returns:
        Result dict with file_id and status
    """
    config = get_config()
    collection = collection or config['collection_name']

    result = {
        'success': False,
        'file_id': None,
        'url': None,
        'error': None
    }

    # Build request
    url = f"{config['openwebui_url']}/api/v1/files/"
    headers = {
        'Content-Type': 'application/json',
    }

    if config['openwebui_api_key']:
        headers['Authorization'] = f"Bearer {config['openwebui_api_key']}"

    # Create file upload payload
    # Open WebUI expects multipart/form-data for file uploads
    # Using the documents endpoint for knowledge base
    docs_url = f"{config['openwebui_url']}/api/v1/documents/create"

    payload = {
        'title': title,
        'content': markdown_content,
        'collection_name': collection,
        'filename': f"{title.replace(' ', '_')}.md",
    }

    if tags:
        payload['tags'] = tags

    try:
        logger.info(f"Uploading report to Open WebUI: {title}")

        response = requests.post(
            docs_url,
            json=payload,
            headers=headers,
            timeout=30
        )

        if response.status_code in [200, 201]:
            data = response.json()
            result['success'] = True
            result['file_id'] = data.get('id') or data.get('file_id')
            result['url'] = f"{config['openwebui_url']}/documents/{result['file_id']}"
            logger.info(f"Report uploaded successfully: {result['file_id']}")
        elif response.status_code == 401:
            logger.error("Open WebUI authentication failed")
            result['error'] = 'auth_failed'
        elif response.status_code == 404:
            # API endpoint might not exist, try alternative
            logger.warning("Documents API not found, trying alternative upload method")
            result = try_alternative_upload(markdown_content, title, config)
        else:
            logger.error(f"Open WebUI error: HTTP {response.status_code}")
            result['error'] = f'http_{response.status_code}'
            result['message'] = response.text

    except requests.exceptions.ConnectionError as e:
        logger.error(f"Could not connect to Open WebUI: {e}")
        result['error'] = 'connection_error'
        result['message'] = str(e)
    except requests.exceptions.Timeout:
        logger.error("Open WebUI request timed out")
        result['error'] = 'timeout'
    except Exception as e:
        logger.error(f"Unexpected error uploading to Open WebUI: {e}")
        result['error'] = 'unexpected'
        result['message'] = str(e)

    return result


def try_alternative_upload(
    markdown_content: str,
    title: str,
    config: dict
) -> dict:
    """
    Try alternative upload methods for Open WebUI.

    Args:
        markdown_content: The markdown content
        title: Document title
        config: Configuration dict

    Returns:
        Result dict
    """
    result = {
        'success': False,
        'file_id': None,
        'url': None,
        'error': None
    }

    # Try the chat/knowledge endpoint
    knowledge_url = f"{config['openwebui_url']}/api/v1/knowledge/create"

    headers = {'Content-Type': 'application/json'}
    if config['openwebui_api_key']:
        headers['Authorization'] = f"Bearer {config['openwebui_api_key']}"

    payload = {
        'name': title,
        'description': f"CloudSentinel FinOps Report - {title}",
        'data': {
            'content': markdown_content,
            'type': 'markdown'
        }
    }

    try:
        response = requests.post(
            knowledge_url,
            json=payload,
            headers=headers,
            timeout=30
        )

        if response.status_code in [200, 201]:
            data = response.json()
            result['success'] = True
            result['file_id'] = data.get('id')
            result['url'] = f"{config['openwebui_url']}/knowledge/{result['file_id']}"
            logger.info(f"Report uploaded via knowledge API: {result['file_id']}")
        else:
            result['error'] = f'alternative_failed_{response.status_code}'
            logger.warning(f"Alternative upload also failed: {response.status_code}")

    except Exception as e:
        result['error'] = f'alternative_error: {e}'

    return result


# =============================================================================
# Report Publishing Flow
# =============================================================================

def publish_report(
    markdown_content: str,
    report_date: str,
    period_start: str,
    period_end: str,
    model_used: str,
    prompt_hash: str = None,
    upload_to_webui: bool = True
) -> dict:
    """
    Publish a report: save to database and optionally upload to Open WebUI.

    Args:
        markdown_content: The markdown report
        report_date: Date of the report
        period_start: Analysis period start
        period_end: Analysis period end
        model_used: AI model that generated the report
        prompt_hash: Hash of the prompt for reproducibility
        upload_to_webui: Whether to upload to Open WebUI

    Returns:
        Publishing result dict
    """
    result = {
        'success': False,
        'report_id': None,
        'webui_file_id': None,
        'webui_url': None,
        'error': None
    }

    # Step 1: Save to database (T023 - always do this)
    logger.info("Saving report to analysis_reports table...")
    try:
        report_id = save_analysis_report(
            report_date=report_date,
            period_start=period_start,
            period_end=period_end,
            model_used=model_used,
            markdown=markdown_content,
            prompt_hash=prompt_hash
        )

        if report_id:
            result['report_id'] = report_id
            logger.info(f"Report saved to database: {report_id}")
        else:
            logger.error("Failed to save report to database")
            result['error'] = 'db_save_failed'
            return result

    except Exception as e:
        logger.error(f"Exception saving report to database: {e}")
        result['error'] = f'db_error: {e}'
        return result

    # Step 2: Upload to Open WebUI (optional)
    if upload_to_webui:
        logger.info("Uploading report to Open WebUI...")
        title = f"FinOps Report {report_date}"

        webui_result = upload_to_openwebui(
            markdown_content=markdown_content,
            title=title,
            tags=['finops', 'weekly-report', period_start]
        )

        if webui_result['success']:
            result['webui_file_id'] = webui_result['file_id']
            result['webui_url'] = webui_result['url']
        else:
            # WebUI upload failure is not fatal
            logger.warning(f"Open WebUI upload failed: {webui_result.get('error')}")
            result['webui_error'] = webui_result.get('error')

    result['success'] = True
    return result


# =============================================================================
# CLI Entry Point
# =============================================================================

def main():
    """Main entry point for Kestra task execution."""
    import argparse

    parser = argparse.ArgumentParser(description='Publish FinOps report')
    parser.add_argument('--report-file', required=True, help='Path to markdown report file')
    parser.add_argument('--metadata-file', help='Path to report metadata JSON file')
    parser.add_argument('--report-date', help='Report date (YYYY-MM-DD)')
    parser.add_argument('--period-start', help='Period start date')
    parser.add_argument('--period-end', help='Period end date')
    parser.add_argument('--model-used', default='unknown', help='Model used for generation')
    parser.add_argument('--prompt-hash', help='Prompt hash for reproducibility')
    parser.add_argument('--skip-webui', action='store_true', help='Skip Open WebUI upload')
    parser.add_argument('--output', default='-', help='Output file for results (- for stdout)')

    args = parser.parse_args()

    # Load report content
    try:
        with open(args.report_file, 'r') as f:
            markdown_content = f.read()
        logger.info(f"Loaded report from {args.report_file}")
    except Exception as e:
        logger.error(f"Failed to load report file: {e}")
        sys.exit(1)

    # Load metadata if provided
    metadata = {}
    if args.metadata_file:
        try:
            with open(args.metadata_file, 'r') as f:
                metadata = json.load(f)
            logger.info(f"Loaded metadata from {args.metadata_file}")
        except Exception as e:
            logger.warning(f"Failed to load metadata file: {e}")

    # Determine parameters
    report_date = args.report_date or metadata.get('report_date') or datetime.utcnow().strftime('%Y-%m-%d')
    period_end = args.period_end or report_date
    period_start = args.period_start or (datetime.strptime(period_end, '%Y-%m-%d') - __import__('datetime').timedelta(days=7)).strftime('%Y-%m-%d')
    model_used = args.model_used or metadata.get('model_used') or 'unknown'
    prompt_hash = args.prompt_hash or metadata.get('prompt_hash')

    # Publish report
    result = publish_report(
        markdown_content=markdown_content,
        report_date=report_date,
        period_start=period_start,
        period_end=period_end,
        model_used=model_used,
        prompt_hash=prompt_hash,
        upload_to_webui=not args.skip_webui
    )

    # Output results
    output = json.dumps(result, indent=2, default=str)

    if args.output == '-':
        print(output)
    else:
        with open(args.output, 'w') as f:
            f.write(output)
        logger.info(f"Results written to {args.output}")

    # Exit with error if publishing failed
    if not result['success']:
        sys.exit(1)

    return result


# Only auto-execute when running as standalone script (not when inlined by Kestra)
# Kestra inline scripts call main() explicitly after setting sys.argv
if __name__ == '__main__' and not os.environ.get('KESTRA_INLINE_EXECUTION'):
    main()
