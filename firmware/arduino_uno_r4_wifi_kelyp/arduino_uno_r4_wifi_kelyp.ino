/*
 * Arduino Uno R4 WiFi direct Kelyp HTTPS example (WiFiS3, no HTTP library).
 * V0 = A0 raw ADC count, V1 = Wi-Fi RSSI, V2 = LED_BUILTIN control.
 */

#include <WiFiS3.h>
#include <ArduinoJson.h>  // Install ArduinoJson 7 via Library Manager.
#include <string.h>

const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char* DEVICE_TOKEN = "YOUR_KELYP_DEVICE_TOKEN";
const char* KELYP_HOST = "api.kelyp.my";
const char* KELYP_TELEMETRY_PATH = "/v1/telemetry";
const char* KELYP_STATE_PATH = "/v1/state?pins=V2";

unsigned long lastTelemetryMs = 0;
unsigned long lastPollMs = 0;
int lastLedState = -1;

int httpRequest(const char* method, const char* path, const String& payload,
                String& response) {
  WiFiSSLClient client;
  response = "";
  if (!client.connect(KELYP_HOST, 443)) return -1;

  client.print(method);
  client.print(" ");
  client.print(path);
  client.println(" HTTP/1.1");
  client.print("Host: ");
  client.println(KELYP_HOST);
  client.print("Authorization: Bearer ");
  client.println(DEVICE_TOKEN);
  client.println("Accept: application/json");
  client.println("Connection: close");
  if (payload.length() > 0) {
    client.println("Content-Type: application/json");
    client.print("Content-Length: ");
    client.println(payload.length());
  }
  client.println();
  if (payload.length() > 0) client.print(payload);

  const size_t MAX_RESPONSE_BYTES = 8192;
  const unsigned long RESPONSE_DEADLINE_MS = 10000;
  const unsigned long startedMs = millis();
  unsigned long lastReadMs = startedMs;
  bool responseTooLarge = false;
  while (millis() - startedMs < RESPONSE_DEADLINE_MS) {
    while (client.available()) {
      if (response.length() >= MAX_RESPONSE_BYTES) {
        responseTooLarge = true;
        break;
      }
      response += static_cast<char>(client.read());
      lastReadMs = millis();
    }
    if (responseTooLarge || (!client.connected() && !client.available())) break;
    if (millis() - lastReadMs >= 2000) break;
  }
  client.stop();
  if (responseTooLarge || millis() - startedMs >= RESPONSE_DEADLINE_MS) return -2;

  const int firstSpace = response.indexOf(' ');
  if (firstSpace < 0) return -1;
  return response.substring(firstSpace + 1, firstSpace + 4).toInt();
}

bool parseV2(const String& response) {
  const int bodyStart = response.indexOf("\r\n\r\n");
  if (bodyStart < 0) return false;
  const String body = response.substring(bodyStart + 4);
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
  const String payload = "{\"V0\":" + String(analogRead(A0)) +
                         ",\"V1\":" + String(WiFi.RSSI()) + "}";
  String response;
  const int status = httpRequest("POST", KELYP_TELEMETRY_PATH, payload, response);
  Serial.print("[Kelyp] telemetry HTTP ");
  Serial.println(status);
}

void pollDashboardSwitch() {
  String response;
  const int status = httpRequest("GET", KELYP_STATE_PATH, "", response);
  if (status == 200 && response.indexOf("\"V2\"") >= 0) {
    const int nextState = parseV2(response) ? 1 : 0;
    if (nextState != lastLedState) {
      lastLedState = nextState;
      digitalWrite(LED_BUILTIN, nextState ? HIGH : LOW);
      Serial.print("[Kelyp] V2 -> ");
      Serial.println(nextState);
    }
  } else {
    Serial.print("[Kelyp] state HTTP ");
    Serial.println(status);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_BUILTIN, OUTPUT);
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
