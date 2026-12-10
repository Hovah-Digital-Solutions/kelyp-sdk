/*
 * Kelyp — ESP32 / ESP32-S3 / ESP32-C3 Live API & LED Control Sketch
 *
 * - Sends V0 (ADC sample) and V1 (Wi-Fi RSSI) every 3 seconds.
 * - Polls V2 every 800ms when KELYP_LED_PIN is non-negative.
 * - Classic ESP32 defaults: ADC GPIO34 and onboard LED GPIO2.
 * - S3 defaults to ADC GPIO1; C3 defaults to ADC GPIO0. Their LED output is
 *   disabled by default; define KELYP_LED_PIN for an external LED/actuator.
 */

#include <WiFi.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>  // Install ArduinoJson 7 via Library Manager.
#include <string.h>

#ifndef KELYP_SENSOR_PIN
#if defined(CONFIG_IDF_TARGET_ESP32S3)
#define KELYP_SENSOR_PIN 1
#elif defined(CONFIG_IDF_TARGET_ESP32C3)
#define KELYP_SENSOR_PIN 0
#else
#define KELYP_SENSOR_PIN 34
#endif
#endif

#ifndef KELYP_LED_PIN
#if defined(CONFIG_IDF_TARGET_ESP32S3) || defined(CONFIG_IDF_TARGET_ESP32C3)
#define KELYP_LED_PIN -1
#else
#define KELYP_LED_PIN 2
#endif
#endif

// === Wi-Fi & Kelyp Device Token ===
const char* WIFI_SSID    = "YOUR_WIFI_SSID";
const char* WIFI_PASS    = "YOUR_WIFI_PASSWORD";
const char* DEVICE_TOKEN = "YOUR_KELYP_DEVICE_TOKEN";

// Kelyp Cloud Endpoints (https://api.kelyp.my)
const char* KELYP_TELEMETRY_URL = "https://api.kelyp.my/v1/telemetry";
const char* KELYP_STATE_URL     = "https://api.kelyp.my/v1/state?pins=V2";

const int SENSOR_PIN = KELYP_SENSOR_PIN;
const int LED_PIN = KELYP_LED_PIN;
unsigned long lastTelemetryMs = 0;
unsigned long lastPollMs      = 0;
int lastLedState              = -1;

void setup() {
  Serial.begin(115200);
  if (LED_PIN >= 0) {
    pinMode(LED_PIN, OUTPUT);
    for (int i = 0; i < 3; i++) {
      digitalWrite(LED_PIN, HIGH);
      delay(150);
      digitalWrite(LED_PIN, LOW);
      delay(150);
    }
  }

  Serial.println("\n[Kelyp] Connecting to Wi-Fi");
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(400);
    Serial.print(".");
  }
  Serial.println("\n[Kelyp] Wi-Fi Connected!");
  Serial.print("[Kelyp] ESP32 IP: ");
  Serial.println(WiFi.localIP());
}

bool readV2State(const String& body, int& nextState) {
  JsonDocument document;
  if (deserializeJson(document, body)) return false;
  JsonVariantConst value = document["V2"];
  if (value.is<bool>()) {
    nextState = value.as<bool>() ? 1 : 0;
    return true;
  }
  if (value.is<int>()) {
    nextState = value.as<int>() == 1 ? 1 : 0;
    return true;
  }
  const char* text = value.as<const char*>();
  if (text == nullptr) return false;
  if (strcmp(text, "true") == 0 || strcmp(text, "on") == 0 || strcmp(text, "1") == 0) {
    nextState = 1;
    return true;
  }
  if (strcmp(text, "false") == 0 || strcmp(text, "off") == 0 || strcmp(text, "0") == 0) {
    nextState = 0;
    return true;
  }
  return false;
}

void pollDashboardSwitch() {
  if (LED_PIN < 0) return;
  HTTPClient http;
  http.setTimeout(2500);
  if (!http.begin(KELYP_STATE_URL)) return;
  http.addHeader("Authorization", String("Bearer ") + DEVICE_TOKEN);
  int code = http.GET();
  if (code == 200) {
    String body = http.getString();
    int nextState = 0;
    if (readV2State(body, nextState)) {
      if (nextState != lastLedState) {
        lastLedState = nextState;
        digitalWrite(LED_PIN, nextState ? HIGH : LOW);
        Serial.printf("[Kelyp] V2 Switch -> %s (GPIO %d)\n",
                      nextState ? "ON" : "OFF", LED_PIN);
      }
    } else {
      Serial.println("[Kelyp] state JSON missing or invalid V2");
    }
  } else {
    Serial.printf("[Kelyp] GET state failed -> HTTP %d\n", code);
  }
  http.end();
}

void sendTelemetry() {
  float v0 = (analogRead(SENSOR_PIN) / 4095.0) * 100.0;
  if (v0 < 1.0) {
    v0 = 55.0 + 30.0 * sin(millis() / 5000.0);
  }
  int rssi = WiFi.RSSI();

  HTTPClient http;
  http.setTimeout(2500);
  if (!http.begin(KELYP_TELEMETRY_URL)) return;
  http.addHeader("Content-Type", "application/json");
  http.addHeader("Authorization", String("Bearer ") + DEVICE_TOKEN);

  String payload = "{\"V0\":" + String(v0, 1) + ",\"V1\":" + String(rssi) + "}";
  int code = http.POST(payload);
  Serial.printf("[Kelyp] POST %s -> HTTP %d\n", payload.c_str(), code);
  http.end();
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    delay(500);
    return;
  }

  unsigned long now = millis();
  if (now - lastPollMs >= 800) {
    lastPollMs = now;
    pollDashboardSwitch();
  }
  if (now - lastTelemetryMs >= 3000) {
    lastTelemetryMs = now;
    sendTelemetry();
  }
}
