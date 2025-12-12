#!/bin/bash
# CloudSentinel Flow Trigger Script
# Triggers Kestra flows via API and monitors execution
#
# Usage: ./scripts/trigger-flow.sh [flow-id] [--wait]
#
# Environment variables:
#   KESTRA_URL      - Kestra API URL (default: http://localhost:8080)
#   KESTRA_USER     - Kestra username (will prompt if not set)
#   KESTRA_PASSWORD - Kestra password (will prompt if not set)
#
# Examples:
#   ./scripts/trigger-flow.sh finops-daily-ingest
#   ./scripts/trigger-flow.sh finops-daily-ingest --wait
#   KESTRA_USER=admin KESTRA_PASSWORD=secret ./scripts/trigger-flow.sh

set -e

KESTRA_URL="${KESTRA_URL:-http://localhost:8080}"
NAMESPACE="cloudsentinel.finops"
FLOW_ID="${1:-finops-daily-ingest}"
WAIT_FOR_COMPLETION="${2:-}"

echo "=== CloudSentinel Flow Trigger ==="
echo "Kestra URL: ${KESTRA_URL}"
echo "Namespace: ${NAMESPACE}"
echo "Flow ID: ${FLOW_ID}"
echo ""

# Check if Kestra is healthy
echo "Checking Kestra health..."
if ! curl -sf "http://localhost:8081/health" > /dev/null 2>&1; then
    echo "ERROR: Kestra is not responding"
    exit 1
fi
echo "✓ Kestra is healthy"
echo ""

# Get credentials if not set
if [ -z "$KESTRA_USER" ]; then
    echo -n "Kestra username: "
    read KESTRA_USER
fi

if [ -z "$KESTRA_PASSWORD" ]; then
    echo -n "Kestra password: "
    read -s KESTRA_PASSWORD
    echo ""
fi

AUTH_HEADER=""
if [ -n "$KESTRA_USER" ] && [ -n "$KESTRA_PASSWORD" ]; then
    AUTH_HEADER="-u ${KESTRA_USER}:${KESTRA_PASSWORD}"
fi

# Trigger the flow
echo "Triggering flow: ${NAMESPACE}/${FLOW_ID}..."
RESPONSE=$(curl -s ${AUTH_HEADER} -X POST "${KESTRA_URL}/api/v1/executions/${NAMESPACE}/${FLOW_ID}" \
    -H "Content-Type: multipart/form-data" \
    2>&1)

# Check if response is valid JSON
if ! echo "$RESPONSE" | python3 -c "import sys, json; json.load(sys.stdin)" 2>/dev/null; then
    echo "ERROR: Invalid response from Kestra API"
    echo "Response: $RESPONSE"
    exit 1
fi

# Extract execution ID
EXECUTION_ID=$(echo "$RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('id', ''))")

if [ -z "$EXECUTION_ID" ]; then
    echo "ERROR: Failed to get execution ID"
    echo "Response: $RESPONSE"
    exit 1
fi

echo "✓ Flow triggered successfully"
echo "Execution ID: ${EXECUTION_ID}"
echo ""
echo "View in UI: ${KESTRA_URL}/ui/executions/${NAMESPACE}/${FLOW_ID}/${EXECUTION_ID}"
echo ""

# If --wait flag is set, monitor the execution
if [ "$WAIT_FOR_COMPLETION" == "--wait" ]; then
    echo "Waiting for execution to complete..."
    echo ""

    while true; do
        STATUS_RESPONSE=$(curl -s "${KESTRA_URL}/api/v1/executions/${EXECUTION_ID}" 2>&1)
        STATE=$(echo "$STATUS_RESPONSE" | python3 -c "import sys, json; print(json.load(sys.stdin).get('state', {}).get('current', 'UNKNOWN'))" 2>/dev/null || echo "UNKNOWN")

        case "$STATE" in
            "SUCCESS")
                echo "✓ Execution completed successfully!"
                exit 0
                ;;
            "FAILED"|"KILLED"|"CANCELLED")
                echo "✗ Execution failed with state: $STATE"
                echo ""
                echo "Check logs with: docker-compose logs kestra | grep ${EXECUTION_ID}"
                exit 1
                ;;
            "UNKNOWN")
                echo "  Waiting... (state unknown)"
                ;;
            *)
                echo "  State: $STATE"
                ;;
        esac

        sleep 5
    done
fi

echo "Monitor logs with:"
echo "  docker-compose logs -f kestra | grep ${EXECUTION_ID}"
