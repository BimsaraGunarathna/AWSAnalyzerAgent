#!/bin/bash
# CloudSentinel Kestra Entrypoint
# Automatically Base64 encodes secrets for Kestra's env secret backend
# This maintains Constitution Principle II (single docker-compose deployment)

set -e

# Function to base64 encode a value if it exists
encode_secret() {
    local var_name="$1"
    local raw_value="${!var_name}"

    if [ -n "$raw_value" ]; then
        # Base64 encode the value (Linux-compatible, no newlines)
        export "SECRET_${var_name}=$(echo -n "$raw_value" | base64 -w 0 2>/dev/null || echo -n "$raw_value" | base64)"
        echo "Encoded SECRET_${var_name}"
    fi
}

echo "=== CloudSentinel Kestra Startup ==="
echo "Encoding secrets for Kestra..."

# Encode AWS credentials
encode_secret "AWS_ACCESS_KEY_ID"
encode_secret "AWS_SECRET_ACCESS_KEY"
encode_secret "AWS_EXTERNAL_ID"
encode_secret "AWS_ASSUME_ROLE_NAME"
encode_secret "AWS_MEMBER_ACCOUNT_IDS"

# Encode database credentials
encode_secret "POSTGRES_USER"
encode_secret "POSTGRES_PASSWORD"

# Encode API keys
encode_secret "OPENWEBUI_API_KEY"
encode_secret "LITELLM_MASTER_KEY"

echo "Secrets encoded successfully"

# Sync namespace files (scripts and prompts) to Kestra storage
# This allows {{ read('scripts/...') }} to work in flows
echo ""
echo "Syncing namespace files..."
NAMESPACE_STORAGE="/app/storage/main/cloudsentinel/finops/_files"
mkdir -p "${NAMESPACE_STORAGE}/scripts" "${NAMESPACE_STORAGE}/prompts"

# Copy Python scripts
if [ -d "/app/scripts" ]; then
    cp /app/scripts/*.py "${NAMESPACE_STORAGE}/scripts/" 2>/dev/null || true
    echo "Synced Python scripts to namespace storage"
fi

# Copy prompt templates
if [ -d "/app/config/prompts" ]; then
    cp /app/config/prompts/*.md "${NAMESPACE_STORAGE}/prompts/" 2>/dev/null || true
    echo "Synced prompt templates to namespace storage"
fi

echo "Starting Kestra..."

# Execute the original Kestra command
exec /app/kestra "$@"
