# RSSF Runbook

## Bootstrap database
```bash
python backend/database/init_db.py
```

## Start compose
```bash
docker compose -f compose.yml up -d
```

## Litestream restore
```bash
litestream restore -config /etc/litestream.yml /data/rssf.db
```

## Integrity check
```sql
PRAGMA integrity_check;
SELECT COUNT(*) FROM medicoes;
```

Note: create the Garage bucket and credentials before first start.