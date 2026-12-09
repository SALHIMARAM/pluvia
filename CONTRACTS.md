# Pluvia: Contracts (change only after telling the group)

## MQTT (broker: localhost:1883)
| Topic | Published by | Read by |
|---|---|---|
| `uplink/raw` | simulator / LoRaWAN network | ingestion service (A2) |
| `readings/validated` | ingestion service (A2) | risk engine (Member B) |
| `risk/events` | risk engine (Member B) | API / SSE (A2, A3) |

## Payload on `uplink/raw` (JSON)
| Field | Type | Notes |
|---|---|---|
| device_id | string | e.g. `node-01` |
| ts | string | ISO 8601 UTC. If missing, ingestion uses the reception time |
| water_distance_cm | number | raw ultrasonic distance to the water |
| temp_c | number | air temperature |
| battery_v | number | battery voltage |
| rain_digital | boolean | rain detected |
| rain_analog | integer | wetness value from the ADC |
| status_flags | integer | 0 = OK, other bits = sensor faults |

Water level is computed by ingestion: `water_level_cm = mounting_height_cm - water_distance_cm`.

## Database (PostgreSQL + TimescaleDB, no PostGIS)
Tables: users, sites, thresholds, devices, readings, risk_states, alerts, message_templates, reports.
View: latest_site_status (one row per site with the latest reading and risk state).
Full definitions: `db/init/01_schema.sql`.

Notes:
- `sites` and `reports` use plain `lat` and `lon` columns.
- `readings` primary key is (device_id, time), so duplicate packets are rejected.
- Risk levels: normal, watch, warning, critical.
- Alert status: pending, acknowledged, sent, dismissed.
- Roles: citizen, authority, admin.

## Test accounts (dev only, password `Test1234!`)
admin@pluvia.test, authority@pluvia.test, citizen@pluvia.test

## Event on `risk/events` (JSON)
`{"site_id": 1, "time": "...", "level": "warning", "confidence": 0.9, "rate_of_rise": 2.5, "probability": 0.7, "reason": "..."}`

## Event on `readings/validated` (JSON, published by ingestion A2)
Same fields as the saved reading, with `site_id` and the computed `water_level_cm` added:
`{"site_id": 1, "device_id": "node-01", "time": "2026-11-21T10:00:00+00:00", "water_distance_cm": 210.0, "water_level_cm": 90.0, "temp_c": 23.5, "battery_v": 3.88, "rain_digital": true, "rain_analog": 512, "status_flags": 0}`
Duplicates and rejected messages are not published.

## Real-time stream (SSE, A2)
`GET http://localhost:8001/events` forwards each `risk/events` message as an SSE `data` event, including messages where the risk level did not change. `probability` remains `null` until Part 3. The server sends a keep-alive comment every 15 seconds and asks clients to retry after 3 seconds. A slow client is disconnected if its bounded queue fills rather than silently receiving a partial stream. `GET /health` returns `status` (`ok` only when MQTT is connected and subscribed, otherwise `degraded`), `mqtt_connected`, `mqtt_subscribed`, and the number of connected clients.

### Details of the site endpoints (A3)
- `GET /sites/{id}/readings` returns a list, newest first: `{"time", "device_id", "water_distance_cm", "water_level_cm", "temp_c", "battery_v", "rain_digital", "rain_analog", "status_flags", "confidence"}`. `from` and `to` are ISO 8601 (use `Z` for UTC; a date without timezone is read as UTC), `limit` 1 to 1000 (default 100), `offset` 0 or more. 404 unknown site, 422 invalid parameter.
- `GET /sites/{id}/health`: `online` is true when `last_seen` is less than 15 minutes ago (`ONLINE_MINUTES` in `.env`). A device never seen has `last_seen: null` and `online: false`. 404 if the site or its device does not exist.

### Citizen reports (A3)
- `POST /reports` (citizen only) is `multipart/form-data`: `lat` (-90 to 90), `lon` (-180 to 180), `description` (1 to 1000 characters), optional `photo` (JPEG or PNG, max 5 MB; type is checked from file content). Returns **201** with the report. Errors: 413 photo too large, 415 wrong photo type, 422 invalid field, 429 after 10 reports per hour (`REPORTS_PER_HOUR`).
- Report shape: `{"id", "user_id", "lat", "lon", "description", "status", "created_at", "moderated_by", "has_photo"}`. `status` is `pending`, `approved` or `rejected`.
- `PATCH /reports/{id}` (authority only) body `{"status": "approved"}` or `{"status": "rejected"}`. 404 unknown report, 409 already moderated, 422 invalid status.
- `GET /reports?status=&limit=&offset=` (any logged-in user): citizens see their own reports, authority and admin see all. Newest first.
- `GET /reports/{id}/photo`: the photo, for its owner and for authority and admin. 404 if there is no photo.

### Login rate limit (A3)
- `POST /auth/login` returns **429** with a `Retry-After` header (seconds) after 5 failed attempts for the same email from the same IP, or 20 failed attempts from one IP, within 15 minutes. While blocked, even the correct password is refused. A successful login clears the email counter.
- Settings in `.env` (optional): `LOGIN_MAX_FAILURES` (5), `LOGIN_IP_MAX_FAILURES` (20), `LOGIN_WINDOW_MINUTES` (15).
- The counters are kept in memory: they reset when the API restarts. The frontend should show the `Retry-After` delay when it receives a 429.

## REST API (A3 owns the app, port 8000; docs at /docs)

Auth: send `Authorization: Bearer <token>`. Errors: 401 no or bad token, 403 wrong role, 404 not found, 422 invalid input.

| Endpoint | Role | Owner |
|---|---|---|
| `POST /auth/login` | public | A3 |
| `GET /auth/me` | any logged-in user | A3 |
| `GET /sites` | public | A3 |
| `GET /sites/{id}/readings?from=&to=&limit=&offset=` | authority, admin | A3 |
| `GET /sites/{id}/health` | authority, admin | A3 |
| `POST /reports` | citizen | A3 |
| `GET /reports` | any logged-in user | A3 |
| `PATCH /reports/{id}` | authority | A3 |
| `GET /reports/{id}/photo` | owner, authority, admin | A3 |
| `GET /thresholds/{site_id}`, `PUT /thresholds/{site_id}` | admin | A1 |
| `GET /alerts?status=pending` | authority | A1 |
| `POST /alerts/{id}/ack` | authority | A1 |
| `GET /sms/subscription`, `POST /sms/subscription`, `DELETE /sms/subscription` | citizen | Part 2 |

Shapes: `POST /auth/login` body `{"email", "password"}` returns `{"access_token", "token_type": "bearer", "role"}`. `GET /sites` returns the columns of the view `latest_site_status` (fields are null when a site has no data yet). The details of each endpoint are in the sections above.

### Thresholds (A1, admin only)
- `GET /thresholds/{site_id}` returns `{"site_id", "watch_cm", "warning_cm", "critical_cm", "rise_rate_watch", "hysteresis_cm", "updated_at"}`. 404 if the site has no thresholds.
- `PUT /thresholds/{site_id}` body `{"watch_cm", "warning_cm", "critical_cm"}` plus optional `"rise_rate_watch"` and `"hysteresis_cm"` (kept unchanged when omitted). Returns the saved row.
- **422** unless `0 < watch_cm < warning_cm < critical_cm`, and also when `critical_cm` is above the site's sensor mounting height (the sensor could never measure it). Values are limited to 10000 cm (levels) and 1000 (rise rate, hysteresis). **404** for an unknown site. 401 and 403 as usual.

### Alerts (A1, authority only)
- `GET /alerts` lists pending alerts by default; `status` may be `pending`, `acknowledged`, `sent` or `dismissed`. Results are newest first with `limit` (1–200, default 50) and `offset` (0 or more).
- Alert shape: `{"id", "site_id", "level", "message", "recommended_action", "status", "created_at", "acknowledged_by", "acknowledged_at", "sms_sent_at"}`.
- `POST /alerts/{id}/ack` acknowledges a pending alert and records the authority user and timestamp. 404 for an unknown alert, 409 if it is not pending or was already acknowledged, 422 for an invalid ID. Both endpoints require the `authority` role (401 unauthenticated, 403 other roles).

### Citizen SMS subscription (Part 2)
- `POST /sms/subscription` (citizen only) body `{"phone": "+21612345678", "consent": true}` explicitly opts in using an E.164 phone number. Returns the subscription status with a masked phone number; it never returns the full number.
- `GET /sms/subscription` (citizen only) returns the caller's status. `DELETE /sms/subscription` (citizen only) opts out, clears the stored SMS phone number for an active subscription, and records the opt-out time. Repeated opt-outs are safe.
- Status shape: `{"enabled": true, "phone_masked": "+*******5678", "opted_in_at": "...", "opted_out_at": null}`. Errors: 401 unauthenticated, 403 non-citizen, 422 invalid E.164 number or missing/false consent.
- These endpoints record preferences only and do not send SMS. Delivery must only target users with `sms_opt_in = true`.

### Alerts and SMS (Part 2)
- The alert service reads `risk_states` (newest row per site, ignored when older than 30 minutes) and writes `alerts` and `sms_log`. Run: `cd services/alerts`, activate the venv, `python main.py`.
- Alert lifecycle: `pending` -> `acknowledged` (an authority, via `POST /alerts/{id}/ack`) -> `sent` (released: one `sms_log` row per recipient). `dismissed` means it expired, or the site went back to normal.
- A confirmed `critical` alert nobody acknowledges is sent automatically after the countdown (`ALERT_COUNTDOWN_SECONDS`, default 300). Watch and warning alerts need an acknowledgement.
- `needs_verification = true`: the risk confidence was low or missing (below `ALERT_MIN_CONFIDENCE`, default 0.6). It is never sent automatically. Acknowledging it means "verified on site" and releases the public SMS.
- New alert fields: `confidence`, `needs_verification`, `release_reason` (`acknowledged` or `auto_timeout`). `GET /alerts` should return them.
- Recipients: users with a phone and the role `authority` or `admin`, plus citizens who opted in (`users.sms_opt_in`, set by the SMS subscription endpoint). A citizen who also picked sites in `subscriptions` gets only those sites, one who picked none gets every site. Opting out always wins. Phone numbers are normalised to +E.164 (8-digit numbers are read as +216).
- `risk_states` must be written by the risk engine with a `confidence` on every evaluation (or at least every level change).
