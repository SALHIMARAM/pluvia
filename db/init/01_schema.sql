CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE users (
    id            SERIAL PRIMARY KEY,
    email         TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name     TEXT,
    phone         TEXT,
    sms_opt_in    BOOLEAN NOT NULL DEFAULT FALSE,
    sms_opt_in_at TIMESTAMPTZ,
    sms_opt_out_at TIMESTAMPTZ,
    role          TEXT NOT NULL CHECK (role IN ('citizen', 'authority', 'admin')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE sites (
    id                 SERIAL PRIMARY KEY,
    name               TEXT NOT NULL,
    lat                DOUBLE PRECISION NOT NULL,
    lon                DOUBLE PRECISION NOT NULL,
    site_type          TEXT,
    vulnerability      REAL DEFAULT 0.5,
    mounting_height_cm REAL NOT NULL,
    h_crit_cm          REAL NOT NULL,
    active             BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE thresholds (
    site_id          INT PRIMARY KEY REFERENCES sites(id) ON DELETE CASCADE,
    watch_cm         REAL NOT NULL,
    warning_cm       REAL NOT NULL,
    critical_cm      REAL NOT NULL,
    rise_rate_watch  REAL DEFAULT 2.0,
    hysteresis_cm    REAL DEFAULT 3.0,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (watch_cm < warning_cm AND warning_cm < critical_cm)
);

CREATE TABLE devices (
    device_id  TEXT PRIMARY KEY,
    site_id    INT NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    last_seen  TIMESTAMPTZ
);
CREATE INDEX idx_devices_site_device ON devices (site_id, device_id);

CREATE TABLE readings (
    time              TIMESTAMPTZ NOT NULL,
    device_id         TEXT NOT NULL REFERENCES devices(device_id),
    site_id           INT  NOT NULL REFERENCES sites(id),
    water_distance_cm REAL,
    water_level_cm    REAL,
    temp_c            REAL,
    battery_v         REAL,
    rain_digital      BOOLEAN,
    rain_analog       INT,
    status_flags      INT DEFAULT 0,
    confidence        REAL,
    PRIMARY KEY (device_id, time)
);
SELECT create_hypertable('readings', 'time');
CREATE INDEX idx_readings_site_time ON readings (site_id, time DESC);

CREATE TABLE risk_states (
    id            BIGSERIAL PRIMARY KEY,
    site_id       INT NOT NULL REFERENCES sites(id),
    time          TIMESTAMPTZ NOT NULL DEFAULT now(),
    level         TEXT NOT NULL CHECK (level IN ('normal', 'watch', 'warning', 'critical')),
    confidence    REAL,
    rate_of_rise  REAL,
    probability   REAL,
    reason        TEXT
);
CREATE INDEX idx_risk_site_time ON risk_states (site_id, time DESC);

CREATE TABLE alerts (
    id                 BIGSERIAL PRIMARY KEY,
    site_id            INT NOT NULL REFERENCES sites(id),
    level              TEXT NOT NULL CHECK (level IN ('watch', 'warning', 'critical')),
    message            TEXT,
    recommended_action TEXT,
    status             TEXT NOT NULL DEFAULT 'pending'
                       CHECK (status IN ('pending', 'acknowledged', 'sent', 'dismissed')),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    acknowledged_by    INT REFERENCES users(id),
    acknowledged_at    TIMESTAMPTZ,
    sms_sent_at        TIMESTAMPTZ
);
CREATE INDEX idx_alerts_status ON alerts (status, created_at DESC);

CREATE TABLE message_templates (
    level TEXT PRIMARY KEY CHECK (level IN ('watch', 'warning', 'critical')),
    body  TEXT NOT NULL
);

CREATE TABLE reports (
    id           BIGSERIAL PRIMARY KEY,
    user_id      INT NOT NULL REFERENCES users(id),
    lat          DOUBLE PRECISION NOT NULL,
    lon          DOUBLE PRECISION NOT NULL,
    description  TEXT,
    photo_path   TEXT,
    status       TEXT NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending', 'approved', 'rejected')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    moderated_by INT REFERENCES users(id)
);
CREATE INDEX idx_reports_created_id ON reports (created_at DESC, id DESC);
CREATE INDEX idx_reports_user_created_id ON reports (user_id, created_at DESC, id DESC);
CREATE INDEX idx_reports_status_created_id ON reports (status, created_at DESC, id DESC);

CREATE VIEW latest_site_status AS
SELECT
    s.id AS site_id,
    s.name,
    s.lat,
    s.lon,
    s.h_crit_cm,
    r.time            AS reading_time,
    r.water_level_cm,
    r.battery_v,
    r.confidence      AS reading_confidence,
    rs.level          AS risk_level,
    rs.confidence     AS risk_confidence,
    rs.rate_of_rise,
    rs.probability
FROM sites s
LEFT JOIN LATERAL (
    SELECT * FROM readings WHERE site_id = s.id ORDER BY time DESC LIMIT 1
) r ON TRUE
LEFT JOIN LATERAL (
    SELECT * FROM risk_states WHERE site_id = s.id ORDER BY time DESC LIMIT 1
) rs ON TRUE
WHERE s.active;-- 004: alert workflow and SMS delivery log (Part 2)
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS confidence REAL;
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS needs_verification BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE alerts ADD COLUMN IF NOT EXISTS release_reason TEXT;   -- 'acknowledged' or 'auto_timeout'

-- Which citizens want SMS for which site (consent). Authority and admin users get all sites.
CREATE TABLE IF NOT EXISTS subscriptions (
    user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    site_id INT NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, site_id)
);

-- One row per SMS to send: also the retry queue and the delivery log
CREATE TABLE IF NOT EXISTS sms_log (
    id                  BIGSERIAL PRIMARY KEY,
    alert_id            BIGINT NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
    user_id             INT REFERENCES users(id) ON DELETE SET NULL,
    phone               TEXT NOT NULL,
    body                TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'failed')),
    attempts            INT NOT NULL DEFAULT 0,
    last_error          TEXT,
    provider            TEXT,
    provider_message_id TEXT,
    next_attempt_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at             TIMESTAMPTZ,
    UNIQUE (alert_id, phone)          -- the same person never gets the same alert twice
);
CREATE INDEX IF NOT EXISTS idx_sms_due ON sms_log (next_attempt_at) WHERE status = 'pending';
