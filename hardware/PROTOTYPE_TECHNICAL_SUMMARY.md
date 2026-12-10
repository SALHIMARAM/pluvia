# Pluvia Sense Prototype — Hardware & Software Technical Summary

This document summarizes the **implemented hardware and software stack** of the Pluvia Sense urban pluvial flash-flood early warning prototype, suitable as reference material for a technical or research paper.

---

## 1. System Overview

Pluvia Sense is a distributed IoT and edge-assisted early warning prototype designed for street-level pluvial flood monitoring in Greater Tunis. The system couples a low-cost microcontroller sensor node (`ESP32`) with an MQTT messaging backbone (`Eclipse Mosquitto`), a time-series and risk-assessment backend (`PostgreSQL + TimescaleDB`, Python microservices, and an `XGBoost` forecasting module), and dual real-time visualization interfaces (`React/Leaflet` web console and `Node-RED` edge telemetry dashboard).

```text
[ESP32 Field Node]
  |-- JSN-SR04T (Water distance, 5-sample median + temp compensation)
  |-- YL-83     (Rain analog 0-1023 & digital trigger)
  |-- DHT11     (Temperature °C)
  '-- INA219    (Battery voltage V, optional)
        |
        | Wi-Fi / MQTT QoS 1 (topic: uplink/raw)
        v
[Mosquitto MQTT Broker (:1883)]
   |                                |
   v                                v
[Node-RED (:1880/ui)]      [Ingestion Service (Python)]
(Real-time edge gauges)             |  Computes water_level_cm = H_mount - distance_cm
                                    |  Stores time-series in PostgreSQL + TimescaleDB
                                    |  Publishes: readings/validated
                                    v
                           [Risk Engine (Python)]
                                    |  Data-quality checks, 4 risk levels, confidence
                                    |  Publishes: risk/events
                                    v
                           [FastAPI (:8000) + SSE (:8001) + XGBoost Forecast]
                                    |
                                    v
                           [React + TypeScript + Leaflet Dashboard (:5173)]
```

---

## 2. Hardware Implementation

### 2.1 Field Sensor Node
| Subsystem | Component | Interface / Pins | Role & Notes |
|---|---|---|---|
| **Microcontroller** | ESP32 DevKit | Wi-Fi 2.4 GHz, 12-bit ADC, GPIO, I2C | Sensor acquisition, median filtering, MQTT telemetry |
| **Water Level** | `JSN-SR04T` (waterproof ultrasonic) | `TRIG -> GPIO 5`, `ECHO -> GPIO 18`, `VCC -> 5 V` | Non-contact distance measurement (0.25–4.5 m range, ~25 cm blind zone) |
| **Signal Conditioning** | Resistive voltage divider (`9.1 kΩ` + `12 kΩ`) | Inline on `ECHO` (`5 V` $\rightarrow$ `2.84 V`) | Protects `3.3 V`-max ESP32 `GPIO 18` from `5 V` echo pulses |
| **Rainfall** | `YL-83` / `MH-RD` + `LM393` comparator | `AO -> GPIO 34`, `DO -> GPIO 33`, `VCC -> 3.3 V` | Analog wetness (`0–1023`, inverted/scaled) + potentiometer-tuned digital trigger |
| **Temperature** | `DHT11` | `DATA -> GPIO 4`, `VCC -> 3.3 V` | Ambient/enclosure temperature (`temp_c`) for ultrasonic speed-of-sound compensation |
| **Battery Monitor** | `INA219` *(optional)* | `SDA -> GPIO 21`, `SCL -> GPIO 22`, `VCC -> 3.3 V` | I2C bus voltage monitoring (falls back to `4.0 V` if absent) |
| **Power & Storage** | `2× 18650` V8 Lithium Battery Shield | `5 V` & `3.3 V` regulated rails | Integrated charging, cell protection, and dual-rail regulation |
| **Solar Option** | `6 V, 10 W` PV Panel *(bench-optional)* | Requires `5 V` buck/regulator before V8 `5 V IN` | Higher wattage improves charging margin under overcast storm conditions |

### 2.2 Firmware Signal Processing (`node_mqtt.ino`)
1. **Temperature-Compensated Ultrasonic Median Filter:** At each 10-second cycle (non-blocking `millis()` scheduler), the ESP32 acquires 5 ultrasonic echo pulses, rejects out-of-range readings (`< 2 cm` or `> 450 cm`), computes the **median** to suppress transient spikes, and converts time-of-flight using:
   $$v_{\text{sound}}(T) = 331.3 + 0.606 \cdot T \quad [\text{m/s}]$$
2. **Fault Flagging:** If zero valid echo samples are returned, `water_distance_cm` is set to `0.0` and `status_flags` is set to `1` so downstream services flag a sensor fault rather than raising a false flood alarm.
3. **ADC Normalization:** The ESP32's 12-bit inverted rain reading (`0–4095`, dry = high) is mapped to `0–1023` where larger values indicate greater wetness.

### 2.3 Edge Gateway Hardware
* **Raspberry Pi 3 (1 GB RAM):** Serves as a lightweight local edge node (~135 MB total RAM footprint when running `Mosquitto` + `Node-RED`), enabling offline telemetry buffering and local visualization without requiring Dockerized database/analytics containers on constrained RAM.

---

## 3. Software & Data Architecture

### 3.1 MQTT Data Contract (`uplink/raw`)
The ESP32 publishes UTF-8 JSON payloads at QoS 1 to `uplink/raw`:

```json
{
  "device_id": "node-01",
  "water_distance_cm": 210.00,
  "temp_c": 23.5,
  "battery_v": 4.00,
  "rain_digital": false,
  "rain_analog": 120,
  "status_flags": 0
}
```

### 3.2 Backend Services (`pluvia` Stack)
* **Message Broker (`Eclipse Mosquitto 2`, port `1883`):** Decouples field nodes from ingestion, risk, and edge visualization subscribers.
* **Ingestion Service (`services/ingestion/ingestion.py`):** Validates payload types, resolves `device_id` (`node-01` $\rightarrow$ *Lac 1 underpass*, `mounting_height_cm = 300 cm`), computes `water_level_cm = mounting_height_cm - water_distance_cm`, persists records into **PostgreSQL + TimescaleDB** (`port 5432`), and republishes enriched events to `readings/validated`.
* **Risk Engine (`services/risk/risk_service.py`):** Applies data-quality checks (dead-zone & `status_flags` validation), evaluates 4 risk levels (`Normal`, `Watch`, `Warning`, `Critical`) with confidence scoring, and publishes to `risk/events`.
* **REST API & Live Stream (`services/api` on `:8000`, `sse_server.py` on `:8001`):** FastAPI backend with JWT/RBAC authentication and Server-Sent Events (SSE) forwarding `risk/events` to clients.
* **AI Forecasting Module (`services/forecast/`):** Pre-trained **XGBoost** binary classifier (`model.json`, trained on synthetic storm scenarios) exposed via `GET /sites/{site_id}/forecast` to estimate the probability of reaching the site's critical water level within a 30-minute horizon.

### 3.3 Visualization Frontends
1. **Primary Web Console (`frontend/`, React + TypeScript + Vite + Leaflet, `:5173`):**
   * Geographic map of 8 Greater Tunis monitoring sites, live SSE risk updates, alerts panel, and `SiteHistory.tsx` featuring real-time SVG telemetry gauges (water level, temperature, rain wetness, battery, sensor health) polling every 2 seconds.
2. **Edge Telemetry Dashboard (`Node-RED` + `node-red-dashboard`, `:1880/ui`):**
   * Subscribes directly to `uplink/raw` and `risk/events` (`nodered_flow.json`) for zero-latency local gauge and chart monitoring.
3. **Minimalist Fallback Stack (`pluvia-mini/server.py` + `index.html`):**
   * Zero-dependency Python standard library + SQLite single-process server (~25 MB RAM) implementing median smoothing, rate-of-rise, ETA-to-overflow, 3 cm hysteresis, and optional Telegram alerting.

---

## 4. Practical Findings & Engineering Constraints Observed
* **Ultrasonic Dead Zone & Logic Level Shifting:** `JSN-SR04T` requires $\ge 25\text{ cm}$ clearance and `5 V` supply on v1/standard modules, necessitating a `9.1 kΩ / 12 kΩ` voltage divider (`2.84 V`) on `ECHO` for ESP32 `3.3 V` GPIO safety.
* **Power-Bank Shield Auto-Shutoff:** Dual-18650 V8 expansion shields shut off regulated outputs when load current drops below ~30–50 mA during ESP32 deep sleep; continuous `millis()` scheduling or a dedicated `3.3 V` LDO bypass is required for unattended field nodes.
* **Wi-Fi Topology & Router Isolation:** Public/open routers frequently enforce client/AP isolation, and ESP32 only supports 2.4 GHz Wi-Fi; a dedicated 2.4 GHz gateway/hotspot (such as the Raspberry Pi 3 AP) eliminates network drops.
* **Edge/Cloud Compute Partitioning:** Running `Mosquitto + Node-RED` on the 1 GB Raspberry Pi 3 while hosting `TimescaleDB + FastAPI + XGBoost + React` on a laptop/server balances offline resilience with full analytics capacity.
