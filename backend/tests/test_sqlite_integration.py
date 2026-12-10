"""Run against a disposable SQLite database with explicit opt-in."""
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from app import app
import config
from models.medicao import MedicaoModel


@unittest.skipUnless(os.getenv('RUN_SQLITE_INTEGRATION') == '1', 'Disposable SQLite not configured')
class SQLiteIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._original_db_path = config.DB_PATH
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmpdir.name, 'rssf_test.db')
        config.DB_PATH = cls.db_path
        os.environ['RSSF_DB_PATH'] = cls.db_path
        schema = (Path(__file__).parents[1] / 'database/schema.sql').read_text(encoding='utf-8')
        conn = sqlite3.connect(cls.db_path)
        conn.executescript(schema)
        conn.commit()
        conn.close()
        cls.conn = sqlite3.connect(cls.db_path)
        cls.conn.row_factory = sqlite3.Row

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.tmpdir.cleanup()
        config.DB_PATH = cls._original_db_path

    def setUp(self):
        self.conn.execute('DELETE FROM medicoes')
        self.conn.commit()
        self.client = app.test_client()

    def test_single_and_batch_cross_midnight(self):
        with patch('config.LAB_SENSOR_ID', '12345'), patch('config.LAB_GATEWAY_ID', 'gateway_lab_01'):
            legacy = self.client.post('/api/salvar_dados', json={'senderAddress': 1, 'temp_ds1': 25})
            self.assertEqual(legacy.status_code, 201)
            batch = {'senderAddress': 12345, 'gateway_id': 'gateway_lab_01', 'rssi': -80,
                     'medicoes': [dict(idade_min=age, **{f'temp_ds{i}': -55 for i in range(1, 7)})
                                  for age in (30, 0)]}
            self.assertEqual(self.client.post('/api/salvar_dados', json=batch).status_code, 201)
            snapshot = self.client.get('/api/dashboard').get_json()
            self.assertEqual(len(snapshot['readings']), 2)
            lab = next(row for row in snapshot['readings'] if row['sensor_id'] == 12345)
            self.assertIsNone(lab['temp_ds1'])
            self.assertTrue(lab['data_hora'].endswith('Z'))
            self.assertEqual(lab['profile']['mode'], 'laboratory')
            self.assertEqual({row['status'] for row in snapshot['statuses']}, {'online'})
            history = MedicaoModel.get_history_summary('12345', 'gateway_lab_01')
            self.assertEqual(history['total'], 2)
            times = [datetime.fromisoformat(row['data_hora'].replace('Z', '+00:00')) for row in history['readings']]
            self.assertEqual(times[1] - times[0], timedelta(minutes=30))
            stats = MedicaoModel.get_estatisticas_por_sensor(sensor_id='1', gateway_id='gateway_node_1')
            self.assertEqual(stats[0]['avg'], 25)
            self.assertEqual(stats[0]['count'], 1)

    def test_large_history_bounded(self):
        start = datetime(2026, 1, 1)
        rows = [(start + timedelta(minutes=i), 'gateway_node_1', 1, float(i % 50)) for i in range(2500)]
        rows.append((start, 'other_gateway', 1, 999))
        self.conn.executemany('INSERT INTO medicoes (data_hora,gateway_id,sensor_id,temp_ds1) VALUES (?,?,?,?)', rows)
        self.conn.commit()
        history = MedicaoModel.get_history_summary('1', 'gateway_node_1')
        self.assertEqual(history['total'], 2500)
        self.assertLessEqual(len(history['readings']), 1000)
        self.assertEqual(sum(row['sample_count'] for row in history['readings']), 2500)
        self.assertTrue(history['aggregated'])
        stats = MedicaoModel.get_estatisticas_por_sensor(sensor_id='1', gateway_id='gateway_node_1')[0]
        self.assertEqual(stats['count'], 1500)
        self.assertEqual(stats['avg'], 34.5)
        self.assertEqual(stats['max'], 49)
        filtered = MedicaoModel.get_history_summary('1', 'gateway_node_1', start, start + timedelta(minutes=9))
        self.assertEqual(filtered['total'], 10)

    def test_featured_days(self):
        rows = [
            ('2026-04-10 23:59:59', 'gateway_legacy', 1, 40),
            ('2026-04-10 23:29:59', 'gateway_node_1', 1, 42),
            ('2026-04-10 22:59:59', 'gateway_node_1', 1, -127),
            ('2026-04-10 22:29:59', 'gateway_node_1', 1, 85),
            ('2026-04-10 21:59:59', 'other_gateway', 1, 43),
            ('2026-04-10 21:29:59', 'gateway_legacy', 44204, 45),
            ('2026-04-11 00:00:00', 'gateway_node_1', 1, 41),
            ('2026-04-12 09:00:00', 'gateway_node_1', 1, 41),
            ('2026-04-12 09:30:00', 'gateway_node_1', 1, 42),
            ('2026-04-12 10:00:00', 'gateway_node_1', 1, 43),
        ]
        self.conn.executemany(
            'INSERT INTO medicoes (data_hora,gateway_id,sensor_id,temp_ds1) VALUES (?,?,?,?)', rows)
        self.conn.commit()
        response = self.client.get('/api/medicoes/cenarios?sensor_id=1&gateway_id=gateway_node_1')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), [
            {'day': '2026-04-12', 'count': 3}, {'day': '2026-04-10', 'count': 2}])

    def test_null_data_hora_excluded(self):
        self.conn.execute("INSERT INTO medicoes (id,data_hora,gateway_id,sensor_id,temp_ds1) VALUES (10,'2026-04-10 10:00:00','gateway_node_1',1,10)")
        self.conn.execute("INSERT INTO medicoes (id,data_hora,gateway_id,sensor_id,temp_ds1) VALUES (11,'2026-04-10 10:30:00','gateway_node_1',1,20)")
        self.conn.execute("INSERT INTO medicoes (id,data_hora,gateway_id,sensor_id,temp_ds1) VALUES (12,NULL,'gateway_node_1',1,30)")
        self.conn.commit()
        # /api/medicoes/<sensor_id>
        r = self.client.get('/api/medicoes/1?gateway_id=gateway_node_1')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()), 2)
        # period filter
        r = self.client.get('/api/medicoes?inicio=2026-04-10T13:00:00Z&fim=2026-04-10T14:00:00Z&sensor_id=1&gateway_id=gateway_node_1')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()), 2)
        # historico
        r = self.client.get('/api/medicoes/historico?sensor_id=1&gateway_id=gateway_node_1')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['total'], 2)
        # csv
        r = self.client.get('/api/medicoes/csv?sensor_id=1&gateway_id=gateway_node_1')
        self.assertEqual(r.status_code, 200)
        lines = r.get_data(as_text=True).splitlines()
        self.assertEqual(len(lines), 3)  # header + 2 rows
        # dashboard
        r = self.client.get('/api/dashboard')
        self.assertEqual(r.status_code, 200)

    def test_featured_periods_shape(self):
        import re
        rows = [
            ('2026-04-10 23:59:59', 'gateway_node_1', 1, 40),
            ('2026-04-10 23:29:59', 'gateway_node_1', 1, 42),
            ('2026-04-11 00:00:00', 'gateway_node_1', 1, 41),
            ('2026-04-12 09:00:00', 'gateway_node_1', 1, 41),
            ('2026-04-12 09:30:00', 'gateway_node_1', 1, 42),
            ('2026-04-12 10:00:00', 'gateway_node_1', 1, 43),
        ]
        self.conn.executemany('INSERT INTO medicoes (data_hora,gateway_id,sensor_id,temp_ds1) VALUES (?,?,?,?)', rows)
        self.conn.commit()
        r = self.client.get('/api/medicoes/cenarios?sensor_id=1&gateway_id=gateway_node_1&janela=continua')
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertTrue(isinstance(data, list))
        for period in data:
            self.assertRegex(period['de'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$')
            self.assertRegex(period['ate'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$')

    def test_csv_export_ordering(self):
        rows = [(i, datetime(2026, 4, 10, 12, 0), 85, -127, 30.125, None, 32, 33, -44) for i in range(1, 5)]
        self.conn.executemany('INSERT INTO medicoes (id,data_hora,temp_ds1,temp_ds2,temp_ds3,temp_ds4,temp_ds5,temp_ds6,rssi,sensor_id,gateway_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                              [(r[0], r[1].strftime('%Y-%m-%d %H:%M:%S'), r[2], r[3], r[4], r[5], r[6], r[7], r[8], 1, 'gateway_node_1') for r in rows])
        self.conn.commit()
        resp = self.client.get('/api/medicoes/csv?sensor_id=1&gateway_id=gateway_node_1')
        self.assertEqual(resp.status_code, 200)
        text = resp.get_data(as_text=True)
        self.assertTrue(text.startswith('\ufeffID;Data/Hora;'))
        lines = text.splitlines()
        self.assertEqual(len(lines), 5)
        self.assertEqual(lines[0], '\ufeffID;Data/Hora;DS1;DS2;DS3;DS4;DS5;DS6;RSSI')
        self.assertEqual(lines[1].split(';')[0], '1')
        self.assertEqual(lines[-1].split(';')[0], '4')


if __name__ == '__main__':
    unittest.main()