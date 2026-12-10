import os
import sys
import sqlite3
import tempfile
import pytest
from pathlib import Path


def _is_safe_reset_path(path: str) -> bool:
    p = os.path.abspath(path)
    tmp = os.path.abspath(tempfile.gettempdir())
    return p.startswith(tmp + os.sep) or 'test' in os.path.basename(p).lower()


_path = os.environ.get('RSSF_DB_PATH')
if _path and not _is_safe_reset_path(_path) and os.environ.get('RSSF_ALLOW_DB_RESET') != '1':
    print(
        f"pytest: refusing to reset non-test database at {_path}; "
        "set RSSF_ALLOW_DB_RESET=1 if this is intentional",
        file=sys.stderr,
    )
    raise SystemExit(2)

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