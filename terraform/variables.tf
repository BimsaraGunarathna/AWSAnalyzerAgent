# CloudSentinel Terraform Variables
# Constitution Principle IV: Configuration as Code

# ============================================================================
# AWS Configuration
# ============================================================================

variable "aws_region" {
  description = "AWS region for resources"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Deployment environment (development, staging, production)"
  type        = string
  default     = "development"

  validation {
    condition     = contains(["development", "staging", "production"], var.environment)
    error_message = "Environment must be development, staging, or production."
  }
}

# ============================================================================
# Account Configuration
# ============================================================================

variable "management_account_id" {
  description = "AWS Account ID where Kestra IAM user is created (management/root account)"
  type        = string
  default     = ""  # Will use current account if empty
}

variable "member_account_ids" {
  description = "List of AWS Account IDs to scan for costs (member accounts)"
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for id in var.member_account_ids : can(regex("^\\d{12}$", id))])
    error_message = "All account IDs must be exactly 12 digits."
  }
}

# ============================================================================
# IAM Configuration
# ============================================================================

variable "kestra_user_name" {
  description = "Name of the IAM user for Kestra (in management account)"
  type        = string
  default     = "kestra-agent"
}

variable "auditor_role_name" {
  description = "Name of the auditor role in member accounts"
  type        = string
  default     = "KestraAuditorRole"
}

variable "external_id" {
  description = "External ID for role assumption (security best practice)"
  type        = string
  default     = "cloudsentinel"
  sensitive   = true
}

# ============================================================================
# Cost Explorer Configuration
# ============================================================================

variable "cost_explorer_granularity" {
  description = "Granularity for Cost Explorer queries (DAILY, MONTHLY)"
  type        = string
  default     = "DAILY"

  validation {
    condition     = contains(["DAILY", "MONTHLY"], var.cost_explorer_granularity)
    error_message = "Granularity must be DAILY or MONTHLY."
  }
}

variable "cost_lookback_days" {
  description = "Number of days to look back for cost data"
  type        = number
  default     = 30

  validation {
    condition     = var.cost_lookback_days >= 1 && var.cost_lookback_days <= 365
    error_message = "Lookback days must be between 1 and 365."
  }
}

# ============================================================================
# Tagging
# ============================================================================

variable "additional_tags" {
  description = "Additional tags to apply to all resources"
  type        = map(string)
  default     = {}
}
