import os
import sqlite3
import tempfile
from pathlib import Path

_path = os.environ.get('RSSF_DB_PATH')
if not _path:
    fd, _path = tempfile.mkstemp(suffix='.db')
    os.close(fd)
    os.remove(_path)  # let SQLite create it fresh
else:
    parent = Path(_path).parent
    parent.mkdir(parents=True, exist_ok=True)
    if Path(_path).exists():
        Path(_path).unlink()  # tests own the schema; start clean
    for suffix in ('-wal', '-shm'):
        stray = Path(str(_path) + suffix)
        if stray.exists():
            stray.unlink()

os.environ['RSSF_DB_PATH'] = _path  # authoritative for config
os.environ.setdefault('RUN_SQLITE_INTEGRATION', '0')

import config  # noqa: E402

assert config.DB_PATH == _path, (config.DB_PATH, _path)

schema = (Path(__file__).parent / 'database' / 'schema.sql').read_text()
conn = sqlite3.connect(_path)
conn.executescript(schema)
conn.commit()
conn.close()