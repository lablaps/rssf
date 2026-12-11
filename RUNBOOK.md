# RSSF Runbook

## Host preparation
```bash
sudo install -d -m 0750 -o 1000 -g 1000 /opt/uemaia/data/rssf
sudo install -m 0600 -o root -g root /dev/null /etc/portal-proplad/rssf.env
sudo install -m 0600 -o root -g root /dev/null /etc/portal-proplad/litestream.env
sudo install -m 0644 -o root -g root litestream.yml.example /etc/litestream.yml
```
`rssf.env` must contain `RSSF_DB_PATH` (already forced in compose) plus `LAB_SENSOR_ID`, `LAB_GATEWAY_ID`, `STATUS_*`.

`litestream.env` must define `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` (Litestream 0.5 reads these for a custom S3 endpoint), bucket `rssf-backup`, prefix `prod`.

## Bootstrap database
Run inside the container so the file is owned by 1000:1000:
```bash
docker compose -f compose.yml run --rm rssf python database/init_db.py
```
Fallback if run on the host: `sudo chown 1000:1000 /opt/uemaia/data/rssf/rssf.db*`.

Before `up`: `test -s /opt/uemaia/data/rssf/rssf.db || docker compose run --rm rssf python database/init_db.py`.

## Start compose
```bash
docker compose -f compose.yml up -d
```

## Restore (container-side)
Stop `rssf` and `litestream` before restore. `--no-deps` is required so compose does not start `rssf` (which depends on) before the restore runs:
```bash
docker compose -f compose.yml stop rssf
docker compose -f compose.yml run --rm --no-deps litestream restore -config /etc/litestream.yml /data/rssf.db
docker compose -f compose.yml start rssf
```

## Import from MySQL dump
Use the tested importer:
```bash
python scripts/import_mysql_dump.py "/path/to/dump.sql"          # dry-run
python scripts/import_mysql_dump.py "/path/to/dump.sql" --apply  # import
```
Stop `rssf` and `litestream` first. The script parses only `INSERT INTO \`medicoes\``, preserves explicit ids and `data_hora` verbatim, and verifies counts/min/max. `sqlite_sequence` advances automatically after importing explicit ids (e.g. inserting 3/500/900 → next id 901), so no sequence reset is needed.
Do not import `medicoes_backup_horarios_20261106`; its rows are either already corrected in `medicoes` or no longer exist.
Imported rows with NULL `data_hora` are kept in the table but not served by the time-series endpoints; reconcile `SELECT COUNT(*) FROM medicoes` vs `SELECT COUNT(*) FROM medicoes WHERE data_hora IS NOT NULL` after an import and decide whether to backfill or discard them.

## Verify replication
`litestream status` is local-only and does not prove replication (it prints `ok` even with wrong Garage credentials).

1. Log-based (must be empty):
```bash
docker compose -f compose.yml logs --since 30m litestream | grep -iE 'error|denied|forbidden|no such bucket'
```
2. Authoritative, at the replica:
```bash
ssh srv2 'sudo docker exec uemaia-garage /garage bucket info rssf-backup'
```
`Objects` and `Size` must be non-zero and growing between two checks.
3. Local generation sanity:
```bash
docker compose -f compose.yml run --rm --no-deps litestream ltx /data/rssf.db | tail -3
```
shows the newest LTX timestamp.

## Traefik route
The route is provisioned in the devops repo (branch `feat/thermoasfalto-route`) for `rssf-api.lapslab.com.br` pointing to `http://uemaia-rssf:5000`, with `secure-headers` + rate limit. No Traefik labels are needed in this compose. The ESP32 receivers must be reflashed with `https://rssf-api.lapslab.com.br` once the host resolves. The frontend lives at `rssf.lapslab.com.br` on Vercel and talks to this API via `VITE_API_BASE_URL`.

## Limites conhecidos
- Rate limit no edge (Traefik): **20 req/s por IP**.
- `POST /api/salvar_dados` continua **sem autenticação**; a proteção contra payload abusivo é só o `MAX_CONTENT_LENGTH` de 64 KB da API. Fechar isso depende do reflash do firmware, que deve enviar um token.
- Não adicione `read_only: true` nos serviços: o gunicorn precisa escrever em `/tmp` (hoje montado como tmpfs de 32 MB).

## Integrity check
```sql
PRAGMA integrity_check;
SELECT COUNT(*) FROM medicoes;
```

Note: create the Garage bucket and credentials before first start.