# models/medicao.py
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import config
from identity import canonical_gateway_id, gateway_query_values
from featured_periods import featured_periods
from monitoring import database_iso_utc, database_datetime, point_profile

SAO_LUIS = ZoneInfo('America/Fortaleza')


def _sl_now():
    return datetime.now(SAO_LUIS).replace(tzinfo=None)


def _sl_now_str():
    return _sl_now().strftime('%Y-%m-%d %H:%M:%S')


class MedicaoModel:
    SENSOR_COLUMNS = ('ds1', 'ds2', 'ds3', 'ds4', 'ds5', 'ds6')

    @staticmethod
    def _connected(conn):
        return conn is not None

    @staticmethod
    def salvar(data, gateway_id):
        now_str = _sl_now_str()
        values = (
            now_str,
            gateway_id,
            data.get('senderAddress'),
            data.get('temp_ds1'), data.get('temp_ds2'),
            data.get('temp_ds3'), data.get('temp_ds4'),
            data.get('temp_ds5'), data.get('temp_ds6'),
            data.get('rssi')
        )

        conn = None
        cursor = None
        try:
            conn = config.connect()
            cursor = conn.cursor()

            sql = """INSERT INTO medicoes
                     (data_hora, gateway_id, sensor_id, temp_ds1, temp_ds2, temp_ds3, temp_ds4, temp_ds5, temp_ds6, rssi)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""

            cursor.execute(sql, values)
            conn.commit()
            return True
        except Exception as e:
            if MedicaoModel._connected(conn):
                conn.rollback()
            raise e
        finally:
            if MedicaoModel._connected(conn):
                if cursor:
                    cursor.close()
                conn.close()

    @staticmethod
    def salvar_lote(data, gateway_id):
        received_at = _sl_now()
        conn = None
        cursor = None
        try:
            conn = config.connect()
            cursor = conn.cursor()
            values = [
                ((received_at - timedelta(minutes=reading['idade_min'])).strftime('%Y-%m-%d %H:%M:%S'),
                 gateway_id, data['senderAddress'],
                 *(reading[f'temp_ds{i}'] for i in range(1, 7)), data.get('rssi'))
                for reading in data['medicoes']
            ]
            cursor.executemany(
                """INSERT INTO medicoes
                   (data_hora, gateway_id, sensor_id, temp_ds1, temp_ds2,
                    temp_ds3, temp_ds4, temp_ds5, temp_ds6, rssi)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                values,
            )
            conn.commit()
            return True
        except Exception:
            if MedicaoModel._connected(conn):
                conn.rollback()
            raise
        finally:
            if MedicaoModel._connected(conn):
                if cursor:
                    cursor.close()
                conn.close()

    @staticmethod
    def _to_dict(row):
        created_at_str = database_iso_utc(row[1])
        profile = point_profile(row[3], canonical_gateway_id(row[3], row[2]))
        temperatures = (None, None, None, None, None, None) if not profile['has_sensors'] else row[4:10]

        return {
            "id": row[0],
            "data_hora": created_at_str,
            "gateway_id": canonical_gateway_id(row[3], row[2]),
            "sensor_id": row[3],
            "temp_ds1": temperatures[0],
            "temp_ds2": temperatures[1],
            "temp_ds3": temperatures[2],
            "temp_ds4": temperatures[3],
            "temp_ds5": temperatures[4],
            "temp_ds6": temperatures[5],
            "rssi": row[10],
            "profile": profile,
        }

    @staticmethod
    def get_por_sensor(sensor_id, limite=100, gateway_id=None):
        conn = None
        cursor = None
        try:
            conn = config.connect()
            cursor = conn.cursor()

            sql = "SELECT id, data_hora, gateway_id, sensor_id, temp_ds1, temp_ds2, temp_ds3, temp_ds4, temp_ds5, temp_ds6, rssi FROM medicoes WHERE sensor_id = ? AND data_hora IS NOT NULL"
            params = [sensor_id]

            gateway_values = gateway_query_values(sensor_id, gateway_id)
            if gateway_values:
                placeholders = ", ".join(["?"] * len(gateway_values))
                sql += f" AND gateway_id IN ({placeholders})"
                params.extend(gateway_values)

            sql += " ORDER BY data_hora DESC LIMIT ?"
            params.append(int(limite))

            cursor.execute(sql, tuple(params))
            rows = cursor.fetchall()
            return [MedicaoModel._to_dict(row) for row in rows]
        except Exception as e:
            raise e
        finally:
            if MedicaoModel._connected(conn):
                if cursor: cursor.close()
                conn.close()

    @staticmethod
    def get_por_periodo(inicio, fim, sensor_id=None, gateway_id=None):
        conn = None
        cursor = None
        try:
            conn = config.connect()
            cursor = conn.cursor()
            sql = "SELECT id, data_hora, gateway_id, sensor_id, temp_ds1, temp_ds2, temp_ds3, temp_ds4, temp_ds5, temp_ds6, rssi FROM medicoes WHERE data_hora BETWEEN ? AND ? AND data_hora IS NOT NULL"
            params = [inicio, fim]

            if sensor_id:
                sql += " AND sensor_id = ?"
                params.append(sensor_id)
            gateway_values = gateway_query_values(sensor_id, gateway_id)
            if gateway_values:
                placeholders = ", ".join(["?"] * len(gateway_values))
                sql += f" AND gateway_id IN ({placeholders})"
                params.extend(gateway_values)

            sql += " ORDER BY data_hora DESC"
            cursor.execute(sql, tuple(params))
            rows = cursor.fetchall()
            return [MedicaoModel._to_dict(row) for row in rows]
        except Exception as e:
            raise e
        finally:
            if MedicaoModel._connected(conn):
                if cursor: cursor.close()
                conn.close()

    @staticmethod
    def get_recentes(sensor_id=None, gateway_id=None):
        conn = None
        cursor = None
        try:
            conn = config.connect()
            cursor = conn.cursor()

            sql = """
                SELECT m1.id, m1.data_hora, m1.gateway_id, m1.sensor_id,
                       m1.temp_ds1, m1.temp_ds2, m1.temp_ds3,
                       m1.temp_ds4, m1.temp_ds5, m1.temp_ds6, m1.rssi
                FROM medicoes m1
                INNER JOIN (
                    SELECT gateway_id, sensor_id, MAX(data_hora) AS ultima_data_hora
                    FROM medicoes
                    WHERE 1 = 1 AND data_hora IS NOT NULL
            """
            params = []
            if sensor_id:
                sql += " AND sensor_id = ?"
                params.append(sensor_id)
            gateway_values = gateway_query_values(sensor_id, gateway_id)
            if gateway_values:
                placeholders = ", ".join(["?"] * len(gateway_values))
                sql += f" AND gateway_id IN ({placeholders})"
                params.extend(gateway_values)

            sql += """
                    GROUP BY sensor_id, gateway_id
                ) AS ultimas
                  ON ultimas.gateway_id = m1.gateway_id
                 AND ultimas.sensor_id = m1.sensor_id
                 AND ultimas.ultima_data_hora = m1.data_hora
                WHERE m1.id = (
                    SELECT MAX(m3.id)
                    FROM medicoes m3
                    WHERE m3.gateway_id = m1.gateway_id
                      AND m3.sensor_id = m1.sensor_id
                      AND m3.data_hora = m1.data_hora
                )
                ORDER BY m1.sensor_id, m1.gateway_id
            """

            cursor.execute(sql, tuple(params))
            rows = cursor.fetchall()
            latest_by_point = {}
            for row in rows:
                item = MedicaoModel._to_dict(row)
                key = (item['gateway_id'], str(item['sensor_id']))
                current = latest_by_point.get(key)
                if current is None or (item['data_hora'], item['id']) > (current['data_hora'], current['id']):
                    latest_by_point[key] = item
            return list(latest_by_point.values())
        except Exception as e:
            raise e
        finally:
            if MedicaoModel._connected(conn):
                if cursor: cursor.close()
                conn.close()

    @staticmethod
    def valid_temp_expr(sensor):
        column = f"temp_{sensor}"
        return (
            f"CASE WHEN {column} IS NOT NULL AND {column} <> -127 "
            f"AND NOT (sensor_id = 1 AND ({column} < 20 OR {column} = 85)) THEN {column} END"
        )

    @staticmethod
    def get_featured_periods(sensor_id, gateway_id):
        gateways = gateway_query_values(sensor_id, gateway_id)
        placeholders = ', '.join(['?'] * len(gateways))
        channels = [f'({MedicaoModel.valid_temp_expr(c)} IS NOT NULL)' for c in MedicaoModel.SENSOR_COLUMNS]
        sql = f"""
            SELECT MIN(data_hora), MAX(data_hora), COUNT(*),
                   {' + '.join("MAX(CASE WHEN " + c + " THEN 1 ELSE 0 END)" for c in channels)}
            FROM medicoes
            WHERE sensor_id = ? AND gateway_id IN ({placeholders})
              AND data_hora IS NOT NULL AND ({' OR '.join(channels)})
            GROUP BY date(data_hora), CAST(strftime('%H', data_hora) AS INTEGER), (CAST(strftime('%M', data_hora) AS INTEGER) / 30)
            ORDER BY MIN(data_hora)
        """
        conn = None
        cursor = None
        try:
            conn = config.connect()
            cursor = conn.cursor()
            cursor.execute(sql, (sensor_id, *gateways))
            minimum_hours = 36 if str(sensor_id) == '44204' and gateway_id == 'gateway_node_2' else 48
            raw = cursor.fetchall()
            rows = []
            for r in raw:
                start = database_datetime(r[0])
                end = database_datetime(r[1])
                if start is not None and getattr(start, 'tzinfo', None) is not None:
                    start = start.replace(tzinfo=None)
                if end is not None and getattr(end, 'tzinfo', None) is not None:
                    end = end.replace(tzinfo=None)
                rows.append((start, end, r[2], r[3]))
            return featured_periods(rows, minimum_hours)
        finally:
            if MedicaoModel._connected(conn):
                if cursor: cursor.close()
                conn.close()

    @staticmethod
    def get_featured_days(sensor_id, gateway_id):
        gateways = gateway_query_values(sensor_id, gateway_id)
        placeholders = ', '.join(['?'] * len(gateways))
        valid = ' OR '.join(f'({MedicaoModel.valid_temp_expr(channel)}) IS NOT NULL'
                            for channel in MedicaoModel.SENSOR_COLUMNS)
        sql = f"""
            SELECT date(data_hora) AS day, COUNT(*) AS total
            FROM medicoes
            WHERE sensor_id = ? AND gateway_id IN ({placeholders})
              AND data_hora IS NOT NULL AND ({valid})
            GROUP BY date(data_hora)
            HAVING COUNT(DISTINCT data_hora) >= 2
            ORDER BY total DESC, day DESC
            LIMIT 4
        """
        conn = None
        cursor = None
        try:
            conn = config.connect()
            cursor = conn.cursor()
            cursor.execute(sql, (sensor_id, *gateways))
            return [{'day': str(day), 'count': total} for day, total in cursor.fetchall()]
        finally:
            if MedicaoModel._connected(conn):
                if cursor: cursor.close()
                conn.close()

    @staticmethod
    def get_estatisticas_por_sensor(inicio=None, fim=None, sensor_id=None, gateway_id=None):
        conn = None
        cursor = None
        try:
            conn = config.connect(row_factory=sqlite3.Row)
            cursor = conn.cursor()

            aggregate_sql = ", ".join(
                [
                    f"AVG({MedicaoModel.valid_temp_expr(sensor)}) AS avg_{sensor}, "
                    f"MAX({MedicaoModel.valid_temp_expr(sensor)}) AS max_{sensor}, "
                    f"MIN({MedicaoModel.valid_temp_expr(sensor)}) AS min_{sensor}, "
                    f"COUNT({MedicaoModel.valid_temp_expr(sensor)}) AS count_{sensor}"
                    for sensor in MedicaoModel.SENSOR_COLUMNS
                ]
            )

            sql = f"SELECT {aggregate_sql} FROM medicoes"
            params = []

            conditions = []
            if inicio and fim:
                conditions.append("data_hora BETWEEN ? AND ?")
                params.extend([inicio, fim])
            if sensor_id:
                conditions.append("sensor_id = ?")
                params.append(sensor_id)
            gateway_values = gateway_query_values(sensor_id, gateway_id)
            if gateway_values:
                placeholders = ", ".join(["?"] * len(gateway_values))
                conditions.append(f"gateway_id IN ({placeholders})")
                params.extend(gateway_values)
            conditions.append("data_hora IS NOT NULL")
            if conditions:
                sql += " WHERE " + " AND ".join(conditions)

            cursor.execute(sql, tuple(params))
            row = cursor.fetchone()
            row = dict(row) if row is not None else {}

            return [
                {
                    "sensor_id": sensor,
                    "avg": row.get(f"avg_{sensor}"),
                    "max": row.get(f"max_{sensor}"),
                    "min": row.get(f"min_{sensor}"),
                    "count": row.get(f"count_{sensor}", 0) or 0,
                }
                for sensor in MedicaoModel.SENSOR_COLUMNS
            ]
        except Exception as e:
            raise e
        finally:
            if MedicaoModel._connected(conn):
                if cursor:
                    cursor.close()
                conn.close()

    @staticmethod
    def get_history_summary(sensor_id, gateway_id, inicio=None, fim=None):
        """Bound chart payloads to 1000 time buckets; stats use the full dataset."""
        conn = cursor = None
        try:
            conn = config.connect(row_factory=sqlite3.Row)
            cursor = conn.cursor()
            gateways = gateway_query_values(sensor_id, gateway_id)
            placeholders = ', '.join(['?'] * len(gateways))
            where = f'sensor_id = ? AND gateway_id IN ({placeholders}) AND data_hora IS NOT NULL'
            params = [sensor_id, *gateways]
            if inicio and fim:
                where += ' AND data_hora BETWEEN ? AND ?'
                params.extend([inicio, fim])
            cursor.execute(f'SELECT MIN(CAST(strftime(\'%s\', data_hora) AS INTEGER)) AS first_ts, '
                           f'MAX(CAST(strftime(\'%s\', data_hora) AS INTEGER)) AS last_ts, COUNT(*) AS total '
                           f'FROM medicoes WHERE {where}', tuple(params))
            bounds = cursor.fetchone()
            bounds = dict(bounds) if bounds is not None else None
            if not bounds or not bounds['total']:
                return {'readings': [], 'total': 0, 'bucket_seconds': 1, 'aggregated': False}
            first = int(bounds['first_ts'])
            width = max(1, (int(bounds['last_ts']) - first) // 1000 + 1)
            temperatures = ', '.join(
                f'AVG({MedicaoModel.valid_temp_expr(channel)}) AS temp_{channel}'
                for channel in MedicaoModel.SENSOR_COLUMNS)
            cursor.execute(
                f'SELECT MIN(data_hora) AS data_hora, MAX(id) AS id, {temperatures}, '
                f'AVG(rssi) AS rssi, COUNT(*) AS sample_count FROM medicoes WHERE {where} '
                'GROUP BY (CAST(strftime(\'%s\', data_hora) AS INTEGER) - ?) / ? ORDER BY data_hora',
                tuple([*params, first, width]))
            rows = cursor.fetchall()
            out_rows = []
            for row in rows:
                r = dict(row)
                r['data_hora'] = database_iso_utc(r['data_hora'])
                r['sensor_id'] = sensor_id
                r['gateway_id'] = gateway_id
                for key in [*(f'temp_{s}' for s in MedicaoModel.SENSOR_COLUMNS), 'rssi']:
                    if r.get(key) is not None:
                        r[key] = float(r[key])
                out_rows.append(r)
            return {'readings': out_rows, 'total': bounds['total'], 'bucket_seconds': width,
                    'aggregated': any(row['sample_count'] > 1 for row in out_rows)}
        finally:
            if MedicaoModel._connected(conn):
                if cursor:
                    cursor.close()
                conn.close()