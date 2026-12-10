CREATE TABLE IF NOT EXISTS medicoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data_hora TEXT NOT NULL DEFAULT (datetime('now','-3 hours')),
    gateway_id TEXT NOT NULL,
    sensor_id INTEGER NOT NULL CHECK (sensor_id BETWEEN 1 AND 65534),
    temp_ds1 REAL, temp_ds2 REAL, temp_ds3 REAL,
    temp_ds4 REAL, temp_ds5 REAL, temp_ds6 REAL,
    rssi REAL
);
CREATE INDEX IF NOT EXISTS idx_medicoes_latest_point
    ON medicoes (sensor_id, gateway_id, data_hora, id);