#!/usr/bin/env python3
"""
Queue a Kestra flow execution directly in the database.
This bypasses the API and triggers the flow via the internal queue.

Usage: python3 scripts/queue-execution.py [flow_id]
"""

import subprocess
import sys
import json
import uuid
from datetime import datetime, timezone

NAMESPACE = "cloudsentinel.finops"
TENANT_ID = "main"
FLOW_ID = sys.argv[1] if len(sys.argv) > 1 else "finops-daily-ingest"

print(f"=== Queue Flow Execution ===")
print(f"Namespace: {NAMESPACE}")
print(f"Flow ID: {FLOW_ID}")
print()

# Generate execution ID
execution_id = str(uuid.uuid4()).replace("-", "")[:22]  # Kestra uses short IDs
now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

# Create execution value as Kestra expects
execution = {
    "tenantId": TENANT_ID,
    "id": execution_id,
    "namespace": NAMESPACE,
    "flowId": FLOW_ID,
    "flowRevision": 1,
    "inputs": {
        "days_back": 7,
        "regions": "us-east-1,us-west-2,eu-west-1",
        "account_ids": ""
    },
    "state": {
        "current": "CREATED",
        "histories": [
            {
                "state": "CREATED",
                "date": now
            }
        ],
        "duration": "PT0S",
        "startDate": now
    },
    "labels": [],
    "outputs": {},
    "metadata": {
        "attemptNumber": 1,
        "originalCreatedDate": now
    },
    "originalId": execution_id,
    "deleted": False,
    "scheduleDate": now
}

# Queue message
queue_value = {
    "type": "io.kestra.core.models.executions.Execution",
    "uid": str(uuid.uuid4()),
    "date": now,
    "consumer": "io.kestra.jdbc.runner.JdbcExecutor",
    "data": execution
}

queue_key = f"Execution_{execution_id}"
queue_json = json.dumps(queue_value).replace("'", "''")

# Insert into queues table
sql = f"""
INSERT INTO queues (type, key, value)
VALUES ('io.kestra.core.models.executions.Execution', '{queue_key}', '{queue_json}');
"""

print(f"Execution ID: {execution_id}")
print("Inserting into queue...")

cmd = [
    "docker", "exec", "kestra-postgres",
    "psql", "-U", "kestra", "-d", "kestra",
    "-c", sql
]

try:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"ERROR: {result.stderr}")
        sys.exit(1)
    print("✓ Execution queued successfully!")
    print()
    print(f"Monitor with:")
    print(f"  docker-compose logs -f kestra | grep {execution_id}")
except Exception as e:
    print(f"ERROR: {e}")
    sys.exit(1)
