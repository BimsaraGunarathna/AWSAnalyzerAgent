#!/usr/bin/env python3
"""
Simple HTTP server to trigger Kestra flows without API authentication.
This inserts executions directly into Kestra's database queue.

Usage:
    python3 scripts/trigger-server.py

Then trigger flows with:
    curl -X POST http://localhost:9090/trigger/finops-daily-ingest

Environment variables:
    TRIGGER_PORT     - Server port (default: 9090)
    POSTGRES_HOST    - PostgreSQL host (default: localhost)
    POSTGRES_PORT    - PostgreSQL port (default: 5432)
    POSTGRES_USER    - PostgreSQL user (default: kestra)
    POSTGRES_PASSWORD - PostgreSQL password (required)
    POSTGRES_DB      - PostgreSQL database (default: kestra)
"""

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from http.server import HTTPServer, BaseHTTPRequestHandler
import subprocess

# Configuration
PORT = int(os.environ.get("TRIGGER_PORT", "9090"))
NAMESPACE = "cloudsentinel.finops"
TENANT_ID = "main"

# Available flows
FLOWS = {
    "finops-daily-ingest": {
        "inputs": {
            "days_back": 7,
            "regions": "us-east-1,us-west-2,eu-west-1",
            "account_ids": ""
        }
    },
    "finops-weekly-report": {
        "inputs": {
            "model_override": ""
        }
    },
    "finops-backfill": {
        "inputs": {
            "start_date": "",
            "end_date": "",
            "model_override": ""
        }
    }
}


def execute_sql(sql: str) -> str:
    """Execute SQL via docker exec."""
    cmd = [
        "docker", "exec", "kestra-postgres",
        "psql", "-U", "kestra", "-d", "kestra",
        "-t", "-c", sql
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise Exception(f"SQL Error: {result.stderr}")
    return result.stdout.strip()


def trigger_flow(flow_id: str, inputs: dict = None) -> dict:
    """Trigger a flow by inserting into executions table."""
    if flow_id not in FLOWS:
        return {"error": f"Unknown flow: {flow_id}", "available": list(FLOWS.keys())}

    flow_config = FLOWS[flow_id]
    final_inputs = {**flow_config.get("inputs", {}), **(inputs or {})}

    # Generate execution ID (Kestra format)
    execution_id = str(uuid.uuid4()).replace("-", "")[:22]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    # Get current flow revision
    try:
        revision = execute_sql(
            f"SELECT MAX((value->>'revision')::int) FROM flows "
            f"WHERE namespace = '{NAMESPACE}' AND (value->>'id') = '{flow_id}';"
        )
        revision = int(revision) if revision else 1
    except:
        revision = 1

    # Create execution record
    execution = {
        "tenantId": TENANT_ID,
        "id": execution_id,
        "namespace": NAMESPACE,
        "flowId": flow_id,
        "flowRevision": revision,
        "inputs": final_inputs,
        "state": {
            "current": "CREATED",
            "histories": [{"state": "CREATED", "date": now}],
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
        "deleted": False
    }

    execution_json = json.dumps(execution).replace("'", "''")
    key = f"{TENANT_ID}_{NAMESPACE}_{flow_id}_{execution_id}"

    # Insert into executions table
    sql = f"""
    INSERT INTO executions (key, value)
    VALUES ('{key}', '{execution_json}');
    """
    execute_sql(sql)

    return {
        "status": "triggered",
        "execution_id": execution_id,
        "flow_id": flow_id,
        "namespace": NAMESPACE,
        "ui_url": f"http://localhost:8080/ui/executions/{NAMESPACE}/{flow_id}/{execution_id}",
        "logs_command": f"docker-compose logs -f kestra | grep {execution_id}"
    }


class TriggerHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {args[0]}")

    def do_GET(self):
        if self.path == "/" or self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            response = {
                "status": "healthy",
                "available_flows": list(FLOWS.keys()),
                "trigger_url": f"POST /trigger/<flow-id>"
            }
            self.wfile.write(json.dumps(response, indent=2).encode())
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path.startswith("/trigger/"):
            flow_id = self.path.split("/trigger/")[1].split("?")[0]

            # Parse optional JSON body for inputs
            inputs = {}
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length > 0:
                body = self.rfile.read(content_length)
                try:
                    inputs = json.loads(body)
                except:
                    pass

            try:
                result = trigger_flow(flow_id, inputs)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(result, indent=2).encode())
            except Exception as e:
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode())
        else:
            self.send_response(404)
            self.end_headers()


def main():
    print(f"""
╔══════════════════════════════════════════════════════════════╗
║           CloudSentinel Flow Trigger Server                  ║
╠══════════════════════════════════════════════════════════════╣
║  Port: {PORT:<54} ║
║  Available flows:                                            ║
║    - finops-daily-ingest                                     ║
║    - finops-weekly-report                                    ║
║    - finops-backfill                                         ║
╠══════════════════════════════════════════════════════════════╣
║  Trigger with:                                               ║
║    curl -X POST http://localhost:{PORT}/trigger/finops-daily-ingest ║
╚══════════════════════════════════════════════════════════════╝
""")

    server = HTTPServer(("0.0.0.0", PORT), TriggerHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.shutdown()


if __name__ == "__main__":
    main()
