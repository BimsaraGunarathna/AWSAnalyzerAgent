#!/bin/bash
# CloudSentinel Namespace Files Sync
# Copies Python scripts to Kestra namespace storage so {{ read() }} works in flows
#
# Usage: ./scripts/sync-namespace-files.sh
#
# This script copies all Python scripts to the cloudsentinel.finops namespace storage
# Required for {{ read('scripts/...') }} to work in Kestra flows
#
# Can be run either:
#   1. On the host: ./scripts/sync-namespace-files.sh (uses docker exec)
#   2. Inside container: Set INSIDE_CONTAINER=1 and run directly

set -e

NAMESPACE="cloudsentinel.finops"
NAMESPACE_STORAGE="/app/storage/main/${NAMESPACE//.//}/_files"

echo "=== CloudSentinel Namespace Files Sync ==="

# Detect if running inside container or on host
if [ "${INSIDE_CONTAINER:-0}" = "1" ] || [ -f "/app/kestra" ]; then
    # Running inside the Kestra container
    echo "Running inside Kestra container"

    SCRIPTS_SRC="/app/scripts"
    PROMPTS_SRC="/app/config/prompts"

    # Create namespace storage directories
    mkdir -p "${NAMESPACE_STORAGE}/scripts"
    mkdir -p "${NAMESPACE_STORAGE}/prompts"

    # Copy Python scripts
    echo "Copying Python scripts..."
    for script in ${SCRIPTS_SRC}/*.py; do
        if [ -f "$script" ]; then
            filename=$(basename "$script")
            cp "$script" "${NAMESPACE_STORAGE}/scripts/${filename}"
            echo "  ✓ ${filename}"
        fi
    done

    # Copy prompt templates
    if [ -d "$PROMPTS_SRC" ]; then
        echo "Copying prompt templates..."
        for prompt in ${PROMPTS_SRC}/*.md; do
            if [ -f "$prompt" ]; then
                filename=$(basename "$prompt")
                cp "$prompt" "${NAMESPACE_STORAGE}/prompts/${filename}"
                echo "  ✓ ${filename}"
            fi
        done
    fi
else
    # Running on host - use docker exec
    echo "Running on host (using docker exec)"

    # Check if Kestra container is running
    if ! docker ps --format '{{.Names}}' | grep -q '^kestra$'; then
        echo "ERROR: Kestra container is not running"
        echo "Start it with: docker compose up -d"
        exit 1
    fi

    # Create namespace storage directories
    docker exec kestra mkdir -p "${NAMESPACE_STORAGE}/scripts"
    docker exec kestra mkdir -p "${NAMESPACE_STORAGE}/prompts"

    # Copy Python scripts
    echo "Copying Python scripts..."
    docker exec kestra sh -c "cp /app/scripts/*.py ${NAMESPACE_STORAGE}/scripts/ 2>/dev/null" && \
        docker exec kestra ls "${NAMESPACE_STORAGE}/scripts/" | while read f; do echo "  ✓ $f"; done

    # Copy prompt templates
    echo "Copying prompt templates..."
    docker exec kestra sh -c "cp /app/config/prompts/*.md ${NAMESPACE_STORAGE}/prompts/ 2>/dev/null" && \
        docker exec kestra ls "${NAMESPACE_STORAGE}/prompts/" | while read f; do echo "  ✓ $f"; done
fi

echo ""
echo "=== Sync Complete ==="
echo ""
echo "Files can now be accessed in flows using:"
echo "  {{ read('scripts/fetch_aws_costs.py') }}"
echo "  {{ read('prompts/weekly-report.md') }}"
echo "  etc."
