-- TechBIT WheelGuard — Production PostgreSQL 16 + TimescaleDB Schema
-- Mirrors the SQLite WAL schema in tools/cab_ingest/storage.py 1:1 so migration
-- from a single-VPS pilot (1..50 trucks) to a multi-fleet cluster (100+ trucks)
-- requires zero changes to the cab_screen_v2 wire protocol (Spec Section 9.3).

CREATE EXTENSION IF NOT EXISTS timescaledb;

CREATE TABLE IF NOT EXISTS devices (
    dev_id          TEXT PRIMARY KEY,
    fleet_name      TEXT NOT NULL DEFAULT 'Default Fleet',
    label           TEXT NOT NULL DEFAULT '',
    fw_version      TEXT NOT NULL DEFAULT '',
    tractor_id      TEXT NOT NULL DEFAULT '',
    trailer_id      TEXT NOT NULL DEFAULT '',
    last_seen_utc   TIMESTAMPTZ,
    last_rec_utc    TIMESTAMPTZ,
    last_lat        DOUBLE PRECISION,
    last_lon        DOUBLE PRECISION,
    last_kmh        SMALLINT,
    last_vbus       REAL,
    severity        SMALLINT NOT NULL DEFAULT 0,
    moving_with_red BOOLEAN NOT NULL DEFAULT FALSE,
    max_temp_c      REAL,
    max_delta_c     REAL NOT NULL DEFAULT 0.0,
    hottest_wheel   TEXT NOT NULL DEFAULT '',
    alarm_reason    TEXT NOT NULL DEFAULT 'NORMAL',
    muted           BOOLEAN NOT NULL DEFAULT FALSE,
    wheels_json     JSONB NOT NULL DEFAULT '[]'::jsonb,
    total_records   BIGINT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS telemetry_records (
    ts_utc          TIMESTAMPTZ NOT NULL,
    dev_id          TEXT NOT NULL REFERENCES devices(dev_id) ON DELETE CASCADE,
    rec_id          TEXT NOT NULL,
    received_utc    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    rec_type        TEXT NOT NULL,
    lat             DOUBLE PRECISION,
    lon             DOUBLE PRECISION,
    kmh             SMALLINT,
    vbus            REAL,
    tractor_id      TEXT NOT NULL,
    trailer_id      TEXT NOT NULL,
    unbound         BOOLEAN NOT NULL DEFAULT FALSE,
    muted           BOOLEAN NOT NULL DEFAULT FALSE,
    alarm_id        INTEGER NOT NULL DEFAULT 0,
    wheel_code      TEXT NOT NULL DEFAULT '',
    reason          TEXT NOT NULL DEFAULT 'NORMAL',
    severity        SMALLINT NOT NULL DEFAULT 0,
    max_temp_c      REAL,
    max_delta_c     REAL NOT NULL DEFAULT 0.0,
    hottest_wheel   TEXT NOT NULL DEFAULT '',
    wheels_json     JSONB NOT NULL DEFAULT '[]'::jsonb,
    PRIMARY KEY (dev_id, rec_id, ts_utc)
);

-- Partition telemetry automatically into 7-day chunks
SELECT create_hypertable('telemetry_records', 'ts_utc', chunk_time_interval => INTERVAL '7 days', if_not_exists => TRUE);

CREATE INDEX IF NOT EXISTS idx_tel_dev_ts ON telemetry_records (dev_id, ts_utc DESC);
CREATE INDEX IF NOT EXISTS idx_tel_trailer_ts ON telemetry_records (trailer_id, ts_utc DESC) WHERE trailer_id <> '';

-- A board whose places were erased on request: records measured before this moment are stored without a place
CREATE TABLE IF NOT EXISTS location_erasures (
    dev_id     TEXT PRIMARY KEY,
    erased_utc TIMESTAMPTZ NOT NULL
);

-- Optional compression & retention (uncomment in production):
-- ALTER TABLE telemetry_records SET (
--     timescaledb.compress,
--     timescaledb.compress_segmentby = 'dev_id'
-- );
-- SELECT add_compression_policy('telemetry_records', INTERVAL '14 days', if_not_exists => TRUE);
-- SELECT add_retention_policy('telemetry_records', INTERVAL '365 days', if_not_exists => TRUE);

CREATE TABLE IF NOT EXISTS hitch_history (
    id              BIGSERIAL PRIMARY KEY,
    dev_id          TEXT NOT NULL REFERENCES devices(dev_id) ON DELETE CASCADE,
    tractor_id      TEXT NOT NULL,
    trailer_id      TEXT NOT NULL,
    from_utc        TIMESTAMPTZ NOT NULL,
    to_utc          TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_hitch_dev ON hitch_history (dev_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_hitch_trailer ON hitch_history (trailer_id, from_utc DESC);

CREATE TABLE IF NOT EXISTS alerts (
    id              BIGSERIAL PRIMARY KEY,
    dev_id          TEXT NOT NULL REFERENCES devices(dev_id) ON DELETE CASCADE,
    rec_id          TEXT NOT NULL,
    ts_utc          TIMESTAMPTZ NOT NULL,
    received_utc    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    fleet_name      TEXT NOT NULL DEFAULT '',
    tractor_id      TEXT NOT NULL,
    trailer_id      TEXT NOT NULL,
    unbound         BOOLEAN NOT NULL DEFAULT FALSE,
    muted           BOOLEAN NOT NULL DEFAULT FALSE,
    alert_type      TEXT NOT NULL,
    alarm_id        INTEGER NOT NULL DEFAULT 0,
    severity        SMALLINT NOT NULL DEFAULT 2,
    wheel_code      TEXT NOT NULL DEFAULT '',
    reason          TEXT NOT NULL DEFAULT 'NORMAL',
    max_temp_c      REAL,
    max_delta_c     REAL NOT NULL DEFAULT 0.0,
    kmh             SMALLINT,
    lat             DOUBLE PRECISION,
    lon             DOUBLE PRECISION,
    mechanic_label  TEXT NOT NULL DEFAULT 'unreviewed',
    mechanic_note   TEXT NOT NULL DEFAULT '',
    labeled_by      TEXT NOT NULL DEFAULT '',
    labeled_utc     TIMESTAMPTZ,
    UNIQUE (dev_id, rec_id)
);

CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts (ts_utc DESC);
CREATE INDEX IF NOT EXISTS idx_alerts_unreviewed ON alerts (severity, ts_utc DESC) WHERE mechanic_label = 'unreviewed';

CREATE TABLE IF NOT EXISTS device_keys (
    dev_id      TEXT PRIMARY KEY,
    key_sha256  TEXT NOT NULL,
    key_hint    TEXT NOT NULL DEFAULT '',
    fleet_name  TEXT NOT NULL DEFAULT 'Default Fleet',
    label       TEXT NOT NULL DEFAULT '',
    enabled     BOOLEAN NOT NULL DEFAULT TRUE,
    created_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    driver_phone TEXT NOT NULL DEFAULT ''
);
ALTER TABLE device_keys ADD COLUMN IF NOT EXISTS driver_phone TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS deleted_devices (
    dev_id      TEXT PRIMARY KEY,
    deleted_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ota_releases (
    version        TEXT PRIMARY KEY,
    filename       TEXT NOT NULL,
    size_bytes     INTEGER NOT NULL,
    sha256         TEXT NOT NULL,
    sig            TEXT NOT NULL DEFAULT '',
    notes          TEXT NOT NULL DEFAULT '',
    is_active      BOOLEAN NOT NULL DEFAULT FALSE,
    uploaded_utc   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    download_count INTEGER NOT NULL DEFAULT 0
);

-- Clean ML training export view: joins verified mechanic labels with wheel telemetry
CREATE OR REPLACE VIEW ml_training_samples AS
SELECT
    a.id AS alert_id,
    a.dev_id,
    a.tractor_id,
    a.trailer_id,
    a.ts_utc,
    a.wheel_code,
    a.reason AS firmware_reason,
    a.severity AS firmware_severity,
    a.max_temp_c,
    a.max_delta_c,
    a.kmh,
    a.mechanic_label,
    a.mechanic_note,
    a.labeled_by,
    a.labeled_utc,
    t.wheels_json
FROM alerts a
LEFT JOIN telemetry_records t
    ON t.dev_id = a.dev_id
   AND t.rec_id = a.rec_id
WHERE a.mechanic_label <> 'unreviewed';
