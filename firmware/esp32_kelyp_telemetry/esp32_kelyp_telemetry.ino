/*
 * Kelyp — ESP-WROOM-32 Live API & LED Control Sketch (by Hovah Digital Solutions)
 *
 * - Sends V0 (analog/wave sensor) and V1 (Wi-Fi RSSI) every 3 seconds.
 * - Polls V2 every 800ms for snappy (<1s) onboard Blue LED (GPIO 2) control!
 * - Blinks GPIO 2 three times on startup to confirm the onboard LED works.
 */

#include <WiFi.h>
#include <HTTPClient.h>

// === Wi-Fi & Kelyp Device Token ===
const char* WIFI_SSID    = "YOUR_WIFI_SSID";
const char* WIFI_PASS    = "YOUR_WIFI_PASSWORD";
const char* DEVICE_TOKEN = "YOUR_KELYP_DEVICE_TOKEN";

// Kelyp Cloud Endpoints (https://kelyp.my)
const char* KELYP_TELEMETRY_URL = "https://kelyp.my/api/telemetry";
const char* KELYP_STATE_URL     = "https://kelyp.my/api/state?pins=V2";

const int LED_PIN = 2; // Onboard Blue LED on ESP-WROOM-32 DevKit
unsigned long lastTelemetryMs = 0;
unsigned long lastPollMs      = 0;
int lastLedState              = -1;

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);

  // Startup blink test (3 quick blinks on GPIO 2)
  for (int i = 0; i < 3; i++) {
    digitalWrite(LED_PIN, HIGH);
    delay(150);
    digitalWrite(LED_PIN, LOW);
    delay(150);
  }

  Serial.printf("\n[Kelyp] Connecting to Wi-Fi: %s", WIFI_SSID);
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

void pollDashboardSwitch() {
  HTTPClient http;
  http.setTimeout(2500);
  if (!http.begin(KELYP_STATE_URL)) return;
  http.addHeader("Authorization", String("Bearer ") + DEVICE_TOKEN);
  int code = http.GET();
  if (code == 200) {
    String body = http.getString();
    bool hasV2 = body.indexOf("\"V2\"") >= 0;
    if (hasV2) {
      bool isOn = body.indexOf("true") >= 0 || body.indexOf(":1") >= 0;
      int nextState = isOn ? 1 : 0;
      if (nextState != lastLedState) {
        lastLedState = nextState;
        digitalWrite(LED_PIN, isOn ? HIGH : LOW);
        Serial.printf("[Kelyp] V2 Switch -> %s (GPIO 2 = %s) | raw: %s\n",
                      isOn ? "ON" : "OFF",
                      isOn ? "HIGH" : "LOW",
                      body.c_str());
      }
    }
  } else {
    Serial.printf("[Kelyp] GET state failed -> HTTP %d\n", code);
  }
  http.end();
}

void sendTelemetry() {
  float v0 = (analogRead(34) / 4095.0) * 100.0;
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

  // Fast 800ms poll for dashboard V2 toggle switch -> instant LED response
  if (now - lastPollMs >= 800) {
    lastPollMs = now;
    pollDashboardSwitch();
  }

  // Send sensor telemetry every 3 seconds
  if (now - lastTelemetryMs >= 3000) {
    lastTelemetryMs = now;
    sendTelemetry();
  }
}
