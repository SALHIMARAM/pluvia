# Pluvia Hardware Integration & System Architecture Report

This report describes the current repository implementation for connecting a physical sensor node to Pluvia. The MQTT contract is the JSON payload on `uplink/raw`. Database IDs, thresholds, MQTT settings, and several hardware quality assumptions are important to the integration; do not infer them from the device name alone.

## 1. System overview and data flow

```text
Physical sensor node
    | MQTT JSON publish: uplink/raw
    v
Mosquitto broker (localhost:1883 in local development)
    |
    v
Ingestion service (services/ingestion/ingestion.py)
    | parse and validate types; resolve device_id -> site_id
    | compute water_level_cm = mounting_height_cm - water_distance_cm
    | insert readings; update devices.last_seen
    | MQTT JSON publish: readings/validated
    v
Risk service (services/risk/risk_service.py)
    | apply data-quality checks and site thresholds/history
    | save risk_states and reading confidence in PostgreSQL
    | MQTT JSON publish: risk/events
    +--------------------------+
    |                          |
    v                          v
SSE server (port 8001)      REST API (port 8000)
    |                          | reads PostgreSQL
    +------------+-------------+
                 v
       React/Vite frontend (port 5173)
```

PostgreSQL uses TimescaleDB. The ingestion service writes the raw reading fields plus the computed level to `readings`; the risk service writes one evaluation for each type-valid, in-order validated message. A message rejected by risk data-quality checks still gets an evaluation that preserves the previous risk level. The API's public `GET /sites` endpoint reads the `latest_site_status` view. Readings history and health are protected endpoints. The SSE service forwards every `risk/events` MQTT message as an SSE `data` event.

**Forecast is separate from the live risk-event path.** The rules-based risk service currently publishes `"probability": null`. Separately, the API's staff-only `GET /sites/{site_id}/forecast` endpoint loads the forecast model and queries recent readings from PostgreSQL; the frontend requests that endpoint. The bundled forecast is experimental and trained on synthetic data. It is not a hardware publish target and does not change the payload contract.

## 2. MQTT connection details

| Setting | Local development value / behavior |
|---|---|
| Broker host | `localhost` when the node or backend runs on the same host as Docker; a physical node on the LAN must use the Docker host's reachable LAN IP/name, not its own `localhost`. |
| Broker port | `1883` (TCP, exposed by `docker-compose.yml`) |
| Broker container | `pluvia-mqtt` (`eclipse-mosquitto:2`) |
| Authentication | `mosquitto/mosquitto.conf` sets `allow_anonymous true`; there is no TLS listener. This is development configuration, not a production security recommendation. |
| Root `.env` variables | `MQTT_HOST` (default `localhost`), `MQTT_PORT` (default `1883`), optional/commented `MQTT_USERNAME` and `MQTT_PASSWORD` in `.env.example`. |

Topics:

| Topic | Publisher -> subscriber | Purpose |
|---|---|---|
| `uplink/raw` | sensor/simulator -> ingestion | **Hardware nodes publish here.** |
| `readings/validated` | ingestion -> risk service | Enriched reading with `site_id`, normalized `time`, and computed `water_level_cm`. |
| `risk/events` | risk service -> SSE | Risk result for a site, including level, confidence, reason, and currently-null probability. |

The simulator publishes JSON with QoS 1. The ingestion and risk services subscribe at QoS 1 and publish their derived messages at QoS 1. The broker configuration does not require the device to use a specific client ID. The ingestion and risk processes do not configure MQTT username/password; the simulator does read those optional variables. With the checked-in Mosquitto configuration, a local development node can connect anonymously.

## 3. Exact raw JSON payload contract

Publish a UTF-8 JSON object to the exact topic `uplink/raw`.

| Field | Required? | JSON type accepted by ingestion | Meaning / units |
|---|---:|---|---|
| `device_id` | Yes | non-empty string | Registered ID of the device, e.g. `node-01`. Whitespace at either end is trimmed. |
| `ts` | No | string | Sample time in ISO-8601. Firmware should send UTC with `Z` or `+00:00`. If omitted or `null`, ingestion uses message reception time. |
| `water_distance_cm` | Yes | finite number | Ultrasonic distance from the sensor to the water surface, in cm. This is raw distance, **not** water depth. |
| `temp_c` | No | finite number or `null` | Air temperature in degrees Celsius. |
| `battery_v` | No | finite number or `null` | Battery voltage in volts. |
| `rain_digital` | No | boolean or `null` | Digital rain/wetness indication. |
| `rain_analog` | No | integer-valued number or `null` | Rain sensor ADC reading. Risk logic assumes a 10-bit range, 0-1023, with larger values wetter; its normalized intensity is clipped to 0-1. Ingestion itself does not enforce the range. |
| `status_flags` | No | integer-valued number or `null` | Fault bitfield. `0` means OK. Any non-zero value is treated as a sensor fault by the risk quality check; individual bit meanings are not defined in this repository. Missing/null defaults to `0`. |

`ts` must be a parseable ISO-8601 string if supplied. A trailing `Z` is accepted. A timestamp with no timezone is interpreted as UTC by ingestion, but hardware should send an explicit UTC timezone. Ingestion does not enforce freshness, timezone offset being zero, or a maximum future/past skew.

All numeric fields must be finite JSON numbers; booleans are not accepted as numbers. `rain_analog` and `status_flags` must be integer-valued (e.g. `750` or `750.0`, but not `750.5`). Optional numeric and boolean fields may be omitted or `null`. Unknown fields are silently omitted from the normalized reading: do not rely on custom keys being stored or forwarded.

### Concrete examples from `sim/scenarios.py`

These are deterministic simulator outputs for `device_id: node-01`, default mount height 300 cm, and a fixed simulator clock. The flood sample corresponds to minute 40 of the flood profile; the normal sample uses seed 1.

**Normal:**

```json
{
  "device_id": "node-01",
  "ts": "2026-12-08T12:00:00+00:00",
  "water_distance_cm": 292.3,
  "temp_c": 25.4,
  "battery_v": 3.95,
  "rain_digital": false,
  "rain_analog": 63,
  "status_flags": 0
}
```

**Flood:**

```json
{
  "device_id": "node-01",
  "ts": "2026-12-08T10:40:00+00:00",
  "water_distance_cm": 178.0,
  "temp_c": 14.0,
  "battery_v": 3.8,
  "rain_digital": true,
  "rain_analog": 750,
  "status_flags": 0
}
```

In the flood example, the simulator profile's level is 122 cm (`300 - 178`). For a fault payload, the simulator emits non-zero `status_flags` (e.g. `1`) and can emit a distance of `0`; the risk service rejects that sample as a sensor fault (and the distance is also inside the default dead zone).

## 4. Device and site mapping

The ingestion service looks up `device_id` in the `devices` table, joins that row to `sites`, and uses the associated `site_id` and `mounting_height_cm`. Device registration is therefore a backend/database prerequisite; a payload cannot create a device or choose its own site.

The seed data in `db/init/02_seed.sql` creates:

| Device ID | Site ID | Site | Mount height |
|---|---:|---|---:|
| `node-01` | 1 | Lac 1 underpass | 300 cm |
| `node-02` | 2 | Bardo low street | 250 cm |
| `node-03` | 3 | La Goulette drain | 280 cm |
| `node-04` | 4 | Ariana main crossing | 260 cm |
| `node-05` | 5 | Ben Arous underpass | 320 cm |
| `node-06` | 6 | Manouba catch basin | 240 cm |
| `node-07` | 7 | La Marsa coastal road | 270 cm |
| `node-08` | 8 | Tunis center avenue | 260 cm |

For another node, add a row to `devices` referencing an existing site, e.g. `INSERT INTO devices (device_id, site_id) VALUES ('node-09', 1);`. `device_id` is the primary key and must be unique; `site_id` must exist. Database init scripts run only on a fresh database volume, so do not expect an edit to seed SQL to update an existing volume.

If `device_id` is unknown, ingestion logs `Unknown device: <id>` and drops the message. It does not insert a reading, update `last_seen`, publish `readings/validated`, or cause a risk evaluation. Confirm device registration before testing the physical node.

## 5. Local setup and verification

Commands below use Windows PowerShell, run from the repository root unless a directory change is shown. Docker Desktop, Python 3.11+ and Node.js/npm are expected.

### Start broker and database

```powershell
copy .env.example .env
notepad .env
```

Set `JWT_SECRET` to a generated secret of at least 32 characters (the API refuses to start without it):

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Copy the result into `.env`, then start infrastructure:

```powershell
docker compose up -d
docker compose ps
docker exec pluvia-db psql -U pluvia -d pluvia -c "SELECT count(*) FROM sites;"
```

The site count should be `8` on a newly initialized database. PostgreSQL is exposed on host port 5432 by default; `DB_HOST_PORT` can change the host-side port. Host-run backend services use `DB_HOST` (default `localhost`) and `DB_PORT` (default `5432`); if you move the mapped port, set `DB_PORT` to match for those processes.

### Install and run backend processes

Each Python service is run in its own terminal from its own service directory; create/install its virtual environment once. Keep the ingestion, risk, API, and SSE processes running while testing.

**Terminal 1 - ingestion:**

```powershell
cd services\ingestion
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python ingestion.py
```

**Terminal 2 - risk service:**

```powershell
cd services\risk
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python risk_service.py
```

**Terminal 3 - REST API:**

```powershell
cd services\api
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn main:app --port 8000
```

The API docs are at `http://127.0.0.1:8000/docs`; its health check is `http://127.0.0.1:8000/health`.

**Terminal 4 - SSE stream (optional for REST-only verification, needed for live events):**

```powershell
cd services\ingestion
.\venv\Scripts\Activate.ps1
python -m uvicorn sse_server:app --port 8001
```

The SSE endpoint is `http://localhost:8001/events`; its health endpoint is `http://localhost:8001/health`.

### Publish simulator data

From the repository root, the ingestion venv contains the MQTT client dependency:

```powershell
.\services\ingestion\venv\Scripts\python.exe -m sim.mqtt_simulator --dry-run --scenario normal --count 3
.\services\ingestion\venv\Scripts\python.exe -m sim.mqtt_simulator --scenario normal --device-id node-01 --count 1
```

The first command prints JSON only. The second publishes current-time normal data to `uplink/raw`. To exercise a rising-water profile, use:

```powershell
.\services\ingestion\venv\Scripts\python.exe -m sim.mqtt_simulator --scenario flood --device-id node-01
```

The simulator's flood/fault profiles use a fixed 5-minute timestamp cadence and start 120 minutes before its current clock. On a database that already contains later readings for the site, the risk service skips older/equal timestamps to avoid moving risk state backwards. A test subscriber can inspect raw messages with an MQTT client subscribing to `uplink/raw`.

Expected ingestion logs include `Saved node-01: ...`. The risk service logs an evaluation for site 1. Messages are not queued for ingestion when no subscriber is running; start ingestion before publishing.

### Verify API and frontend

`GET /sites` is public and shows the latest site-level reading and risk state:

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/sites"
```

Reading history and device health require an `authority` or `admin` bearer token. The dev seed account is `authority@pluvia.test` / `Test1234!`:

```powershell
$login = Invoke-RestMethod -Uri "http://127.0.0.1:8000/auth/login" `
  -Method Post -ContentType "application/json" `
  -Body (@{ email = "authority@pluvia.test"; password = "Test1234!" } | ConvertTo-Json)
$headers = @{ Authorization = "Bearer $($login.access_token)" }
Invoke-RestMethod -Uri "http://127.0.0.1:8000/sites/1/readings?limit=5" -Headers $headers
Invoke-RestMethod -Uri "http://127.0.0.1:8000/sites/1/health" -Headers $headers
```

To run the frontend in another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`, sign in using the seeded authority account, and inspect site 1. Frontend defaults are API `http://localhost:8000` and SSE `http://localhost:8001/events`; `VITE_API_BASE_URL` and `VITE_SSE_URL` override these. The API allows the default Vite origin `http://localhost:5173` for browser requests.

## 6. Common pitfalls and edge cases for firmware

### Ingestion validation and persistence

- **Required fields:** `device_id` and `water_distance_cm`. Missing/invalid device ID, missing distance, malformed JSON, non-object JSON, wrong field types, non-finite numeric values, fractional ADC/flags, invalid rain boolean, or an invalid timestamp cause rejection at ingestion.
- **Do not send boolean numeric measurements.** JSON `true`/`false` are rejected for numeric fields.
- **Extra JSON keys are discarded.** The normalized output contains only contract fields. `ts` becomes `time`; `site_id` and `water_level_cm` are added by ingestion.
- **Optional fields:** omitted/null `temp_c`, `battery_v`, `rain_digital`, and `rain_analog` are accepted. Missing/null `status_flags` becomes 0. Missing/null `ts` becomes reception time.
- **Water level calculation:** `water_level_cm = mounting_height_cm - water_distance_cm`. A smaller distance means a higher water level. Firmware must send the sensor-to-water distance in centimeters.
- **Raw storage precedes risk checks.** A type-valid message from a registered device is inserted into `readings` before risk quality assessment. A poor-quality sample may appear in readings history but be rejected for risk evaluation.
- **Duplicates:** `readings` has primary key `(device_id, time)`. An exact duplicate for the same device and timestamp is ignored and not forwarded to risk. `last_seen` is touched before the duplicate check, so a duplicate can still refresh the device's `last_seen`.
- **Unknown IDs:** payloads from unregistered IDs are dropped; no automatic registration occurs.

### Risk quality checks (defaults from `services/risk/params.py`)

These are **risk-service assumptions/checks**, not bounds enforced by MQTT ingestion:

| Check | Default behavior |
|---|---|
| Sensor fault | Any non-zero `status_flags` rejects the reading for risk. Keep it `0` for a healthy measurement; set nonzero when the sensor reports a fault. |
| Ultrasonic minimum distance | Distance `< 20 cm` is inside the assumed dead zone and rejected. |
| Distance beyond mounting | Distance `> mounting_height_cm + 30 cm` is rejected as physically beyond the sensor height. |
| Implausible level jump | A level change faster than `12 cm/min` is treated as a glitch; a real step is accepted once a subsequent reading confirms it. |
| Battery confidence | Battery `< 3.3 V` lowers reading confidence (does not alone reject the reading). |
| Temperature confidence | Temperature below `-20 C` or above `60 C` lowers confidence; endpoints are included in the trusted range. |
| Rain interpretation | `rain_digital == true` or `rain_analog / 1023 >= 0.3` indicates rain. Analog intensity is clipped to 0-1. Verify the assumed 10-bit ADC scale and actual sensor calibration with the hardware team. |

A rejected quality reading does not raise/change the risk level: the previous level is kept and risk confidence is low. Risk states are site-level; multiple devices assigned to one site feed one site history. Risk service skips a reading whose timestamp is less than or equal to that site's latest evaluated risk timestamp. Use monotonic UTC sample timestamps for normal operation and avoid replaying old buffered timestamps after newer samples without understanding this behavior.

### Operational details

- Mosquitto is anonymous and unencrypted in the supplied local configuration. Do not expose this development listener to an untrusted network as-is.
- `.env.example` comments out MQTT credentials. Even if MQTT auth is enabled later, the current ingestion and risk MQTT clients do not set credentials; configure those services as part of any broker-auth change.
- The raw contract does not impose a sampling cadence. The simulator's normal scenario defaults to 300 seconds between sample timestamps and its flood/fault profiles use 5-minute steps; risk rates are calculated from the timestamps in cm/min, so device timekeeping and actual sample intervals matter.
- API `/sites` is public; `/sites/{id}/readings`, `/sites/{id}/health`, and `/sites/{id}/forecast` require authority/admin authentication.
- Device online status is based on `devices.last_seen` within 15 minutes by default (`ONLINE_MINUTES`). A node that has never sent a known-device sample has `last_seen: null` and is offline.
- The risk event's probability is currently `null`; forecast results come from the separate staff-only API endpoint and need enough recent readings for a prediction.

## Repository implementation references

- MQTT, database, and payload contract: `CONTRACTS.md`, `docker-compose.yml`, `.env.example`, `mosquitto/mosquitto.conf`
- Payload decode, timestamp handling, database insert, and topics: `services/ingestion/processing.py`, `services/ingestion/ingestion.py`, `services/ingestion/db.py`
- Device/site seed mapping: `db/init/01_schema.sql`, `db/init/02_seed.sql`
- Simulator scenarios and CLI: `sim/scenarios.py`, `sim/mqtt_simulator.py`
- Risk quality and service: `services/risk/params.py`, `services/risk/quality.py`, `services/risk/engine.py`, `services/risk/risk_service.py`
- REST/SSE and forecast integration: `services/api/main.py`, `services/api/routes_sites.py`, `services/forecast/predict.py`, `services/ingestion/sse_server.py`
