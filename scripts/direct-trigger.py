#!/usr/bin/env python3
"""
Directly trigger a Kestra flow by making internal API call.
This bypasses authentication by calling from within the container.

Usage: python3 scripts/direct-trigger.py [flow_id]
"""

import subprocess
import sys
import json
import time

NAMESPACE = "cloudsentinel.finops"
FLOW_ID = sys.argv[1] if len(sys.argv) > 1 else "finops-daily-ingest"

print(f"=== Direct Flow Trigger ===")
print(f"Namespace: {NAMESPACE}")
print(f"Flow ID: {FLOW_ID}")
print()

# Trigger via docker exec with curl to localhost inside container
cmd = [
    "docker", "exec", "kestra",
    "sh", "-c",
    f'curl -s -X POST "http://localhost:8080/api/v1/executions/{NAMESPACE}/{FLOW_ID}" '
    f'-H "Content-Type: application/json" -H "X-Internal-Request: true"'
]

print("Triggering flow...")
result = subprocess.run(cmd, capture_output=True, text=True)

if result.returncode != 0:
    print(f"ERROR: {result.stderr}")
    sys.exit(1)

response = result.stdout
print(f"Response: {response}")

# Try to parse as JSON
try:
    data = json.loads(response) if response else {}
    execution_id = data.get('id')
    if execution_id:
        print(f"\n✓ Flow triggered successfully!")
        print(f"Execution ID: {execution_id}")
        print(f"\nMonitor with:")
        print(f"  docker-compose logs -f kestra | grep {execution_id}")
    else:
        print(f"\nUnexpected response - no execution ID found")
except json.JSONDecodeError:
    print(f"\nResponse is not JSON: {response}")
