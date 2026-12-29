-- Smart Greenhouse — Database Schema
-- Works with plain PostgreSQL. TimescaleDB can be added later for
-- automatic time-partitioning (just uncomment the create_hypertable lines).

-- CREATE EXTENSION IF NOT EXISTS timescaledb;

-- Device registry
CREATE TABLE IF NOT EXISTS devices (
    device_id       TEXT PRIMARY KEY,
    mac_address     TEXT,
    provisioned_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen       TIMESTAMPTZ,
    status          TEXT NOT NULL DEFAULT 'provisioned',
    ip_address      TEXT,
    rssi            INTEGER
);

-- Image captures
CREATE TABLE IF NOT EXISTS captures (
    id              BIGSERIAL PRIMARY KEY,
    captured_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    device_id       TEXT NOT NULL REFERENCES devices(device_id),
    file_path       TEXT NOT NULL,
    size_bytes      INTEGER NOT NULL
);

-- SELECT create_hypertable('captures', 'captured_at', if_not_exists => TRUE);

-- AI predictions
CREATE TABLE IF NOT EXISTS predictions (
    id              BIGSERIAL PRIMARY KEY,
    predicted_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    capture_id      BIGINT NOT NULL REFERENCES captures(id),
    device_id       TEXT NOT NULL REFERENCES devices(device_id),
    predicted_class TEXT NOT NULL,
    confidence      DOUBLE PRECISION NOT NULL,
    top_3           JSONB,
    inference_ms    DOUBLE PRECISION
);

-- SELECT create_hypertable('predictions', 'predicted_at', if_not_exists => TRUE);

-- Notifications — generated on high-confidence disease detection
CREATE TABLE IF NOT EXISTS notifications (
    id              BIGSERIAL PRIMARY KEY,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    device_id       TEXT NOT NULL REFERENCES devices(device_id),
    prediction_id   BIGINT NOT NULL REFERENCES predictions(id),
    predicted_class TEXT NOT NULL,
    confidence      DOUBLE PRECISION NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending',
    resolved_at     TIMESTAMPTZ,
    resolution      TEXT
);

-- Indexes for dashboard and timeline queries
CREATE INDEX IF NOT EXISTS idx_captures_device_time ON captures (device_id, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_predictions_device_time ON predictions (device_id, predicted_at DESC);
CREATE INDEX IF NOT EXISTS idx_notifications_status ON notifications (status, created_at DESC);
