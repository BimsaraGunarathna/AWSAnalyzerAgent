# CloudSentinel Terraform Configuration
# Constitution Principle I: Security First (Read-Only Zero Trust)
# Constitution Principle IV: Configuration as Code

terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }

  # Backend configuration - uncomment and configure for production
  # backend "s3" {
  #   bucket         = "cloudsentinel-terraform-state"
  #   key            = "iam/terraform.tfstate"
  #   region         = "us-east-1"
  #   encrypt        = true
  #   dynamodb_table = "cloudsentinel-terraform-locks"
  # }
}

# AWS Provider - Management Account
provider "aws" {
  region = var.aws_region

  # Use default credential chain (env vars, shared credentials, IAM role)
  # Do NOT hardcode credentials here

  default_tags {
    tags = {
      Project     = "CloudSentinel"
      ManagedBy   = "Terraform"
      Environment = var.environment
    }
  }
}

# Provider alias for each member account (for cross-account role creation)
# Uncomment and configure as needed for multi-account setup
# provider "aws" {
#   alias  = "member_account_1"
#   region = var.aws_region
#
#   assume_role {
#     role_arn = "arn:aws:iam::${var.member_account_ids[0]}:role/OrganizationAccountAccessRole"
#   }
# }

# Data source: Current AWS account
data "aws_caller_identity" "current" {}

# Data source: Current AWS region
data "aws_region" "current" {}

# Local values
locals {
  management_account_id = data.aws_caller_identity.current.account_id

  # Common tags for all resources
  common_tags = {
    Project           = "CloudSentinel"
    SecurityPrinciple = "ReadOnlyZeroTrust"
  }
}

# Outputs
output "management_account_id" {
  description = "The AWS account ID where Kestra IAM user is created"
  value       = local.management_account_id
}

output "kestra_user_arn" {
  description = "ARN of the Kestra IAM user"
  value       = aws_iam_user.kestra_agent.arn
}

output "auditor_role_arn_template" {
  description = "Template for KestraAuditorRole ARN in member accounts"
  value       = "arn:aws:iam::ACCOUNT_ID:role/${var.auditor_role_name}"
}
