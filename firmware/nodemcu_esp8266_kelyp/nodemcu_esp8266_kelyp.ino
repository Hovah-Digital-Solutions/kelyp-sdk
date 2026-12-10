/*
 * NodeMCU 1.0 (ESP-12E) direct Kelyp HTTPS example.
 * V0 = A0 raw ADC count, V1 = Wi-Fi RSSI, V2 = onboard LED (active LOW).
 *
 * Lab only: setInsecure() avoids a CA-bundle provisioning step. Replace it
 * with setCACert()/time validation before deployment; see boards/README.md.
 */

#include <ESP8266WiFi.h>
#include <ESP8266HTTPClient.h>
#include <WiFiClientSecure.h>
#include <ArduinoJson.h>  // Install ArduinoJson 7 via Library Manager.
#include <string.h>

const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char* DEVICE_TOKEN = "YOUR_KELYP_DEVICE_TOKEN";
const char* KELYP_TELEMETRY_URL = "https://api.kelyp.my/v1/telemetry";
const char* KELYP_STATE_URL = "https://api.kelyp.my/v1/state?pins=V2";

WiFiClientSecure secureClient;
unsigned long lastTelemetryMs = 0;
unsigned long lastPollMs = 0;
int lastLedState = -1;

bool responseV2IsOn(const String& body) {
  // ArduinoJson 7: compare complete typed values, never text prefixes (10 != 1).
  JsonDocument document;
  if (deserializeJson(document, body)) return false;
  JsonVariantConst value = document["V2"];
  if (value.is<bool>()) return value.as<bool>();
  if (value.is<int>()) return value.as<int>() == 1;
  const char* text = value.as<const char*>();
  return text != nullptr && (strcmp(text, "on") == 0 || strcmp(text, "true") == 0);
}

void sendTelemetry() {
  HTTPClient http;
  http.setTimeout(3000);
  if (!http.begin(secureClient, KELYP_TELEMETRY_URL)) return;
  http.addHeader("Authorization", String("Bearer ") + DEVICE_TOKEN);
  http.addHeader("Content-Type", "application/json");
  const String payload = "{\"V0\":" + String(analogRead(A0)) +
                         ",\"V1\":" + String(WiFi.RSSI()) + "}";
  const int status = http.POST(payload);
  Serial.printf("[Kelyp] telemetry HTTP %d\n", status);
  http.end();
}

void pollDashboardSwitch() {
  HTTPClient http;
  http.setTimeout(3000);
  if (!http.begin(secureClient, KELYP_STATE_URL)) return;
  http.addHeader("Authorization", String("Bearer ") + DEVICE_TOKEN);
  const int status = http.GET();
  if (status == 200) {
    const String body = http.getString();
    if (body.indexOf("\"V2\"") >= 0) {
      const int nextState = responseV2IsOn(body) ? 1 : 0;
      if (nextState != lastLedState) {
        lastLedState = nextState;
        digitalWrite(LED_BUILTIN, nextState ? LOW : HIGH);
        Serial.printf("[Kelyp] V2 -> %d\n", nextState);
      }
    }
  } else {
    Serial.printf("[Kelyp] state HTTP %d\n", status);
  }
  http.end();
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_BUILTIN, OUTPUT);
  digitalWrite(LED_BUILTIN, HIGH);
  secureClient.setInsecure();
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print('.');
  }
  Serial.println("\n[Kelyp] Wi-Fi connected");
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    delay(500);
    return;
  }
  const unsigned long now = millis();
  if (now - lastTelemetryMs >= 3000) {
    lastTelemetryMs = now;
    sendTelemetry();
  }
  if (now - lastPollMs >= 800) {
    lastPollMs = now;
    pollDashboardSwitch();
  }
}
