"""Import a mysqldump of `medicoes` into the RSSF SQLite database."""
import argparse
import os
import re
import sqlite3
import sys
from collections import Counter

sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1]))
import config

EXPECTED_COLUMNS = ['id', 'sensor_id', 'gateway_id', 'temp_ds1', 'temp_ds2',
                    'temp_ds3', 'temp_ds4', 'temp_ds5', 'temp_ds6', 'rssi',
                    'data_hora']


def mysql_unescape(ch):
    return {'\\': '\\', "'": "'", '"': '"', 'n': '\n', 'r': '\r',
            't': '\t', '0': '\x00', 'Z': '\x1a', 'b': '\b'}.get(ch, '\\' + ch)


def parse_rows(text):
    text = text.strip()
    if not (text.startswith('(') and text.endswith(')')):
        raise ValueError('INSERT payload must start with ( and end with )')
    rows = []
    i = 0
    n = len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        if text[i] != '(':
            raise ValueError('expected ( at position %d' % i)
        i += 1
        values = []
        while True:
            while i < n and text[i].isspace():
                i += 1
            if i >= n:
                raise ValueError('unexpected end of row')
            if text[i] == ')':
                i += 1
                break
            if text[i] == "'":
                i += 1
                chars = []
                while i < n:
                    c = text[i]
                    if c == '\\':
                        if i + 1 >= n:
                            raise ValueError('trailing backslash in string')
                        chars.append(mysql_unescape(text[i + 1]))
                        i += 2
                        continue
                    if c == "'":
                        i += 1
                        break
                    chars.append(c)
                    i += 1
                values.append(''.join(chars))
            else:
                start = i
                while i < n and text[i] not in (',', ')'):
                    i += 1
                token = text[start:i].strip()
                if token.upper() == 'NULL':
                    values.append(None)
                else:
                    try:
                        if '.' in token or 'e' in token.lower():
                            values.append(float(token))
                        else:
                            values.append(int(token))
                    except ValueError:
                        raise ValueError('bad token: %r' % token)
            while i < n and text[i].isspace():
                i += 1
            if i < n and text[i] == ',':
                i += 1
                continue
            if i < n and text[i] == ')':
                i += 1
                break
            raise ValueError('expected , or ) at position %d' % i)
        if len(values) != len(EXPECTED_COLUMNS):
            raise ValueError('row has %d values, expected %d' % (len(values), len(EXPECTED_COLUMNS)))
        rows.append(values)
        while i < n and text[i].isspace():
            i += 1
        if i < n and text[i] == ',':
            i += 1
            continue
        if i >= n:
            break
        raise ValueError('expected , or end at position %d' % i)
    return rows


def parse_dump(dump_path, table):
    if table != 'medicoes':
        raise ValueError('only medicoes is supported')
    sql = open(dump_path, encoding='utf-8').read()
    # verify CREATE TABLE column order
    m = re.search(r'CREATE TABLE\s+`medicoes`\s*\((.*?)\)\s*ENGINE', sql, re.S | re.I)
    if not m:
        raise ValueError('CREATE TABLE `medicoes` not found')
    body = m.group(1)
    cols = re.findall(r'`(\w+)`', body)
    # first 11 backtick names are column names (PRIMARY KEY uses backticks too, filter)
    # Collect names that appear before PRIMARY/KEY/CONSTRAINT
    col_names = []
    for line in body.splitlines():
        line = line.strip().rstrip(',')
        m2 = re.match(r'`(\w+)`', line)
        if m2 and not line.upper().startswith(('PRIMARY', 'KEY', 'CONSTRAINT', 'UNIQUE', 'INDEX')):
            col_names.append(m2.group(1))
    if col_names != EXPECTED_COLUMNS:
        raise ValueError('unexpected column order: %r (expected %r)' % (col_names, EXPECTED_COLUMNS))
    # parse INSERTs
    inserts = re.findall(r'INSERT INTO\s+`medicoes`\s+VALUES\s*(.*?);', sql, re.S | re.I)
    if not inserts:
        raise ValueError('no INSERT INTO `medicoes` found')
    all_rows = []
    for payload in inserts:
        all_rows.extend(parse_rows(payload))
    return all_rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('dump_path')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--table', default='medicoes')
    ap.add_argument('--allow-nonempty', action='store_true')
    args = ap.parse_args()

    if args.table not in ('medicoes',):
        print('refused: table %r not allowed' % args.table, file=sys.stderr)
        sys.exit(2)

    try:
        rows = parse_dump(args.dump_path, args.table)
    except Exception as exc:
        print('error: %s' % exc, file=sys.stderr)
        sys.exit(1)

    if not rows:
        print('no rows parsed', file=sys.stderr)
        sys.exit(1)

    ids = [r[0] for r in rows]
    sensors = Counter(r[1] for r in rows)
    gateways = Counter(r[2] for r in rows)
    timestamps = [r[10] for r in rows if r[10] is not None]
    null_ts = sum(1 for r in rows if r[10] is None)
    frac = sum(1 for t in timestamps if isinstance(t, str) and '.' in t)

    # dry-run empty check
    db_path = config.DB_PATH
    db_exists = os.path.exists(db_path)
    table_count = None
    if db_exists:
        try:
            c = sqlite3.connect('file:%s?mode=ro' % __import__('urllib.parse', fromlist=['quote']).quote(db_path, safe='/'), uri=True)
            table_count = c.execute('SELECT COUNT(*) FROM medicoes').fetchone()[0]
            c.close()
        except Exception:
            table_count = None

    print('rows parsed: %d' % len(rows))
    print('id min/max: %s / %s' % (min(ids), max(ids)))
    print('distinct sensor_id: %s' % dict(sensors))
    print('distinct gateway_id: %s' % dict(gateways))
    print('data_hora min/max: %s / %s' % (min(timestamps) if timestamps else None,
                                            max(timestamps) if timestamps else None))
    print('NULL timestamps: %d' % null_ts)
    print('fractional seconds: %d' % frac)
    print('target table empty: %s' % (table_count == 0 if table_count is not None else 'n/a (db missing)'))

    if not args.apply:
        return

    # apply
    if not db_exists:
        print('refused: database file does not exist: %s' % db_path, file=sys.stderr)
        sys.exit(2)
    try:
        conn = config.connect()
    except Exception as exc:
        print('refused: %s' % exc, file=sys.stderr)
        sys.exit(2)
    try:
        cur = conn.cursor()
        cnt = cur.execute('SELECT COUNT(*) FROM medicoes').fetchone()[0]
        if cnt and not args.allow_nonempty:
            print('refused: target table is not empty (%d rows); use --allow-nonempty' % cnt, file=sys.stderr)
            sys.exit(2)
        parsed_min_id = min(ids)
        parsed_max_id = max(ids)
        parsed_min_ts = min(timestamps) if timestamps else None
        parsed_max_ts = max(timestamps) if timestamps else None

        conn.execute('BEGIN')
        cur.executemany(
            'INSERT INTO medicoes (id, sensor_id, gateway_id, temp_ds1, temp_ds2, '
            'temp_ds3, temp_ds4, temp_ds5, temp_ds6, rssi, data_hora) VALUES '
            '(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', rows)
        # verify
        v_count = cur.execute('SELECT COUNT(*) FROM medicoes').fetchone()[0]
        v_min_id = cur.execute('SELECT MIN(id) FROM medicoes').fetchone()[0]
        v_max_id = cur.execute('SELECT MAX(id) FROM medicoes').fetchone()[0]
        v_min_ts = cur.execute('SELECT MIN(data_hora) FROM medicoes').fetchone()[0]
        v_max_ts = cur.execute('SELECT MAX(data_hora) FROM medicoes').fetchone()[0]
        if not args.allow_nonempty:
            ok = (v_count == len(rows) and v_min_id == parsed_min_id
                  and v_max_id == parsed_max_id and v_min_ts == parsed_min_ts
                  and v_max_ts == parsed_max_ts)
            if not ok:
                conn.rollback()
                print('error: verification mismatch after insert', file=sys.stderr)
                sys.exit(1)
        conn.commit()
        seq = cur.execute("SELECT seq FROM sqlite_sequence WHERE name='medicoes'").fetchone()
        print('sqlite_sequence: %s' % (seq[0] if seq else None))
    except SystemExit:
        raise
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:
            pass
        print('error: %s' % exc, file=sys.stderr)
        sys.exit(1)
    finally:
        try:
            conn.close()
        except Exception:
            pass


if __name__ == '__main__':
    main()
