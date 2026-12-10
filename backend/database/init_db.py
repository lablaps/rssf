"""Bootstrap the RSSF SQLite database (idempotent)."""
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config

schema_path = Path(__file__).with_name('schema.sql')


def main():
    db_path = config.DB_PATH
    db_dir = os.path.dirname(db_path)
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    schema = schema_path.read_text(encoding='utf-8')
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(schema)
        conn.commit()
    finally:
        conn.close()
    print(f'Initialized {db_path}')


if __name__ == '__main__':
    main()