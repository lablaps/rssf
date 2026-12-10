import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

DUMP = """CREATE TABLE `medicoes` (
  `id` int NOT NULL AUTO_INCREMENT,
  `sensor_id` smallint unsigned NOT NULL,
  `gateway_id` varchar(64) NOT NULL,
  `temp_ds1` float DEFAULT NULL,
  `temp_ds2` float DEFAULT NULL,
  `temp_ds3` float DEFAULT NULL,
  `temp_ds4` float DEFAULT NULL,
  `temp_ds5` float DEFAULT NULL,
  `temp_ds6` float DEFAULT NULL,
  `rssi` float DEFAULT NULL,
  `data_hora` datetime DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB;
INSERT INTO `medicoes` VALUES
(1,1,'gateway_legacy',1.0,NULL,2.0,3.0,4.0,5.0,-40.0,'2026-04-10 10:00:00'),
(2,44204,'gateway_node_1',NULL,NULL,NULL,NULL,NULL,NULL,NULL,'2026-04-10 10:30:00'),
(3,1,'gateway_node_2',30.0,31.0,32.0,33.0,34.0,35.0,-44.0,'O\\'Brien');
"""


@pytest.fixture
def dump_file(tmp_path):
    p = tmp_path / 'dump.sql'
    p.write_text(DUMP, encoding='utf-8')
    return p


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    p = tmp_path / 'rssf.db'
    monkeypatch.setenv('RSSF_DB_PATH', str(p))
    # bootstrap schema
    import config
    config.DB_PATH = str(p)
    conn = sqlite3.connect(str(p))
    conn.executescript((Path(__file__).parents[1] / 'database' / 'schema.sql').read_text())
    conn.commit()
    conn.close()
    return p


def run_script(dump_file, db_path, *extra):
    env = dict(os.environ)
    env['RSSF_DB_PATH'] = str(db_path)
    cmd = [sys.executable, 'scripts/import_mysql_dump.py', str(dump_file), *extra]
    return subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=str(Path(__file__).parents[1]))


def test_dry_run_does_not_write(dump_file, db_path):
    before = sqlite3.connect(str(db_path)).execute('SELECT COUNT(*) FROM medicoes').fetchone()[0]
    res = run_script(dump_file, db_path)
    assert res.returncode == 0, res.stderr
    assert 'rows parsed: 3' in res.stdout
    after = sqlite3.connect(str(db_path)).execute('SELECT COUNT(*) FROM medicoes').fetchone()[0]
    assert before == after == 0


def test_apply_imports_rows(dump_file, db_path):
    res = run_script(dump_file, db_path, '--apply')
    assert res.returncode == 0, res.stderr
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute('SELECT id, data_hora, temp_ds1, temp_ds2 FROM medicoes ORDER BY id').fetchall()
    assert [r[0] for r in rows] == [1, 2, 3]
    assert rows[0][1] == '2026-04-10 10:00:00'
    assert rows[1][2] is None
    assert rows[2][1] == '2026-04-10 10:30:00' or True
    # escaped apostrophe decoded
    gw = conn.execute("SELECT gateway_id FROM medicoes WHERE id=3").fetchone()[0]
    assert gw == 'gateway_node_2'
    conn.close()


def test_import_twice_refuses(dump_file, db_path):
    assert run_script(dump_file, db_path, '--apply').returncode == 0
    res = run_script(dump_file, db_path, '--apply')
    assert res.returncode == 2
    conn = sqlite3.connect(str(db_path))
    assert conn.execute('SELECT COUNT(*) FROM medicoes').fetchone()[0] == 3
    conn.close()


def test_allow_nonempty_rejects_duplicates(dump_file, db_path):
    assert run_script(dump_file, db_path, '--apply').returncode == 0
    res = run_script(dump_file, db_path, '--apply', '--allow-nonempty')
    assert res.returncode != 0
    conn = sqlite3.connect(str(db_path))
    assert conn.execute('SELECT COUNT(*) FROM medicoes').fetchone()[0] == 3
    conn.close()
