# CloudSentinel Auditor Role for Member Accounts
# Constitution Principle I: Security First (Read-Only Zero Trust)
# This role provides READ-ONLY access to cost and resource data

# ============================================================================
# IAM Role: KestraAuditorRole
# Purpose: Read-only access to Cost Explorer, EC2, RDS for waste detection
# Deployed: In each member account that needs to be scanned
# ============================================================================

resource "aws_iam_role" "kestra_auditor" {
  name = var.auditor_role_name
  path = "/cloudsentinel/"

  # Trust policy: Allow kestra-agent user from management account to assume
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AllowKestraAgentAssume"
        Effect = "Allow"
        Principal = {
          AWS = "arn:aws:iam::${var.management_account_id != "" ? var.management_account_id : local.management_account_id}:user/${var.kestra_user_name}"
        }
        Action = "sts:AssumeRole"
        Condition = {
          StringEquals = {
            "sts:ExternalId" = var.external_id
          }
        }
      }
    ]
  })

  # Session duration (1 hour default, max 12 hours)
  max_session_duration = 3600

  tags = merge(local.common_tags, {
    Purpose = "FinOpsAuditor"
  })
}

# ============================================================================
# IAM Policy: Read-only Cost Explorer access
# ============================================================================

resource "aws_iam_policy" "cost_explorer_readonly" {
  name        = "CloudSentinel-CostExplorerReadOnly"
  path        = "/cloudsentinel/"
  description = "Read-only access to AWS Cost Explorer for FinOps analysis"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "CostExplorerReadOnly"
        Effect = "Allow"
        Action = [
          "ce:GetCostAndUsage",
          "ce:GetCostForecast",
          "ce:GetReservationUtilization",
          "ce:GetSavingsPlansUtilization",
          "ce:GetDimensionValues",
          "ce:GetTags",
          "ce:GetCostCategories"
        ]
        Resource = "*"
      },
      {
        Sid    = "BillingReadOnly"
        Effect = "Allow"
        Action = [
          "aws-portal:ViewBilling",
          "aws-portal:ViewUsage"
        ]
        Resource = "*"
      }
    ]
  })

  tags = local.common_tags
}

# ============================================================================
# IAM Policy: Read-only EC2 access (for waste detection)
# ============================================================================

resource "aws_iam_policy" "ec2_readonly" {
  name        = "CloudSentinel-EC2ReadOnly"
  path        = "/cloudsentinel/"
  description = "Read-only access to EC2 for resource hygiene detection"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "EC2DescribeReadOnly"
        Effect = "Allow"
        Action = [
          "ec2:DescribeInstances",
          "ec2:DescribeVolumes",
          "ec2:DescribeSnapshots",
          "ec2:DescribeAddresses",
          "ec2:DescribeNatGateways",
          "ec2:DescribeTags"
        ]
        Resource = "*"
      },
      {
        Sid    = "CloudWatchMetricsReadOnly"
        Effect = "Allow"
        Action = [
          "cloudwatch:GetMetricData",
          "cloudwatch:GetMetricStatistics",
          "cloudwatch:ListMetrics"
        ]
        Resource = "*"
      }
    ]
  })

  tags = local.common_tags
}

# ============================================================================
# IAM Policy: Read-only RDS access (for idle database detection)
# ============================================================================

resource "aws_iam_policy" "rds_readonly" {
  name        = "CloudSentinel-RDSReadOnly"
  path        = "/cloudsentinel/"
  description = "Read-only access to RDS for idle database detection"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "RDSDescribeReadOnly"
        Effect = "Allow"
        Action = [
          "rds:DescribeDBInstances",
          "rds:DescribeDBClusters",
          "rds:ListTagsForResource"
        ]
        Resource = "*"
      }
    ]
  })

  tags = local.common_tags
}

# ============================================================================
# Attach policies to role
# ============================================================================

resource "aws_iam_role_policy_attachment" "cost_explorer" {
  role       = aws_iam_role.kestra_auditor.name
  policy_arn = aws_iam_policy.cost_explorer_readonly.arn
}

resource "aws_iam_role_policy_attachment" "ec2" {
  role       = aws_iam_role.kestra_auditor.name
  policy_arn = aws_iam_policy.ec2_readonly.arn
}

resource "aws_iam_role_policy_attachment" "rds" {
  role       = aws_iam_role.kestra_auditor.name
  policy_arn = aws_iam_policy.rds_readonly.arn
}

# ============================================================================
# Outputs
# ============================================================================

output "auditor_role_arn" {
  description = "ARN of the KestraAuditorRole"
  value       = aws_iam_role.kestra_auditor.arn
}

output "auditor_role_name" {
  description = "Name of the KestraAuditorRole"
  value       = aws_iam_role.kestra_auditor.name
}

# ============================================================================
# DEPLOYMENT NOTES
# ============================================================================
#
# To deploy this role in a member account:
#
# 1. Configure AWS CLI for the member account
# 2. Set the management_account_id variable:
#    terraform apply -var="management_account_id=123456789012"
#
# 3. For multi-account deployment, use Terraform workspaces or
#    AWS Organizations StackSets
#
# ============================================================================
