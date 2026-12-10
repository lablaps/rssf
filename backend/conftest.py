import os
import sqlite3
import tempfile

# Ensure a bootstrapped SQLite database exists before `app` is imported.
_fd, _path = tempfile.mkstemp(suffix='.db')
os.close(_fd)
os.remove(_path)
os.environ.setdefault('RSSF_DB_PATH', _path)
os.environ.setdefault('RUN_SQLITE_INTEGRATION', '0')

import config  # noqa: E402
from pathlib import Path
schema = (Path(__file__).parent / 'database' / 'schema.sql').read_text()
conn = sqlite3.connect(_path)
conn.executescript(schema)
conn.commit()
conn.close()