# Python Script Interfaces

**Date**: 2025-12-09
**Branch**: `001-aws-finops-pipeline`

This document defines the function signatures and data contracts for Python scripts called by Kestra flows.

---

## 1. fetch_aws_costs.py

### Purpose
Fetches cost data from AWS Cost Explorer API for all configured accounts.

### Entry Point
```python
def fetch_costs(
    accounts: list[dict],
    start_date: date,
    end_date: date
) -> CostFetchResult:
    """
    Fetch cost data from AWS Cost Explorer for specified accounts.

    Args:
        accounts: List of account configs with 'account_id' and 'role_arn'
        start_date: Start of date range (inclusive)
        end_date: End of date range (inclusive)

    Returns:
        CostFetchResult with cost data and any errors

    Raises:
        ConfigurationError: If AWS credentials not configured
    """
```

### Data Types
```python
from dataclasses import dataclass
from datetime import date
from typing import Any

@dataclass
class AccountConfig:
    account_id: str           # 12-digit AWS account ID
    account_name: str         # Human-readable name
    role_arn: str            # arn:aws:iam::ACCOUNT:role/KestraAuditorRole

@dataclass
class AccountCostData:
    account_id: str
    account_name: str
    total_spend: float
    currency: str
    services: dict[str, float]  # Service name -> spend
    raw_response: dict[str, Any]  # Full API response

@dataclass
class FetchError:
    account_id: str
    error_type: str  # 'auth_error', 'rate_limit', 'api_error'
    message: str

@dataclass
class CostFetchResult:
    scan_date: date
    accounts: list[AccountCostData]
    errors: list[FetchError]
```

### Environment Variables
| Variable | Required | Description |
|----------|----------|-------------|
| `AWS_ACCESS_KEY_ID` | Yes | IAM user access key |
| `AWS_SECRET_ACCESS_KEY` | Yes | IAM user secret key |
| `AWS_REGION` | No | Default: us-east-1 |

---

## 2. fetch_waste_metrics.py

### Purpose
Identifies waste/hygiene issues across AWS accounts (unused resources, idle instances).

### Entry Point
```python
def fetch_waste(
    accounts: list[AccountConfig],
    scan_date: date
) -> WasteFetchResult:
    """
    Scan AWS accounts for waste and hygiene issues.

    Args:
        accounts: List of account configs
        scan_date: Date to record for the scan

    Returns:
        WasteFetchResult with identified waste metrics
    """
```

### Data Types
```python
from enum import Enum

class ResourceType(Enum):
    UNUSED_EC2 = "unused_ec2"
    UNATTACHED_EBS = "unattached_ebs"
    IDLE_RDS = "idle_rds"
    STALE_SNAPSHOT = "stale_snapshot"
    UNUSED_EIP = "unused_eip"
    IDLE_NAT_GATEWAY = "idle_nat_gateway"

@dataclass
class WasteMetric:
    account_id: str
    resource_type: ResourceType
    resource_id: str
    resource_name: str | None
    estimated_waste: float | None  # Monthly cost estimate
    raw_response: dict[str, Any]

@dataclass
class WasteFetchResult:
    scan_date: date
    metrics: list[WasteMetric]
    errors: list[FetchError]
```

---

## 3. store_metrics.py

### Purpose
Persists cost and waste data to PostgreSQL with upsert logic.

### Entry Point
```python
def store_metrics(
    cost_data: CostFetchResult,
    waste_data: WasteFetchResult
) -> StoreResult:
    """
    Store cost and waste metrics to finops_data database.

    Uses upsert (INSERT ... ON CONFLICT UPDATE) to handle re-runs.

    Args:
        cost_data: Result from fetch_aws_costs
        waste_data: Result from fetch_waste_metrics

    Returns:
        StoreResult with counts of inserted/updated records

    Raises:
        DatabaseConnectionError: If PostgreSQL unreachable
    """
```

### Data Types
```python
@dataclass
class StoreResult:
    costs_inserted: int
    costs_updated: int
    waste_inserted: int
    waste_updated: int
    success: bool
    error: str | None
```

### Environment Variables
| Variable | Required | Description |
|----------|----------|-------------|
| `POSTGRES_HOST` | Yes | Database host |
| `POSTGRES_PORT` | No | Default: 5432 |
| `POSTGRES_DB` | Yes | Must be `finops_data` |
| `POSTGRES_USER` | Yes | Database user |
| `POSTGRES_PASSWORD` | Yes | Database password |

---

## 4. query_history.py

### Purpose
Retrieves current and historical data for comparison reports.

### Entry Point
```python
def query_comparison_data(
    current_start: date,
    current_end: date,
    previous_start: date,
    previous_end: date
) -> ComparisonData:
    """
    Query cost snapshots for two periods to enable comparison.

    Args:
        current_start: Start of current period
        current_end: End of current period
        previous_start: Start of comparison period
        previous_end: End of comparison period

    Returns:
        ComparisonData with both periods and waste summary
    """
```

### Data Types
```python
@dataclass
class PeriodData:
    start_date: date
    end_date: date
    accounts: list[AccountSummary]

@dataclass
class AccountSummary:
    account_id: str
    account_name: str
    total_spend: float
    services: dict[str, float]

@dataclass
class WasteSummary:
    account_id: str
    resource_type: str
    count: int
    total_waste: float

@dataclass
class ComparisonData:
    current_week: PeriodData
    previous_week: PeriodData
    waste_summary: list[WasteSummary]
```

---

## 5. generate_report.py

### Purpose
Sends comparison data to LiteLLM and formats the AI response.

### Entry Point
```python
def generate_report(
    comparison_data: ComparisonData,
    model_override: str | None = None
) -> ReportResult:
    """
    Generate Markdown report using LiteLLM.

    Args:
        comparison_data: Data from query_history
        model_override: Optional model name to use instead of default

    Returns:
        ReportResult with Markdown content and metadata

    Raises:
        BudgetExceededError: If monthly budget exhausted
        ModelUnavailableError: If all models unavailable
    """
```

### Data Types
```python
import hashlib

@dataclass
class ReportResult:
    markdown: str
    model_used: str
    prompt_hash: str  # SHA-256 of prompt for reproducibility
    generation_time_ms: int
    tokens_used: int

def compute_prompt_hash(prompt: str) -> str:
    return hashlib.sha256(prompt.encode()).hexdigest()
```

### Environment Variables
| Variable | Required | Description |
|----------|----------|-------------|
| `LITELLM_URL` | Yes | LiteLLM proxy URL (http://litellm:4000) |
| `LITELLM_API_KEY` | Yes | LiteLLM master key |
| `DEFAULT_MODEL` | No | Default: cost-analyzer |

---

## 6. publish_to_webui.py

### Purpose
Uploads generated reports to Open WebUI for RAG queries.

### Entry Point
```python
def publish_report(
    report: ReportResult,
    report_date: date,
    period_start: date,
    period_end: date
) -> PublishResult:
    """
    Upload Markdown report to Open WebUI.

    Args:
        report: Generated report from generate_report
        report_date: Date report was generated
        period_start: Start of analysis period
        period_end: End of analysis period

    Returns:
        PublishResult with file ID and status
    """
```

### Data Types
```python
@dataclass
class PublishResult:
    file_id: str
    collection: str
    filename: str
    success: bool
    error: str | None
```

### Environment Variables
| Variable | Required | Description |
|----------|----------|-------------|
| `OPENWEBUI_URL` | Yes | Open WebUI API URL |
| `OPENWEBUI_API_KEY` | Yes | API authentication key |
| `OPENWEBUI_COLLECTION` | No | Default: finops-reports |

---

## Error Types

All scripts use these common error types:

```python
class CloudSentinelError(Exception):
    """Base exception for all CloudSentinel errors."""
    pass

class ConfigurationError(CloudSentinelError):
    """Missing or invalid configuration."""
    pass

class DatabaseConnectionError(CloudSentinelError):
    """Cannot connect to PostgreSQL."""
    pass

class AWSAuthError(CloudSentinelError):
    """AWS authentication failed."""
    pass

class BudgetExceededError(CloudSentinelError):
    """LiteLLM budget limit reached."""
    pass

class ModelUnavailableError(CloudSentinelError):
    """No AI models available (including fallbacks)."""
    pass
```

---

## Testing Contracts

Each script must have corresponding test fixtures:

```python
# tests/fixtures/cost_data.py
SAMPLE_COST_RESULT = CostFetchResult(
    scan_date=date(2025, 12, 9),
    accounts=[
        AccountCostData(
            account_id="123456789012",
            account_name="prod",
            total_spend=12345.67,
            currency="USD",
            services={"EC2": 8000.00, "S3": 2000.00, "RDS": 2345.67},
            raw_response={"ResultsByTime": [...]}
        )
    ],
    errors=[]
)

# tests/fixtures/waste_data.py
SAMPLE_WASTE_RESULT = WasteFetchResult(
    scan_date=date(2025, 12, 9),
    metrics=[
        WasteMetric(
            account_id="123456789012",
            resource_type=ResourceType.UNUSED_EC2,
            resource_id="i-0abc123def456",
            resource_name="old-dev-server",
            estimated_waste=150.00,
            raw_response={"Reservations": [...]}
        )
    ],
    errors=[]
)
```
