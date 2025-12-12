# CloudSentinel Troubleshooting Guide

T041 [Phase 8] Implementation - Common issues and solutions.

## Quick Diagnostics

```bash
# Check all container status
docker compose ps

# View logs for all services
docker compose logs --tail=50

# View logs for specific service
docker compose logs -f kestra
docker compose logs -f litellm
docker compose logs -f kestra-postgres
```

---

## Container Issues

### Problem: Containers fail to start

**Symptoms**: `docker compose up` shows errors, containers restart repeatedly

**Solutions**:

1. **Check port conflicts**:
   ```bash
   # Find what's using required ports
   lsof -i :5432  # PostgreSQL
   lsof -i :8080  # Kestra UI
   lsof -i :4000  # LiteLLM
   lsof -i :3000  # Open WebUI
   ```

2. **Check .env file**:
   ```bash
   # Ensure .env exists and has required variables
   cat .env | grep -E "^(POSTGRES|ANTHROPIC|OPENAI)"
   ```

3. **Check Docker resources**:
   ```bash
   docker system df
   docker system prune -f  # Clean up unused resources
   ```

4. **Restart Docker daemon**:
   ```bash
   # macOS
   osascript -e 'quit app "Docker"' && open -a Docker

   # Linux
   sudo systemctl restart docker
   ```

### Problem: PostgreSQL container exits immediately

**Symptoms**: `kestra-postgres` exits with code 1

**Solutions**:

1. **Check volume permissions**:
   ```bash
   docker volume inspect kestra_db_data
   ```

2. **Remove corrupted volume and reinitialize**:
   ```bash
   docker compose down
   docker volume rm kestra_db_data
   docker compose up -d
   ```

3. **Check init.sql for errors**:
   ```bash
   docker compose logs kestra-postgres | grep -i error
   ```

---

## Database Issues

### Problem: "finops_data" database doesn't exist

**Symptoms**: Scripts fail with "database does not exist"

**Solution**:
```bash
# Check if database exists
docker exec kestra-postgres psql -U kestra -c "\l" | grep finops_data

# If missing, reinitialize
docker exec -i kestra-postgres psql -U kestra < postgres-init/init.sql
```

### Problem: Connection refused

**Symptoms**: Scripts can't connect to PostgreSQL

**Solutions**:

1. **Check container is running**:
   ```bash
   docker compose ps kestra-postgres
   ```

2. **Verify connection from inside network**:
   ```bash
   docker exec kestra ping -c 1 kestra-postgres
   ```

3. **Check environment variables**:
   ```bash
   # Verify POSTGRES_HOST is set correctly
   echo $POSTGRES_HOST  # Should be 'kestra-postgres' in Docker
   ```

### Problem: Constraint violation on insert

**Symptoms**: `unique_cost_scan` or similar constraint errors

**Solution**: Data already exists for that date/account. Use upsert or delete existing:
```bash
# Check existing data
docker exec kestra-postgres psql -U kestra -d finops_data -c \
  "SELECT * FROM cost_snapshots WHERE scan_date = 'YYYY-MM-DD' AND account_id = 'XXXXXXXXXXXX';"

# Delete if needed
docker exec kestra-postgres psql -U kestra -d finops_data -c \
  "DELETE FROM cost_snapshots WHERE scan_date = 'YYYY-MM-DD' AND account_id = 'XXXXXXXXXXXX';"
```

---

## AWS Issues

### Problem: AssumeRole fails

**Symptoms**: "AccessDenied" when assuming KestraAuditorRole

**Solutions**:

1. **Verify IAM user credentials**:
   ```bash
   # Test credentials
   AWS_ACCESS_KEY_ID=xxx AWS_SECRET_ACCESS_KEY=yyy aws sts get-caller-identity
   ```

2. **Check external ID**:
   ```bash
   # External ID must match Terraform configuration
   echo $AWS_EXTERNAL_ID
   ```

3. **Verify trust policy in member account**:
   - Go to IAM > Roles > KestraAuditorRole
   - Check Trust Relationships tab
   - Ensure management account is trusted

4. **Check role ARN format**:
   ```bash
   # Should be: arn:aws:iam::ACCOUNT_ID:role/KestraAuditorRole
   echo "arn:aws:iam::${MEMBER_ACCOUNT_ID}:role/${AUDITOR_ROLE_NAME}"
   ```

### Problem: Cost Explorer data unavailable

**Symptoms**: "DataUnavailableException" from Cost Explorer API

**Causes**:
- Cost data takes 24-48 hours to appear
- Account was recently enabled for Cost Explorer
- Querying future dates

**Solution**: Wait 24-48 hours or query older date range.

### Problem: Rate limiting

**Symptoms**: "LimitExceededException" from AWS APIs

**Solution**: Add delays between API calls or reduce batch size:
```python
import time
time.sleep(1)  # 1 second delay between calls
```

---

## Kestra Issues

### Problem: Flows not appearing in UI

**Symptoms**: Uploaded flows don't show in Kestra UI

**Solutions**:

1. **Check flow YAML syntax**:
   ```bash
   # Validate YAML
   python -c "import yaml; yaml.safe_load(open('flows/finops-daily-ingest.yml'))"
   ```

2. **Check Kestra logs**:
   ```bash
   docker compose logs kestra | grep -i "flow\|error"
   ```

3. **Manually reload flows**:
   - Go to Kestra UI > Flows
   - Click "Refresh" or restart Kestra container

### Problem: Flow execution fails

**Symptoms**: Flow shows "FAILED" status

**Solutions**:

1. **View execution logs**:
   - Go to Kestra UI > Executions
   - Click on failed execution
   - Check each task's logs

2. **Check task-specific issues**:
   ```bash
   # For Python tasks, check pip packages
   docker compose exec kestra pip list | grep boto3
   ```

3. **Verify secrets are set**:
   - Go to Kestra UI > Secrets
   - Ensure AWS_ACCESS_KEY_ID, etc. are defined

### Problem: "No such file or directory" for read() function

**Symptoms**: Error like `PebbleException: /app/storage/main/cloudsentinel/finops/_files/scripts/fetch_aws_costs.py (No such file or directory)`

**Cause**: Kestra's `{{ read('scripts/...') }}` function reads from namespace storage, not from Docker volume mounts. Scripts must be copied to Kestra's internal storage.

**Solutions**:

1. **Run the sync script** (automatic on container restart):
   ```bash
   # From host machine
   ./scripts/sync-namespace-files.sh
   ```

2. **Or manually copy files inside container**:
   ```bash
   docker exec kestra sh -c 'mkdir -p /app/storage/main/cloudsentinel/finops/_files/scripts && cp /app/scripts/*.py /app/storage/main/cloudsentinel/finops/_files/scripts/'
   docker exec kestra sh -c 'mkdir -p /app/storage/main/cloudsentinel/finops/_files/prompts && cp /app/config/prompts/*.md /app/storage/main/cloudsentinel/finops/_files/prompts/'
   ```

3. **Or restart Kestra** (entrypoint syncs files automatically):
   ```bash
   docker compose restart kestra
   ```

**Note**: The `kestra-entrypoint.sh` script automatically syncs namespace files on container startup. If scripts are updated, restart Kestra or run the sync script manually.

---

## LiteLLM Issues

### Problem: Budget exceeded

**Symptoms**: HTTP 429 from LiteLLM, "budget exceeded" errors

**Solutions**:

1. **Check current spend**:
   ```bash
   curl http://localhost:4000/budget/info
   ```

2. **Reset budget** (if intended):
   - Edit `config/litellm-config.yaml`
   - Increase `max_budget` or reset `budget_duration`
   - Restart LiteLLM: `docker compose restart litellm`

3. **Use fallback report**: The generate_report.py script automatically generates a template-based report when AI is unavailable.

### Problem: Model not found

**Symptoms**: "Model not found" errors from LiteLLM

**Solutions**:

1. **Verify model alias**:
   ```bash
   cat config/litellm-config.yaml | grep model_name
   ```

2. **Check API keys**:
   ```bash
   # Ensure keys are set in .env
   grep -E "ANTHROPIC_API_KEY|OPENAI_API_KEY" .env
   ```

3. **Test model directly**:
   ```bash
   curl http://localhost:4000/chat/completions \
     -H "Content-Type: application/json" \
     -d '{"model": "cost-analyzer", "messages": [{"role": "user", "content": "Hello"}]}'
   ```

---

## Open WebUI Issues

### Problem: Reports not appearing

**Symptoms**: Published reports don't show in Open WebUI

**Solutions**:

1. **Check API endpoint**:
   ```bash
   curl http://localhost:3000/api/v1/documents
   ```

2. **Verify API key** (if configured):
   ```bash
   grep OPENWEBUI_API_KEY .env
   ```

3. **Check Open WebUI logs**:
   ```bash
   docker compose logs open-webui | grep -i error
   ```

---

## Script Issues

### Problem: Import errors

**Symptoms**: "ModuleNotFoundError" when running scripts

**Solution**: Install dependencies:
```bash
pip install boto3 psycopg2-binary requests
```

### Problem: Scripts hang

**Symptoms**: Script appears stuck, no output

**Causes**:
- Waiting for database connection
- Slow AWS API response
- Network timeout

**Solutions**:
1. Add verbose logging: Set `LOG_LEVEL=DEBUG`
2. Check network connectivity
3. Add timeout parameters

---

## Performance Issues

### Problem: Slow database queries

**Symptoms**: Queries take >5 seconds

**Solutions**:

1. **Check indexes exist**:
   ```bash
   docker exec kestra-postgres psql -U kestra -d finops_data -c "\di"
   ```

2. **Analyze query plan**:
   ```bash
   docker exec kestra-postgres psql -U kestra -d finops_data -c \
     "EXPLAIN ANALYZE SELECT * FROM cost_snapshots WHERE scan_date > '2024-01-01';"
   ```

3. **Vacuum database**:
   ```bash
   docker exec kestra-postgres psql -U kestra -d finops_data -c "VACUUM ANALYZE;"
   ```

---

## Getting Help

1. **Check logs first** - Most issues are visible in container logs
2. **Verify configuration** - .env variables, YAML syntax
3. **Test components independently** - Database, AWS, LiteLLM
4. **Consult documentation** - README.md, docs/audit-queries.md

### Log Collection for Support

```bash
# Collect all logs for debugging
mkdir -p debug_logs
docker compose logs > debug_logs/all_logs.txt
docker compose ps > debug_logs/container_status.txt
cat .env | grep -v KEY | grep -v SECRET > debug_logs/config_sanitized.txt
```
