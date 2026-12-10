import os
import re
import sqlite3
import urllib.parse
from dotenv import load_dotenv

load_dotenv()

DEFAULT_GATEWAY_ID = os.getenv('DEFAULT_GATEWAY_ID', 'gateway_unknown')

DB_PATH = os.getenv('RSSF_DB_PATH', '/opt/uemaia/data/rssf/rssf.db')
BUSY_TIMEOUT_MS = int(os.getenv('RSSF_BUSY_TIMEOUT_MS', '5000'))


def connect(row_factory=None):
    """Open a SQLite connection shared by models and routes.

    Opens in read-write mode so a missing database file raises instead of
    silently creating an empty one (creation belongs to init_db.py).
    """
    uri = 'file:{}?mode=rw'.format(urllib.parse.quote(DB_PATH, safe='/'))
    conn = sqlite3.connect(uri, uri=True, timeout=BUSY_TIMEOUT_MS / 1000)
    # Fail fast with a clear error if the schema was never bootstrapped.
    try:
        conn.execute('SELECT 1 FROM medicoes LIMIT 1')
    except sqlite3.OperationalError as exc:
        if 'no such table' in str(exc):
            raise RuntimeError(
                f"Database schema missing at {DB_PATH}; run init_db.py first"
            ) from exc
        raise
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute(f'PRAGMA busy_timeout={BUSY_TIMEOUT_MS}')
    conn.execute('PRAGMA synchronous=NORMAL')
    if row_factory is not None:
        conn.row_factory = row_factory
    return conn

SERVER_HOST = '0.0.0.0'
SERVER_PORT = int(os.getenv('PORT', 5000))

# Preserve the deployed nodes' cadence. Lab thresholds are point-specific.
STATUS_ONLINE_MINUTES = int(os.getenv('STATUS_ONLINE_MINUTES', 60))
STATUS_OFFLINE_MINUTES = int(os.getenv('STATUS_OFFLINE_MINUTES', 180))
if not 0 < STATUS_ONLINE_MINUTES < STATUS_OFFLINE_MINUTES:
    raise ValueError('Status exige 0 < STATUS_ONLINE_MINUTES < STATUS_OFFLINE_MINUTES')

LAB_SENSOR_ID = os.getenv('LAB_SENSOR_ID', '').strip()
LAB_GATEWAY_ID = os.getenv('LAB_GATEWAY_ID', 'gateway_lab_01').strip()
LAB_ONLINE_MINUTES = int(os.getenv('LAB_ONLINE_MINUTES', 540))
LAB_OFFLINE_MINUTES = int(os.getenv('LAB_OFFLINE_MINUTES', 1440))


def parse_lab_sensor_ids(value):
    """LAB_SENSOR_ID aceita um ou mais senderAddress separados por virgula.

    Varios nos de laboratorio podem enviar pelo mesmo LAB_GATEWAY_ID (por
    exemplo, um no com buffer e outro sem, no teste comparativo). Cada par
    (sensor_id, gateway_id) continua sendo um ponto independente.
    """
    ids = []
    for part in (value or '').split(','):
        part = part.strip()
        if not part:
            continue
        if not part.isdecimal() or not 1 <= int(part) <= 65534:
            raise ValueError('LAB_SENSOR_ID deve conter IDs entre 1 e 65534, separados por virgula')
        ids.append(str(int(part)))
    return frozenset(ids)


def lab_sensor_ids():
    # Lido a cada chamada para que testes e recarga de configuracao vejam o valor atual.
    return parse_lab_sensor_ids(LAB_SENSOR_ID)


parse_lab_sensor_ids(LAB_SENSOR_ID)
if not 0 < LAB_ONLINE_MINUTES < LAB_OFFLINE_MINUTES:
    raise ValueError('Limites de status do laboratorio invalidos')
if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', LAB_GATEWAY_ID):
    raise ValueError('LAB_GATEWAY_ID invalido')