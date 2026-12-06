# Risk engine (Part 1)

Reads every validated reading, decides the risk level of the site (`normal`, `watch`, `warning`,
`critical`) with a confidence score, saves it and publishes it.

```
readings/validated  -->  risk_service.py  -->  risk_states (database)
   (ingestion)                |           -->  readings.confidence (data quality of each reading)
                              +-------------->  risk/events  (SSE server, API, alerts)
```

## Run

From the repo root, with `docker compose up -d` already running:

```
cd services\risk
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pytest -v
```

Four windows (venv active in each, or the ingestion venv for the first and third):

- `services\ingestion`: `python ingestion.py`
- `services\risk`: `python risk_service.py`
- `services\ingestion`: `python -m uvicorn sse_server:app --port 8001`
- `services\risk`: `python replay_flood.py --scenario flood` (or `--scenario fault`)

`replay_flood.py` sends one simulated flood with timestamps 5 minutes apart. Do not use `send_test.py`
for this part: it sends one message per second, which looks like a 700 cm/min rise and is rejected.
Before running the replay, open another terminal and connect to the live stream:

```
cd services\ingestion
curl.exe -N http://localhost:8001/events
```

The stream emits one `data: <JSON>` event per evaluated reading, including repeated risk levels.
`probability` is `null` until Part 3. Watch the result here or query the database:

```
docker exec pluvia-db psql -U pluvia -d pluvia -c "SELECT time, level, confidence, rate_of_rise FROM risk_states WHERE site_id = 1 ORDER BY time DESC LIMIT 25;"
```

The integration tests (`test_engine_db.py`) use a temporary site and are skipped when the database is down.

## What it does

| Step | File | Rule |
|---|---|---|
| Data quality | `quality.py` | A reading is **rejected** if `status_flags` is not 0, the distance is missing, inside the sensor dead zone or beyond the mounting height, or the level jumped faster than `max_rate_cm_min` (a real step change is accepted once a second reading confirms it). Accepted readings get a confidence (x0.85 low battery, x0.8 odd temperature). It is saved in `readings.confidence`. |
| Features | `features.py` | Rise rate in cm/min (median of pairwise slopes over 15 min, robust to one wrong point), minutes to the critical level, rain (digital flag or analog value). |
| Rules | `rules.py` | **Up:** the height must be above a threshold in the last 2 accepted readings. Early warning from the rise rate: rising at least `rise_rate_watch` cm/min with rain or above watch height gives `watch`; critical expected within 30 min gives `warning`. The rise rate never gives `critical`, only a measured height does. **Down:** one threshold at a time, only when `hysteresis_cm` below the threshold and no longer rising fast. |
| Fault safety | `engine.py` | A rejected reading **never changes the level**: the previous level is kept, with confidence 0.1. |
| Confidence | `engine.py` | Reading confidence x history factor (3 or more readings in the window: 1.0, 2: 0.8, 1: 0.6). |

Thresholds, `rise_rate_watch` and `hysteresis_cm` come from the `thresholds` table (editable by the admin).
A message older than or equal to the last evaluated reading of the site is skipped (late or duplicated).

## Event on `risk/events`

Same fields as `CONTRACTS.md`, nothing added. `probability` is always `null` until Part 3 (AI) fills it.
An event is published for **every** accepted message, not only when the level changes: Part 2 must compare
with the previous level to detect a change.

## Settings (all optional, in `.env` with the `RISK_` prefix)

See `params.py` for the full list with comments. The most important:

| Setting | Default | Meaning |
|---|---|---|
| `RISK_CONFIRM_READINGS` | 2 | readings that must agree before the level goes up (1 = react at once, more false alarms) |
| `RISK_ETA_WARNING_MIN` | 30 | warning if the critical level is expected within this many minutes |
| `RISK_MAX_RATE_CM_MIN` | 12 | faster level changes are treated as glitches |
| `RISK_MIN_DISTANCE_CM` | 20 | ultrasonic dead zone |
| `RISK_RAIN_ANALOG_MIN` / `_MAX` | 0.3 / 1023 | analog rain value counted as rain, and ADC full scale |

## Assumptions to confirm with the hardware member

- `rise_rate_watch` is in **cm per minute** (readings arrive every 5 minutes).
- A higher `rain_analog` means wetter, on a 0 to 1023 scale.
- Ultrasonic dead zone of about 20 cm, battery warning at 3.3 V.

## Not done here

- No forecast: `probability` stays `null` (Part 3 and the agreement on how the AI can change the level).
- A site whose node stops sending is not detected here (the sensor health endpoint covers it); the risk
  level simply stays as it was.
- Several devices on one site are treated as one series of readings.
