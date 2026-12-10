# Pluvia Sense

Urban flash-flood early warning platform for Greater Tunis. Sensor nodes measure water level and rain. The software stores the data, computes a risk level (Normal, Watch, Warning, Critical) and warns authorities and citizens.

## Architecture

```
Sensor node (or simulator)
        | MQTT  uplink/raw
        v
Mosquitto (broker) --> Ingestion service (A2) --> PostgreSQL + TimescaleDB
                              |
                              | MQTT  readings/validated
                              v
                       Risk engine (Part 1)
                              | MQTT  risk/events
                              v
Dashboard (planned) <-- REST API (A3) + live SSE stream (A2)
```

## Project status

| Part | Content | Status |
|---|---|---|
| A1 Foundation | Docker Compose, database schema, seed data, thresholds and alerts endpoints | Infrastructure done, endpoints in progress |
| A2 Data pipeline | MQTT ingestion, level calculation, duplicates, SSE stream | Done |
| A3 API & Security | Login, roles, read endpoints, reports, photo upload | Done |
| Risk engine and alerts | Data quality, 4 risk levels (Done); SMS, forecast (Planned) | In progress |
| Dashboard and simulator | React and Leaflet map, node simulator | Planned |

## Repository structure

```
docker-compose.yml        Dashboard, API, SSE, MQTT broker and database
.env.example              settings template (copy to .env)
CONTRACTS.md              agreement between members: topics, payload, tables
mosquitto/                broker configuration
db/init/                  schema and seed data (run on first database start)
db/migrations/            changes applied by hand to an existing database
services/ingestion/       A2 data pipeline (Python)
services/api/             A3 REST API (FastAPI)
```

Read `CONTRACTS.md` before changing a topic, a payload field or a table.

## Quick start (Windows, PowerShell)

Prerequisites: Docker Desktop, Git, Python 3.11 or newer.

1. Accept the GitHub invitation, then clone the repo:
   ```
   git clone https://github.com/SALHIMARAM/pluvia.git
   cd pluvia
   ```
2. Create your settings file and choose a password:
   ```
   copy .env.example .env
   notepad .env
   ```
   `.env` is never committed (it is in `.gitignore`).
3. Open Docker Desktop and wait for "Engine running", then build and start the full local stack:
   ```
   docker compose up --build -d
   docker compose ps
   ```
   The first start downloads the base images and builds the API and frontend images. Wait for `pluvia-db`, `pluvia-api`, and `pluvia-sse` to become healthy.
4. Check the database:
   ```
   docker exec pluvia-db psql -U pluvia -d pluvia -c "SELECT count(*) FROM sites;"
   ```
   It should print `8`.

   For an existing database volume, initialization SQL is not rerun; apply new SQL migrations explicitly, for example:
   ```
   Get-Content -Raw db\migrations\001_sms_subscription.sql | docker exec -i pluvia-db psql -v ON_ERROR_STOP=1 -U pluvia -d pluvia
   ```

| Service | Address |
|---|---|
| Dashboard | `http://localhost:5173` |
| API docs | `http://localhost:8000/docs` |
| Live event stream | `http://localhost:8001/events` |
| MQTT broker | `localhost:1883` (no password, development only) |
| PostgreSQL | `localhost:5432` (or the port in `DB_HOST_PORT`) |

## Run the data pipeline (A2)

```
cd services\ingestion
python -m venv venv
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pytest -v
```

Use two PowerShell windows (both with the venv active):

- Window 1, the service stays running: `python ingestion.py`
- Window 2, fake rising flood for node-01: `python send_test.py`

Window 1 logs `Saved node-01: ...` for each message. Stop the service with Ctrl+C.

Live stream for the dashboard (SSE):
```
python -m uvicorn sse_server:app --port 8001
```
`GET http://localhost:8001/events` forwards every message of `risk/events`.
The frontend connects to this URL by default; set `VITE_SSE_URL` to override it.

## MQTT topics

| Topic | Published by | Read by |
|---|---|---|
| `uplink/raw` | sensor node or simulator | ingestion service |
| `readings/validated` | ingestion service | risk engine |
| `risk/events` | risk engine | SSE server, API |

Payload fields are described in `CONTRACTS.md`. Water level is computed as `mounting_height_cm - water_distance_cm`.

### Sensor simulator

From the repository root, run the reusable CLI simulator:

```powershell
python -m sim.mqtt_simulator --dry-run --scenario normal --count 3
python -m sim.mqtt_simulator --scenario flood --device-id node-01
python -m sim.mqtt_simulator --scenario fault --duration 3600 --interval 0.2
```

The `normal`, `flood` and `fault` scenarios publish contract-compliant JSON to `uplink/raw`.
`--dry-run` prints JSON without connecting to MQTT. Set `--device-id`, `--seed`, either
`--count` or `--duration` (simulated seconds), and `--interval` (publish delay; `--cadence`
is an alias). Normal samples use `--timestamp-cadence` seconds between timestamps; flood
and fault samples retain the fixed 25-reading, five-minute replay profile. Broker settings are read from
`MQTT_HOST`, `MQTT_PORT`, `MQTT_USERNAME` and `MQTT_PASSWORD` in the environment or root
`.env`, and can be overridden with the corresponding `--mqtt-*` options.

The optional broker integration test uses a unique `sim-test-<uuid>` device ID and removes
its MQTT subscriber on teardown; it does not register a database device or write readings.

### C3 read-endpoint load test

The k6 script in `tests\k6\read_endpoints.js` exercises only `GET /sites`,
`GET /sites/{id}/readings`, `GET /sites/{id}/health`, and `GET /alerts`. It runs a
constant number of virtual users (`VUS`, default 10) for `DURATION` (default `1m`),
with thresholds of p95 < 500 ms, p99 < 1 s, fewer than 1% failed requests, and over
99% successful checks. Authentication is performed once in k6 setup, not on each
iteration; supplying `TOKEN` skips login. The repeated load contains only read requests.

Start the API and database, then from the repository root in PowerShell:

```powershell
$env:BASE_URL = "http://localhost:8000"
$env:TEST_USER_EMAIL = "authority@pluvia.test"
$env:TEST_USER_PASSWORD = "Test1234!"
$env:SITE_ID = "1"
$env:VUS = "10"
$env:DURATION = "1m"
k6 run tests\k6\read_endpoints.js
```

Use an authority token in `$env:TOKEN` instead of the email and password if preferred.
The account must be an authority because `/alerts` is authority-only; `SITE_ID` must
refer to a site with a device. `BASE_URL`, `SITE_ID`, `VUS`, and `DURATION` are
configurable for other local environments. **k6 is not installed or available on PATH
in the current environment**, so the load script could not be executed here.

## Database

Tables: `users`, `sites`, `thresholds`, `devices`, `readings`, `risk_states`, `alerts`, `message_templates`, `reports`.
View: `latest_site_status` (latest reading and risk state per site).

Risk levels: `normal`, `watch`, `warning`, `critical`. Roles: `citizen`, `authority`, `admin`.

Test accounts (development only, password `Test1234!`):
`admin@pluvia.test`, `authority@pluvia.test`, `citizen@pluvia.test`

## Useful commands

```
docker compose ps                  state of the containers
docker compose logs db --tail 30   database logs
docker compose down                stop (data is kept)
docker compose down -v             stop AND delete all data (re-runs db/init)
```

Run every service's pytest suite using its own `venv`:
```
.\scripts\run-pytest.ps1
```
Create each service environment and install its `requirements.txt` before running the script.

Apply the report/device indexes to an existing database (no reset):
```
$pgUser = (docker exec pluvia-db printenv POSTGRES_USER).Trim()
$pgDatabase = (docker exec pluvia-db printenv POSTGRES_DB).Trim()
docker cp .\db\migrations\002_indexes.sql pluvia-db:/tmp/002_indexes.sql
if ($LASTEXITCODE -ne 0) { throw "Could not copy the migration into pluvia-db" }
docker exec pluvia-db psql -v ON_ERROR_STOP=1 -U $pgUser -d $pgDatabase -f /tmp/002_indexes.sql
if ($LASTEXITCODE -ne 0) { throw "The indexes migration failed" }
docker exec pluvia-db psql -U $pgUser -d $pgDatabase -c '\d reports'
docker exec pluvia-db psql -U $pgUser -d $pgDatabase -c '\d devices'
docker exec pluvia-db rm -f /tmp/002_indexes.sql
```

Create a dated database and uploads backup:
```
.\scripts\backup.ps1
$latestBackup = Get-ChildItem .\backups -Directory | Sort-Object Name -Descending | Select-Object -First 1
if (-not $latestBackup) { throw "No backup folder was created" }
$dump = Get-ChildItem -LiteralPath $latestBackup.FullName -Filter "*.dump" | Select-Object -First 1
$uploadsArchive = Get-ChildItem -LiteralPath $latestBackup.FullName -Filter "*.zip" | Select-Object -First 1
if (-not $dump -or $dump.Length -le 0) { throw "Database dump is missing or empty" }
if (-not $uploadsArchive -or $uploadsArchive.Length -le 0) { throw "Uploads archive is missing or empty" }
$dump, $uploadsArchive | Format-Table Name, Length
```
The folder contains a custom-format PostgreSQL dump and a ZIP archive of `services\api\uploads`. If no uploads directory exists yet, the script creates a valid empty ZIP. The backup folder is ignored by Git.

## Team workflow

- Each member works on a branch (`a1-...`, `a2-...`, `a3-...`) and merges into `main` through a pull request.
- Merge to `main` at least once a day, and run `git pull` before starting work.
- Never commit `.env`, `venv/` or `backup.sql`.
- Announce any change to a topic, a payload field or a table before pushing it.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `failed to connect to the docker API` | Docker Desktop is not started. Open it and wait for "Engine running". |
| Python says `password authentication failed`, but `docker exec ... psql` works | Another PostgreSQL is installed on Windows and owns port 5432. Add `DB_HOST_PORT=5433` and `DB_PORT=5433` to your `.env`, then run `docker compose up -d`. |
| `running scripts is disabled on this system` | Run once: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`. |
| `Application Control policy has blocked this file` | We use `pg8000` (pure Python) on purpose. Do not install `psycopg[binary]`. |
| A schema change has no effect | Files in `db/init` only run on the first start. Run `docker compose down -v` then `docker compose up -d`. |
| Image download fails with `unexpected EOF` | Retry until it succeeds: `do { docker compose pull db } while ($LASTEXITCODE -ne 0)` |
| Messages sent while the ingestion service was stopped are missing | MQTT does not keep them for an unsubscribed service. Start the service first, then send. |
| `node-08` shows a `last_seen` value | The tests use `node-08`. Clear it: `UPDATE devices SET last_seen = NULL WHERE device_id = 'node-08';` |

## REST API (A3)

FastAPI app in `services/api`: login with JWT, roles (citizen, authority, admin), sites, readings, sensor health, citizen reports with photo upload, and a rate limit on failed logins.

Setup (once), from the repo root:

    cd services\api
    python -m venv venv
    .\venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt

Add a secret to your `.env` (never commit it, each person makes their own):

    python -c "import secrets; print(secrets.token_hex(32))"

Put the result in `.env` as `JWT_SECRET=<value>`. The API refuses to start without it.

Run, then open `http://localhost:8000/docs` (interactive documentation):

    python -m uvicorn main:app --port 8000

Tests (always run them inside the service folder, never from the repo root):

    cd services\api
    python -m pytest -v

Notes:
- The endpoint list, shapes and error codes are in `CONTRACTS.md`.
- Report photos are saved in `services/api/uploads/` (ignored by Git). A backup must copy that folder as well as the database.
- Failed logins are limited per email and IP address and answered with 429. The counters are in memory and reset when the API restarts.
- If Python cannot log in to the database on a PC that also has PostgreSQL installed on Windows, set `DB_HOST_PORT=5433` and `DB_PORT=5433` in `.env`.
## REST API (A3)

FastAPI app in `services/api`: login with JWT, roles (citizen, authority, admin), sites, readings, sensor health, citizen reports with photo upload, and a rate limit on failed logins.

Setup (once), from the repo root:

    cd services\api
    python -m venv venv
    .\venv\Scripts\Activate.ps1
    python -m pip install -r requirements.txt

Add a secret to your `.env` (never commit it, each person makes their own):

    python -c "import secrets; print(secrets.token_hex(32))"

Put the result in `.env` as `JWT_SECRET=<value>`. The API refuses to start without it.

Run, then open `http://localhost:8000/docs` (interactive documentation):

    python -m uvicorn main:app --port 8000

Tests (always run them inside the service folder, never from the repo root):

    cd services\api
    python -m pytest -v

Notes:
- The endpoint list, shapes and error codes are in `CONTRACTS.md`.
- Report photos are saved in `services/api/uploads/` (ignored by Git). A backup must copy that folder as well as the database.
- Failed logins are limited per email and IP address and answered with 429. The counters are in memory and reset when the API restarts.
- If Python cannot log in to the database on a PC that also has PostgreSQL installed on Windows, set `DB_HOST_PORT=5433` and `DB_PORT=5433` in `.env`.
