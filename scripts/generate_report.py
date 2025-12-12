#!/usr/bin/env python3
"""
CloudSentinel - Generate AI Report

Generates weekly FinOps report using LiteLLM proxy.
Constitution Principle III: Cost Guardrails ($50/month budget)
Constitution Principle VI: Model Agnosticism

T020 [US1] Implementation
"""

import hashlib
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

import requests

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
        'litellm_url': os.environ.get('LITELLM_URL', 'http://litellm:4000'),
        'litellm_api_key': os.environ.get('LITELLM_API_KEY', ''),
        'model': os.environ.get('COST_ANALYZER_MODEL', 'cost-analyzer'),
        'max_tokens': int(os.environ.get('MAX_TOKENS', '4096')),
        'temperature': float(os.environ.get('TEMPERATURE', '0.3')),
        'prompts_dir': os.environ.get('PROMPTS_DIR', '/app/config/prompts'),
    }


# =============================================================================
# Prompt Management
# =============================================================================

def load_system_prompt() -> str:
    """
    Load the system prompt from file.

    Returns:
        System prompt text
    """
    config = get_config()
    prompt_file = Path(config['prompts_dir']) / 'weekly-report.md'

    # Try local path first (for development)
    if not prompt_file.exists():
        local_path = Path(__file__).parent.parent / 'config' / 'prompts' / 'weekly-report.md'
        if local_path.exists():
            prompt_file = local_path

    if prompt_file.exists():
        logger.info(f"Loading system prompt from {prompt_file}")
        return prompt_file.read_text()

    # Fallback inline prompt
    logger.warning("System prompt file not found, using inline fallback")
    return """You are a FinOps analyst. Generate a weekly cost and hygiene report in Markdown format.
Include: Executive Summary, Cost Analysis (week-over-week), Waste Findings, and Recommendations.
Be concise and actionable."""


def compute_prompt_hash(system_prompt: str, user_content: str) -> str:
    """
    Compute a hash of the prompt for reproducibility tracking.

    Args:
        system_prompt: The system prompt
        user_content: The user message content

    Returns:
        SHA-256 hash of combined prompts
    """
    combined = f"{system_prompt}\n---\n{user_content}"
    return hashlib.sha256(combined.encode()).hexdigest()[:16]


# =============================================================================
# LiteLLM API Interaction
# =============================================================================

def call_litellm(
    messages: list[dict],
    model: str = None,
    max_tokens: int = None,
    temperature: float = None
) -> dict:
    """
    Call the LiteLLM API for chat completion.

    Args:
        messages: List of message dicts with role and content
        model: Model alias to use (default from config)
        max_tokens: Maximum tokens in response
        temperature: Sampling temperature

    Returns:
        API response dict with content and metadata
    """
    config = get_config()
    model = model or config['model']
    max_tokens = max_tokens or config['max_tokens']
    temperature = temperature if temperature is not None else config['temperature']

    url = f"{config['litellm_url']}/chat/completions"

    payload = {
        'model': model,
        'messages': messages,
        'max_tokens': max_tokens,
        'temperature': temperature,
    }

    logger.info(f"Calling LiteLLM: model={model}, url={url}")

    # Build headers with optional API key authentication
    headers = {'Content-Type': 'application/json'}
    api_key = config.get('litellm_api_key', '')
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'

    try:
        response = requests.post(
            url,
            json=payload,
            headers=headers,
            timeout=120  # 2 minute timeout
        )

        if response.status_code == 429:
            # Budget exceeded
            logger.error("LiteLLM budget exceeded (HTTP 429)")
            return {
                'success': False,
                'error': 'budget_exceeded',
                'message': 'Monthly AI budget cap reached. Report generation skipped.',
                'raw_response': response.text
            }

        if response.status_code != 200:
            logger.error(f"LiteLLM error: HTTP {response.status_code}")
            return {
                'success': False,
                'error': f'http_{response.status_code}',
                'message': response.text,
                'raw_response': response.text
            }

        data = response.json()

        # Extract content from response
        content = data.get('choices', [{}])[0].get('message', {}).get('content', '')
        usage = data.get('usage', {})

        return {
            'success': True,
            'content': content,
            'model': data.get('model', model),
            'usage': {
                'prompt_tokens': usage.get('prompt_tokens', 0),
                'completion_tokens': usage.get('completion_tokens', 0),
                'total_tokens': usage.get('total_tokens', 0),
            },
            'raw_response': data
        }

    except requests.exceptions.Timeout:
        logger.error("LiteLLM request timed out")
        return {
            'success': False,
            'error': 'timeout',
            'message': 'Request timed out after 120 seconds'
        }
    except requests.exceptions.ConnectionError as e:
        logger.error(f"LiteLLM connection error: {e}")
        return {
            'success': False,
            'error': 'connection_error',
            'message': str(e)
        }
    except Exception as e:
        logger.error(f"LiteLLM unexpected error: {e}")
        return {
            'success': False,
            'error': 'unexpected',
            'message': str(e)
        }


# =============================================================================
# Report Generation
# =============================================================================

def generate_weekly_report(
    context: dict,
    model_override: str = None
) -> dict:
    """
    Generate the weekly FinOps report using AI.

    Args:
        context: Historical context from query_history.py
        model_override: Optional model to use instead of default (for US2)

    Returns:
        Report result with markdown content and metadata
    """
    result = {
        'success': False,
        'report_date': datetime.utcnow().strftime('%Y-%m-%d'),
        'markdown': None,
        'model_used': None,
        'prompt_hash': None,
        'error': None,
        'usage': None
    }

    # Load system prompt
    system_prompt = load_system_prompt()

    # Build user message with context
    user_content = f"""Please generate the weekly FinOps report based on the following data:

```json
{json.dumps(context, indent=2, default=str)}
```

Generate a comprehensive Markdown report following the structure in your system prompt."""

    # Compute prompt hash for reproducibility
    result['prompt_hash'] = compute_prompt_hash(system_prompt, user_content)
    logger.info(f"Prompt hash: {result['prompt_hash']}")

    # Build messages
    messages = [
        {'role': 'system', 'content': system_prompt},
        {'role': 'user', 'content': user_content}
    ]

    # Call LiteLLM
    model = model_override if model_override else None
    api_result = call_litellm(messages, model=model)

    if not api_result['success']:
        result['error'] = api_result.get('error')
        result['error_message'] = api_result.get('message')

        # Handle budget exceeded gracefully
        if api_result.get('error') == 'budget_exceeded':
            logger.warning("Budget exceeded - generating fallback report")
            result['markdown'] = generate_fallback_report(context)
            result['model_used'] = 'fallback_template'
            result['success'] = True  # Partial success
            result['warning'] = 'AI budget exceeded, used template fallback'
        return result

    # Success
    result['success'] = True
    result['markdown'] = api_result['content']
    result['model_used'] = api_result.get('model', model_override or 'cost-analyzer')
    result['usage'] = api_result.get('usage')

    logger.info(f"Report generated successfully using {result['model_used']}")
    logger.info(f"Tokens used: {result['usage']}")

    return result


def generate_fallback_report(context: dict) -> str:
    """
    Generate a basic template-based report when AI is unavailable.

    Args:
        context: Historical context data

    Returns:
        Markdown report string
    """
    current = context.get('current_week', {})
    previous = context.get('previous_week', {})
    delta = context.get('delta', {})
    waste = context.get('waste_metrics', {})

    current_total = current.get('total', 0)
    previous_total = previous.get('total', 0)
    delta_pct = delta.get('percentage', 0)

    return f"""# CloudSentinel Weekly FinOps Report

**Report Date**: {datetime.utcnow().strftime('%Y-%m-%d')}
**Period**: {context.get('period', {}).get('current_week', {}).get('start', 'N/A')} to {context.get('period', {}).get('current_week', {}).get('end', 'N/A')}

> **Note**: This report was generated using a template due to AI service unavailability.

## Executive Summary

- **Current Week Spend**: ${current_total:,.2f}
- **Previous Week Spend**: ${previous_total:,.2f}
- **Week-over-Week Change**: {delta_pct:+.1f}%

## Waste & Hygiene Summary

| Metric | Count | Est. Monthly Savings |
|--------|-------|---------------------|
| Total Waste Items | {waste.get('total_items', 0)} | ${waste.get('estimated_monthly_savings', 0):,.2f} |

### By Resource Type

| Type | Count |
|------|-------|
{chr(10).join(f"| {k} | {v.get('count', 0)} |" for k, v in waste.get('by_type', {}).items())}

## Recommendations

1. Review and address identified waste items
2. Investigate any significant cost increases
3. Consider scheduling regular cleanup of unused resources

---

*Generated by CloudSentinel FinOps Pipeline (Fallback Mode)*
"""


# =============================================================================
# CLI Entry Point
# =============================================================================

def main():
    """Main entry point for Kestra task execution."""
    import argparse

    parser = argparse.ArgumentParser(description='Generate AI FinOps report')
    parser.add_argument('--context-file', help='Path to context JSON file')
    parser.add_argument('--model-override', help='Override model alias (for US2)')
    parser.add_argument('--output', default='-', help='Output file for report (- for stdout)')
    parser.add_argument('--output-metadata', help='Output file for metadata JSON')

    args = parser.parse_args()

    # Support environment variables as fallback (for Kestra inline scripts)
    context_file = args.context_file or os.environ.get('CONTEXT_FILE', 'context.json')
    model_override = args.model_override or os.environ.get('MODEL_OVERRIDE', '') or None
    output_file = args.output if args.output != '-' else os.environ.get('OUTPUT_FILE', '-')
    output_metadata = args.output_metadata or os.environ.get('OUTPUT_METADATA', '')

    # Load context
    if context_file:
        try:
            with open(context_file, 'r') as f:
                context = json.load(f)
            logger.info(f"Loaded context from {context_file}")
        except Exception as e:
            logger.error(f"Failed to load context file '{context_file}': {e}")
            sys.exit(1)
    else:
        logger.error("--context-file or CONTEXT_FILE is required")
        sys.exit(1)

    # Generate report
    result = generate_weekly_report(
        context=context,
        model_override=model_override
    )

    # Output markdown
    if result['markdown']:
        if output_file == '-':
            print(result['markdown'])
        else:
            with open(output_file, 'w') as f:
                f.write(result['markdown'])
            logger.info(f"Report written to {output_file}")

    # Output metadata
    if output_metadata:
        metadata = {
            'success': result['success'],
            'report_date': result['report_date'],
            'model_used': result['model_used'],
            'prompt_hash': result['prompt_hash'],
            'usage': result['usage'],
            'error': result.get('error'),
            'warning': result.get('warning')
        }
        with open(output_metadata, 'w') as f:
            json.dump(metadata, f, indent=2)
        logger.info(f"Metadata written to {output_metadata}")

    # Exit with error if report generation failed completely
    if not result['success'] and not result['markdown']:
        sys.exit(1)

    return result


if __name__ == '__main__':
    main()
