# CloudSentinel IAM User for Kestra
# Constitution Principle I: Security First (Read-Only Zero Trust)
# This user can ONLY assume roles - no direct AWS permissions

# ============================================================================
# IAM User: kestra-agent
# Purpose: Single IAM user in management account with sts:AssumeRole only
# ============================================================================

resource "aws_iam_user" "kestra_agent" {
  name = var.kestra_user_name
  path = "/cloudsentinel/"

  tags = merge(local.common_tags, {
    Purpose = "KestraOrchestrator"
  })
}

# ============================================================================
# IAM Policy: Allow assuming KestraAuditorRole in member accounts ONLY
# ============================================================================

resource "aws_iam_policy" "assume_auditor_role" {
  name        = "CloudSentinel-AssumeAuditorRole"
  path        = "/cloudsentinel/"
  description = "Allows assuming KestraAuditorRole in member accounts for read-only access"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "AssumeAuditorRoleInMemberAccounts"
        Effect = "Allow"
        Action = "sts:AssumeRole"
        Resource = [
          for account_id in var.member_account_ids :
          "arn:aws:iam::${account_id}:role/${var.auditor_role_name}"
        ]
        Condition = {
          StringEquals = {
            "sts:ExternalId" = var.external_id
          }
        }
      }
    ]
  })

  tags = local.common_tags
}

# Attach policy to user
resource "aws_iam_user_policy_attachment" "kestra_assume_role" {
  user       = aws_iam_user.kestra_agent.name
  policy_arn = aws_iam_policy.assume_auditor_role.arn
}

# ============================================================================
# Access Key for Kestra (store securely - NOT in plain text)
# ============================================================================

resource "aws_iam_access_key" "kestra_agent" {
  user = aws_iam_user.kestra_agent.name

  # Access key will be output - store in secrets manager or .env
  # lifecycle {
  #   create_before_destroy = true
  # }
}

# ============================================================================
# Outputs (sensitive - handle carefully)
# ============================================================================

output "kestra_access_key_id" {
  description = "Access Key ID for Kestra IAM user"
  value       = aws_iam_access_key.kestra_agent.id
  sensitive   = false  # ID is not secret
}

output "kestra_secret_access_key" {
  description = "Secret Access Key for Kestra IAM user (store securely!)"
  value       = aws_iam_access_key.kestra_agent.secret
  sensitive   = true  # NEVER expose this in logs
}

# ============================================================================
# SECURITY NOTES
# ============================================================================
#
# 1. This IAM user has NO direct permissions to any AWS services
# 2. The ONLY action allowed is sts:AssumeRole to specific roles
# 3. The external_id provides additional security for role assumption
# 4. Store the secret access key in:
#    - AWS Secrets Manager (recommended)
#    - HashiCorp Vault
#    - Environment variables (development only)
#
# To retrieve the secret key after apply:
#   terraform output -raw kestra_secret_access_key
#
# ============================================================================
