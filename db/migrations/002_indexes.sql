CREATE INDEX IF NOT EXISTS idx_devices_site_device
    ON devices (site_id, device_id);

CREATE INDEX IF NOT EXISTS idx_reports_created_id
    ON reports (created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_reports_user_created_id
    ON reports (user_id, created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_reports_status_created_id
    ON reports (status, created_at DESC, id DESC);
