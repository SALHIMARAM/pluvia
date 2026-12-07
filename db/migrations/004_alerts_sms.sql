-- 004: alert workflow and SMS delivery log (Part 2)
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