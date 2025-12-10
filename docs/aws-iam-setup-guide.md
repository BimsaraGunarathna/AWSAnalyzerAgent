# AWS IAM Manual Setup Guide

This guide walks you through manually creating the AWS IAM resources required for CloudSentinel.

## Overview

CloudSentinel uses a **cross-account role assumption** pattern:

```
┌─────────────────────────────────────────────────────────────────┐
│                    Management Account                           │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  IAM User: kestra-agent                                  │   │
│  │  Permission: sts:AssumeRole ONLY                         │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
                              │
                              │ AssumeRole + ExternalId
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Member Account(s)                            │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │  IAM Role: KestraAuditorRole                             │   │
│  │  Permissions: Read-only (Cost Explorer, EC2, RDS)        │   │
│  │  Trust: Management Account + ExternalId                  │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

---

## Prerequisites

- AWS Console access to Management Account (with IAM permissions)
- AWS Console access to each Member Account (with IAM permissions)
- Note down your Account IDs:
  - Management Account ID: `____________`
  - Member Account ID(s): `____________`, `____________`

---

## Step 1: Generate External ID

The External ID adds security to role assumption. Generate a unique ID:

```bash
# Option 1: Use uuidgen
uuidgen
# Example output: 550e8400-e29b-41d4-a716-446655440000

# Option 2: Use openssl
openssl rand -hex 16
# Example output: a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6
```

**Save this External ID** - you'll need it for both the IAM user policy and the role trust policy.

```
My External ID: ________________________________
```

---

## Step 2: Create IAM User (Management Account)

### 2.1 Navigate to IAM

1. Sign in to **Management Account** AWS Console
2. Go to **IAM** → **Users**
3. Click **Create user**

### 2.2 User Details

| Field | Value |
|-------|-------|
| User name | `kestra-agent` |
| Path | `/cloudsentinel/` (optional but recommended) |
| Access key | Create access key (see step 2.4) |

### 2.3 Attach Permissions (Inline Policy)

1. After creating user, go to **Permissions** tab
2. Click **Add permissions** → **Create inline policy**
3. Select **JSON** tab
4. Paste this policy:

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "AssumeAuditorRoleInMemberAccounts",
            "Effect": "Allow",
            "Action": "sts:AssumeRole",
            "Resource": [
                "arn:aws:iam::MEMBER_ACCOUNT_ID_1:role/KestraAuditorRole",
                "arn:aws:iam::MEMBER_ACCOUNT_ID_2:role/KestraAuditorRole"
            ],
            "Condition": {
                "StringEquals": {
                    "sts:ExternalId": "YOUR_EXTERNAL_ID_HERE"
                }
            }
        }
    ]
}
```

5. **Replace**:
   - `MEMBER_ACCOUNT_ID_1`, `MEMBER_ACCOUNT_ID_2` with your actual account IDs
   - `YOUR_EXTERNAL_ID_HERE` with your External ID from Step 1
6. Click **Next** → Name it `CloudSentinel-AssumeAuditorRole` → **Create policy**

### 2.4 Create Access Key

1. Go to **Security credentials** tab
2. Click **Create access key**
3. Select **Application running outside AWS**
4. Click **Create access key**
5. **Download or copy** both values:

```
Access Key ID:     ________________________________
Secret Access Key: ________________________________
```

> **IMPORTANT**: Store the Secret Access Key securely. You won't be able to see it again!

---

## Step 3: Create Auditor Role (Each Member Account)

**Repeat these steps for EACH member account.**

### 3.1 Navigate to IAM

1. Sign in to **Member Account** AWS Console
2. Go to **IAM** → **Roles**
3. Click **Create role**

### 3.2 Select Trusted Entity

1. Select **AWS account**
2. Select **Another AWS account**
3. Enter **Management Account ID**
4. Check **Require external ID**
5. Enter your **External ID** from Step 1
6. Click **Next**

### 3.3 Add Permissions

Add these AWS managed policies:

| Policy Name | Purpose |
|-------------|---------|
| `ViewOnlyAccess` | General read-only access |
| `AWSBillingReadOnlyAccess` | Cost and billing data |

**Or create a custom policy** (recommended for least privilege):

Click **Create policy** → **JSON** → Paste:

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Sid": "CostExplorerReadOnly",
            "Effect": "Allow",
            "Action": [
                "ce:GetCostAndUsage",
                "ce:GetCostForecast",
                "ce:GetDimensionValues",
                "ce:GetReservationUtilization",
                "ce:GetSavingsPlansUtilization",
                "ce:GetTags"
            ],
            "Resource": "*"
        },
        {
            "Sid": "EC2ReadOnly",
            "Effect": "Allow",
            "Action": [
                "ec2:DescribeInstances",
                "ec2:DescribeVolumes",
                "ec2:DescribeSnapshots",
                "ec2:DescribeAddresses",
                "ec2:DescribeNatGateways",
                "ec2:DescribeRegions"
            ],
            "Resource": "*"
        },
        {
            "Sid": "RDSReadOnly",
            "Effect": "Allow",
            "Action": [
                "rds:DescribeDBInstances",
                "rds:DescribeDBClusters",
                "rds:ListTagsForResource"
            ],
            "Resource": "*"
        },
        {
            "Sid": "CloudWatchReadOnly",
            "Effect": "Allow",
            "Action": [
                "cloudwatch:GetMetricStatistics",
                "cloudwatch:ListMetrics"
            ],
            "Resource": "*"
        },
        {
            "Sid": "AccountInfo",
            "Effect": "Allow",
            "Action": [
                "iam:GetAccountSummary",
                "organizations:DescribeAccount"
            ],
            "Resource": "*"
        }
    ]
}
```

Name it `CloudSentinel-AuditorPolicy` → **Create policy**

Then attach it to the role.

### 3.4 Name and Create Role

| Field | Value |
|-------|-------|
| Role name | `KestraAuditorRole` |
| Description | `Read-only role for CloudSentinel FinOps agent` |

Click **Create role**

### 3.5 Verify Trust Policy

After creation, click on the role and verify the **Trust relationships** tab shows:

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Principal": {
                "AWS": "arn:aws:iam::MANAGEMENT_ACCOUNT_ID:root"
            },
            "Action": "sts:AssumeRole",
            "Condition": {
                "StringEquals": {
                    "sts:ExternalId": "YOUR_EXTERNAL_ID"
                }
            }
        }
    ]
}
```

---

## Step 4: Test the Configuration

### 4.1 Test from CLI

```bash
# Set credentials
export AWS_ACCESS_KEY_ID="your-access-key-id"
export AWS_SECRET_ACCESS_KEY="your-secret-access-key"

# Test caller identity (should show kestra-agent)
aws sts get-caller-identity

# Test role assumption
aws sts assume-role \
  --role-arn "arn:aws:iam::MEMBER_ACCOUNT_ID:role/KestraAuditorRole" \
  --role-session-name "test-session" \
  --external-id "YOUR_EXTERNAL_ID"
```

Expected output:
```json
{
    "Credentials": {
        "AccessKeyId": "ASIA...",
        "SecretAccessKey": "...",
        "SessionToken": "...",
        "Expiration": "2024-01-15T12:00:00Z"
    },
    "AssumedRoleUser": {
        "AssumedRoleId": "AROA...:test-session",
        "Arn": "arn:aws:sts::MEMBER_ACCOUNT_ID:assumed-role/KestraAuditorRole/test-session"
    }
}
```

### 4.2 Test Cost Explorer Access

```bash
# Use the assumed role credentials
export AWS_ACCESS_KEY_ID="ASIA..."
export AWS_SECRET_ACCESS_KEY="..."
export AWS_SESSION_TOKEN="..."

# Test Cost Explorer
aws ce get-cost-and-usage \
  --time-period Start=2024-01-01,End=2024-01-15 \
  --granularity DAILY \
  --metrics "UnblendedCost"
```

---

## Step 5: Configure CloudSentinel

Update your `.env` file with the credentials:

```bash
# AWS Credentials (from Step 2.4)
AWS_ACCESS_KEY_ID=your-access-key-id
AWS_SECRET_ACCESS_KEY=your-secret-access-key

# External ID (from Step 1)
AWS_EXTERNAL_ID=your-external-id

# Member Account IDs (comma-separated)
MEMBER_ACCOUNT_IDS=123456789012,234567890123

# Role name (should match Step 3.4)
AUDITOR_ROLE_NAME=KestraAuditorRole
```

---

## Security Checklist

- [ ] External ID is unique and stored securely
- [ ] IAM user has NO permissions except `sts:AssumeRole`
- [ ] Auditor role has read-only permissions only
- [ ] Access keys are stored in `.env` (not committed to git)
- [ ] `.env` is in `.gitignore`
- [ ] Trust policy requires External ID

---

## Troubleshooting

### "Access Denied" when assuming role

1. Verify the Management Account ID in trust policy
2. Verify External ID matches exactly (case-sensitive)
3. Check IAM user policy has correct member account IDs

### "The security token included in the request is invalid"

1. Check that Access Key ID and Secret are correct
2. Ensure no extra whitespace in credentials
3. Verify credentials haven't been rotated/deleted

### Cost Explorer returns no data

1. Cost Explorer must be enabled (can take 24 hours)
2. Check date range is valid (not future dates)
3. Ensure account has billing data

---

## Quick Reference

| Resource | Location | Name |
|----------|----------|------|
| IAM User | Management Account | `kestra-agent` |
| User Policy | Management Account | `CloudSentinel-AssumeAuditorRole` |
| IAM Role | Each Member Account | `KestraAuditorRole` |
| Role Policy | Each Member Account | `CloudSentinel-AuditorPolicy` |

| Configuration | Value |
|---------------|-------|
| External ID | `________________` |
| Management Account | `________________` |
| Member Account(s) | `________________` |
