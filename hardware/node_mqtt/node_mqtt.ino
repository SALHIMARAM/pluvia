/*
 * Pluvia Sense - ESP32 MQTT Field Node (for full Pluvia Docker backend)
 * Matches HARDWARE_INTEGRATION_REPORT.md:
 *   - Publishes JSON to MQTT topic: uplink/raw (port 1883, anonymous dev)
 *   - Registered device_id: "node-01" (Lac 1 underpass, mount height 300 cm)
 *
 * Sensors:
 *   - JSN-SR04T ultrasonic (TRIG -> GPIO 5, ECHO -> GPIO 18)
 *   - YL-83 / MH-RD raindrop (AO -> GPIO 34, DO -> GPIO 33)
 *   - DHT11 temp/humidity (DATA -> GPIO 4)
 *   - INA219 voltage/current (SDA -> GPIO 21, SCL -> GPIO 22)
 *
 * Arduino IDE Libraries required:
 *   1. "PubSubClient" by Nick O'Leary
 *   2. "DHT sensor library" by Adafruit (+ Adafruit Unified Sensor)
 *   3. "Adafruit INA219" by Adafruit
 */

#include <WiFi.h>
#include <PubSubClient.h>
#include <Wire.h>
#include <DHT.h>
#include <Adafruit_INA219.h>

// --- 1. Wi-Fi & MQTT Broker Configuration ---
const char* WIFI_SSID   = "dlink22";
const char* WIFI_PASS   = "YOUR_WIFI_PASSWORD";
const char* MQTT_HOST   = "192.168.1.132"; // Your PC's IPv4 on dlink22
const int   MQTT_PORT   = 1883;
const char* MQTT_TOPIC  = "uplink/raw";
const char* DEVICE_ID   = "node-01";       // Must exist in db/init/02_seed.sql

// --- 2. Bench Testing & Timing ---
// node-01 expects 300 cm mount height. Set BENCH_OFFSET_CM > 0 (e.g. 200.0)
// if testing over a short desk/bucket so Normal readings stay near 0-20 cm.
const float BENCH_OFFSET_CM = 0.0f;
const unsigned long PUBLISH_INTERVAL_MS = 2000;  // 2s

// --- 3. Pin Mapping ---
const int TRIG_PIN    = 5;
const int ECHO_PIN    = 18;
const int DHT_PIN     = 4;
const int RAIN_AO_PIN = 34;
const int RAIN_DO_PIN = 33;

#define DHTTYPE DHT11
DHT dht(DHT_PIN, DHTTYPE);
Adafruit_INA219 ina219;
bool inaReady = false;

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

float readUltrasonicMedianCm(float tempC) {
  float samples[5];
  int valid = 0;
  float speedCmPerUs = (331.3f + 0.606f * tempC) / 10000.0f;

  for (int i = 0; i < 5; i++) {
    digitalWrite(TRIG_PIN, LOW);
    delayMicroseconds(2);
    digitalWrite(TRIG_PIN, HIGH);
    delayMicroseconds(10);
    digitalWrite(TRIG_PIN, LOW);

    long duration = pulseIn(ECHO_PIN, HIGH, 30000);
    if (duration > 0) {
      float cm = (duration * speedCmPerUs) / 2.0f;
      if (cm >= 2.0f && cm <= 450.0f) {
        samples[valid++] = cm;
      }
    }
    delay(60);
  }

  if (valid == 0) return -1.0f;

  for (int i = 1; i < valid; i++) {
    float key = samples[i];
    int j = i - 1;
    while (j >= 0 && samples[j] > key) {
      samples[j + 1] = samples[j];
      j--;
    }
    samples[j + 1] = key;
  }
  return samples[valid / 2];
}

void ensureConnections() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.printf("Connecting Wi-Fi (status=%d)", WiFi.status());
    WiFi.disconnect(true);
    delay(100);
    if (strlen(WIFI_PASS) == 0) {
      WiFi.begin(WIFI_SSID);
    } else {
      WiFi.begin(WIFI_SSID, WIFI_PASS);
    }
    unsigned long t0 = millis();
    while (WiFi.status() != WL_CONNECTED && millis() - t0 < 10000) {
      delay(250);
      Serial.print(".");
    }
    Serial.printf(" -> status=%d\n", WiFi.status());
  }

  if (WiFi.status() == WL_CONNECTED && !mqtt.connected()) {
    Serial.print("Connecting MQTT...");
    String clientId = String("esp32-") + DEVICE_ID;
    if (mqtt.connect(clientId.c_str())) {
      Serial.println("connected");
    } else {
      Serial.printf("failed (rc=%d)\n", mqtt.state());
    }
  }
}

void publishReading() {
  float tempC = dht.readTemperature();
  if (isnan(tempC)) tempC = 20.0f;

  float distanceCm = readUltrasonicMedianCm(tempC);
  int statusFlags = 0;
  if (distanceCm < 0) {
    distanceCm = 0.0f; // Report 0 + non-zero status_flags on sensor fault
    statusFlags = 1;
  } else {
    distanceCm += BENCH_OFFSET_CM;
  }

  // YL-83: 4095 when dry, lower when wet -> map to 0..1023 (larger = wetter)
  int rawAdc = analogRead(RAIN_AO_PIN);
  int rainAnalog = map(4095 - rawAdc, 0, 4095, 0, 1023);
  rainAnalog = constrain(rainAnalog, 0, 1023);
  bool rainDigital = (digitalRead(RAIN_DO_PIN) == LOW);

  float batteryV = inaReady ? ina219.getBusVoltage_V() : 4.0f;

  ensureConnections();
  if (!mqtt.connected()) return;

  String payload = "{";
  payload += "\"device_id\":\"" + String(DEVICE_ID) + "\",";
  payload += "\"water_distance_cm\":" + String(distanceCm, 2) + ",";
  payload += "\"temp_c\":" + String(tempC, 1) + ",";
  payload += "\"battery_v\":" + String(batteryV, 2) + ",";
  payload += "\"rain_digital\":" + String(rainDigital ? "true" : "false") + ",";
  payload += "\"rain_analog\":" + String(rainAnalog) + ",";
  payload += "\"status_flags\":" + String(statusFlags);
  payload += "}";

  bool ok = mqtt.publish(MQTT_TOPIC, payload.c_str());
  Serial.printf("MQTT %s -> %s\n", ok ? "OK" : "FAIL", payload.c_str());
}

void setup() {
  Serial.begin(115200);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(RAIN_DO_PIN, INPUT);

  dht.begin();
  Wire.begin(21, 22);
  inaReady = ina219.begin();
  if (!inaReady) {
    Serial.println("INA219 not found, using 4.0V fallback");
  }

  WiFi.mode(WIFI_STA);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(512);
}

unsigned long lastPublishMs = 0;

void loop() {
  ensureConnections();
  mqtt.loop();
  unsigned long now = millis();
  if (lastPublishMs == 0 || (now - lastPublishMs) >= PUBLISH_INTERVAL_MS) {
    lastPublishMs = now;
    publishReading();
  }
  delay(20);
}
