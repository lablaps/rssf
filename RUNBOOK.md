# RSSF Runbook

## Host preparation
```bash
sudo install -d -m 0750 -o 1000 -g 1000 /opt/uemaia/data/rssf
sudo install -m 0600 -o root -g root /dev/null /etc/portal-proplad/rssf.env
sudo install -m 0600 -o root -g root /dev/null /etc/portal-proplad/litestream.env
sudo install -m 0644 -o root -g root litestream.yml.example /etc/litestream.yml
```
`rssf.env` must contain `RSSF_DB_PATH` (already forced in compose) plus `LAB_SENSOR_ID`, `LAB_GATEWAY_ID`, `STATUS_*`.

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