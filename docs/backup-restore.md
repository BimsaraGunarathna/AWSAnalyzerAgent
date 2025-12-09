# CloudSentinel Backup & Restore Guide

T040 [Phase 8] Implementation - Operational documentation for PostgreSQL data management.

## Overview

CloudSentinel stores all FinOps data in PostgreSQL. This guide covers backup, restore, and disaster recovery procedures.

---

## Volume Locations

### Docker Volumes

| Volume | Purpose | Container |
|--------|---------|-----------|
| `kestra_db_data` | PostgreSQL data (Kestra + FinOps) | kestra-postgres |
| `kestra_storage` | Kestra flow storage | kestra |
| `openwebui_data` | Open WebUI data | open-webui |

### Find Volume Paths

```bash
# List all CloudSentinel volumes
docker volume ls | grep -E "(kestra|openwebui)"

# Inspect volume location on disk
docker volume inspect kestra_db_data --format '{{ .Mountpoint }}'
```

---

## Database Backup

### Quick Backup (SQL Dump)

```bash
# Backup finops_data database
docker exec kestra-postgres pg_dump -U kestra finops_data > backup_finops_$(date +%Y%m%d).sql

# Backup with compression
docker exec kestra-postgres pg_dump -U kestra finops_data | gzip > backup_finops_$(date +%Y%m%d).sql.gz

# Backup all databases (including Kestra internal)
docker exec kestra-postgres pg_dumpall -U kestra > backup_all_$(date +%Y%m%d).sql
```

### Scheduled Backup (Cron)

Add to crontab for daily backups at 3 AM:

```bash
# Edit crontab
crontab -e

# Add this line (backup at 3 AM daily, keep 7 days)
0 3 * * * docker exec kestra-postgres pg_dump -U kestra finops_data | gzip > /backup/finops_$(date +\%Y\%m\%d).sql.gz && find /backup -name "finops_*.sql.gz" -mtime +7 -delete
```

### Backup Verification

```bash
# Check backup file integrity
gunzip -t backup_finops_20240115.sql.gz && echo "Backup OK"

# List tables in backup
zcat backup_finops_20240115.sql.gz | grep "CREATE TABLE" | head -10
```

---

## Database Restore

### Full Restore

```bash
# Stop application containers first
docker compose stop kestra litellm open-webui

# Restore from SQL dump
cat backup_finops_20240115.sql | docker exec -i kestra-postgres psql -U kestra -d finops_data

# Restore from compressed backup
zcat backup_finops_20240115.sql.gz | docker exec -i kestra-postgres psql -U kestra -d finops_data

# Restart services
docker compose start kestra litellm open-webui
```

### Restore to Fresh Database

```bash
# Drop and recreate database (DESTRUCTIVE!)
docker exec -i kestra-postgres psql -U kestra -c "DROP DATABASE IF EXISTS finops_data;"
docker exec -i kestra-postgres psql -U kestra -c "CREATE DATABASE finops_data;"

# Restore
cat backup_finops_20240115.sql | docker exec -i kestra-postgres psql -U kestra -d finops_data
```

### Point-in-Time Restore (Selective)

```bash
# Restore only specific tables
# 1. Extract table from backup
zcat backup_finops_20240115.sql.gz | grep -A 1000 "COPY cost_snapshots" | head -n 1000 > cost_snapshots_data.sql

# 2. Restore just that table (after truncating)
docker exec -i kestra-postgres psql -U kestra -d finops_data -c "TRUNCATE cost_snapshots CASCADE;"
cat cost_snapshots_data.sql | docker exec -i kestra-postgres psql -U kestra -d finops_data
```

---

## Volume Backup (Full Disk Backup)

For disaster recovery, back up the entire Docker volume.

### Backup Volume to Tar

```bash
# Stop containers to ensure data consistency
docker compose down

# Backup PostgreSQL volume
docker run --rm \
  -v kestra_db_data:/source:ro \
  -v $(pwd)/backups:/backup \
  alpine tar czf /backup/kestra_db_data_$(date +%Y%m%d).tar.gz -C /source .

# Backup all volumes
for vol in kestra_db_data kestra_storage openwebui_data; do
  docker run --rm \
    -v ${vol}:/source:ro \
    -v $(pwd)/backups:/backup \
    alpine tar czf /backup/${vol}_$(date +%Y%m%d).tar.gz -C /source .
done

# Restart containers
docker compose up -d
```

### Restore Volume from Tar

```bash
# Stop containers
docker compose down

# Remove existing volume (DESTRUCTIVE!)
docker volume rm kestra_db_data

# Create new volume
docker volume create kestra_db_data

# Restore from tar
docker run --rm \
  -v kestra_db_data:/target \
  -v $(pwd)/backups:/backup:ro \
  alpine sh -c "cd /target && tar xzf /backup/kestra_db_data_20240115.tar.gz"

# Restart containers
docker compose up -d
```

---

## Remote Backup (S3/Cloud)

### Push to S3

```bash
# Install AWS CLI if needed
# pip install awscli

# Backup and upload to S3
docker exec kestra-postgres pg_dump -U kestra finops_data | gzip | \
  aws s3 cp - s3://your-backup-bucket/cloudsentinel/finops_$(date +%Y%m%d).sql.gz

# With lifecycle policy - keep 30 days
aws s3api put-bucket-lifecycle-configuration \
  --bucket your-backup-bucket \
  --lifecycle-configuration '{
    "Rules": [{
      "ID": "CloudSentinel-30day-retention",
      "Filter": {"Prefix": "cloudsentinel/"},
      "Status": "Enabled",
      "Expiration": {"Days": 30}
    }]
  }'
```

### Restore from S3

```bash
aws s3 cp s3://your-backup-bucket/cloudsentinel/finops_20240115.sql.gz - | \
  gunzip | docker exec -i kestra-postgres psql -U kestra -d finops_data
```

---

## Disaster Recovery Checklist

### Complete System Failure

1. **Provision new host** with Docker installed
2. **Clone repository**: `git clone <repo-url>`
3. **Restore volumes** from latest backup
4. **Update .env** with credentials
5. **Start services**: `docker compose up -d`
6. **Verify data**: Query database to confirm restoration
7. **Test flows**: Run manual flow trigger in Kestra UI

### Database Corruption

1. **Stop services**: `docker compose down`
2. **Delete corrupted volume**: `docker volume rm kestra_db_data`
3. **Recreate volume**: `docker volume create kestra_db_data`
4. **Initialize schema**: Schema auto-creates on container start
5. **Restore data**: From latest backup
6. **Start services**: `docker compose up -d`

---

## Backup Best Practices

1. **Test restores regularly** - A backup is only good if you can restore it
2. **Keep multiple backup generations** - At least 7 daily backups
3. **Store backups off-site** - Use S3, GCS, or another cloud provider
4. **Encrypt sensitive backups** - Use GPG or cloud-native encryption
5. **Document backup schedule** - Ensure team knows when backups run
6. **Monitor backup jobs** - Alert on failures

---

## Quick Reference

| Action | Command |
|--------|---------|
| Backup finops_data | `docker exec kestra-postgres pg_dump -U kestra finops_data > backup.sql` |
| Restore finops_data | `cat backup.sql \| docker exec -i kestra-postgres psql -U kestra -d finops_data` |
| Check database size | `docker exec kestra-postgres psql -U kestra -d finops_data -c "SELECT pg_size_pretty(pg_database_size('finops_data'));"` |
| List tables | `docker exec kestra-postgres psql -U kestra -d finops_data -c "\dt"` |
| Row counts | `docker exec kestra-postgres psql -U kestra -d finops_data -c "SELECT 'cost_snapshots', COUNT(*) FROM cost_snapshots UNION SELECT 'waste_metrics', COUNT(*) FROM waste_metrics;"` |
