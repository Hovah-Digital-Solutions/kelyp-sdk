/*
 * NUCLEO-F103RB / Blue Pill STM32F103C8T6 + ESP-01 (ESP-AT firmware).
 * STM32duino Serial2: PA2 TX -> ESP RX, PA3 RX <- ESP TX, common GND.
 * Use a suitable 3.3 V supply and ESP-AT firmware with SSL capability.
 * V0 = PA0 raw ADC count, V1 = uptime seconds.
 */

#include <string.h>

HardwareSerial& ESP_SERIAL = Serial2;

const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char* DEVICE_TOKEN = "YOUR_KELYP_DEVICE_TOKEN";
const char* KELYP_TELEMETRY_PATH = "/v1/telemetry";
const unsigned long TELEMETRY_INTERVAL_MS = 5000;
unsigned long lastTelemetryMs = 0;

// Single connection, active receive: +IPD,<length>:<socket bytes>.
// Configure CIPMUX=0, CIPRECVMODE=0, CIPDINFO=0 on compatible ESP-AT first.
// Control replies and bounded HTTP parser state survive SEND OK/status waits.
const unsigned int MAX_IPD_PAYLOAD = 4096;
const unsigned int MAX_STATUS_LINE = 128;
const unsigned int MAX_HTTP_HEADERS = 1024;
String espResponse;
String ipdPrefix;
String ipdDigits;
unsigned int ipdRemaining = 0;
int ipdMode = 0;  // 0: control/prefix, 1: length, 2: exact payload byte count
bool decoderError = false;
String httpStatusLine;
String httpTail;
unsigned int httpHeaderBytes = 0;
int httpStatus = -1;
bool httpHeadersDone = false;

void resetResponse() {
  espResponse = "";
  ipdPrefix = "";
  ipdDigits = "";
  ipdRemaining = 0;
  ipdMode = 0;
  decoderError = false;
  httpStatusLine = "";
  httpTail = "";
  httpHeaderBytes = 0;
  httpStatus = -1;
  httpHeadersDone = false;
}

void feedHttp(char byte) {
  if (httpHeadersDone) return;  // Never parse a second status from the body.
  if (httpHeaderBytes >= MAX_HTTP_HEADERS) {
    decoderError = true;
    return;
  }
  ++httpHeaderBytes;
  httpTail += byte;
  if (httpTail.length() > 4) httpTail.remove(0, httpTail.length() - 4);
  if (httpStatus < 0) {
    if (httpStatusLine.length() >= MAX_STATUS_LINE) {
      decoderError = true;
      return;
    }
    httpStatusLine += byte;
    if (httpStatusLine.endsWith("\r\n")) {
      if (httpStatusLine.length() < strlen("HTTP/1.1 200 \r\n") ||
          (!httpStatusLine.startsWith("HTTP/1.0 ") &&
           !httpStatusLine.startsWith("HTTP/1.1 ")) ||
          httpStatusLine[12] != ' ') {
        decoderError = true;
        return;
      }
      for (int i = 9; i < 12; ++i) {
        if (httpStatusLine[i] < '0' || httpStatusLine[i] > '9') {
          decoderError = true;
          return;
        }
      }
      httpStatus = httpStatusLine.substring(9, 12).toInt();
    }
  }
  if (httpTail == "\r\n\r\n") httpHeadersDone = true;
}

void appendControl(const String& text) {
  espResponse += text;
  if (espResponse.length() > 256) espResponse.remove(0, espResponse.length() - 256);
}

void feedAt(char byte) {
  if (decoderError) return;
  if (ipdMode == 2) {
    feedHttp(byte);
    if (--ipdRemaining == 0) ipdMode = 0;
    return;
  }
  if (ipdMode == 1) {
    if (byte >= '0' && byte <= '9' && ipdDigits.length() < 4) {
      ipdDigits += byte;
    } else if (byte == ':' && ipdDigits.length() > 0) {
      const unsigned int length = ipdDigits.toInt();
      if (length < 1 || length > MAX_IPD_PAYLOAD) {
        decoderError = true;
        return;
      }
      ipdRemaining = length;
      ipdMode = 2;
    } else {
      decoderError = true;
    }
    return;
  }
  const char* prefix = "+IPD,";
  if (byte == prefix[ipdPrefix.length()]) {
    ipdPrefix += byte;
    if (ipdPrefix == prefix) {
      ipdPrefix = "";
      ipdDigits = "";
      ipdMode = 1;
    }
  } else {
    if (ipdPrefix == "+IPD") {
      decoderError = true;
      return;
    }
    appendControl(ipdPrefix);
    ipdPrefix = byte == '+' ? "+" : "";
    if (ipdPrefix.length() == 0) appendControl(String(byte));
  }
}

bool pollEsp() {
  bool received = false;
  for (unsigned int i = 0; i < 64 && ESP_SERIAL.available(); ++i) {
    feedAt(static_cast<char>(ESP_SERIAL.read()));
    received = true;
  }
  return received;
}

bool waitFor(const char* marker, unsigned long timeoutMs) {
  const unsigned long started = millis();
  while (millis() - started < timeoutMs) {
    if (decoderError) return false;
    const int position = espResponse.indexOf(marker);
    if (position >= 0) {
      const unsigned int end = position + strlen(marker);
      espResponse.remove(0, end);
      return true;
    }
    if (espResponse.indexOf("ERROR") >= 0 || espResponse.indexOf("FAIL") >= 0) {
      return false;
    }
    if (!pollEsp()) delay(1);
  }
  return false;
}

bool readHttpStatusOk(unsigned long timeoutMs) {
  const unsigned long started = millis();
  while (millis() - started < timeoutMs) {
    if (decoderError) return false;
    if (httpHeadersDone && ipdMode == 0 && ipdPrefix.length() == 0) {
      const int status = httpStatus;
      return status >= 200 && status < 300;
    }
    if (espResponse.indexOf("ERROR") >= 0 || espResponse.indexOf("FAIL") >= 0) {
      return false;
    }
    if (!pollEsp()) delay(1);
  }
  return false;
}

bool sendCommand(const String& command, const char* marker,
                 unsigned long timeoutMs = 3000) {
  resetResponse();
  while (ESP_SERIAL.available()) ESP_SERIAL.read();
  ESP_SERIAL.print(command);
  ESP_SERIAL.print("\r\n");
  return waitFor(marker, timeoutMs);
}

bool connectKelyp() {
  // Certificate verification depends on the ESP-AT SSL configuration.
  return sendCommand("AT+CIPSTART=\"SSL\",\"api.kelyp.my\",443", "CONNECT", 10000);
}

bool postTelemetry(const String& payload) {
  String request = "POST ";
  request += KELYP_TELEMETRY_PATH;
  request += " HTTP/1.1\r\nHost: api.kelyp.my\r\nAuthorization: Bearer ";
  request += DEVICE_TOKEN;
  request += "\r\nContent-Type: application/json\r\nContent-Length: ";
  request += String(payload.length());
  request += "\r\nConnection: close\r\n\r\n";
  request += payload;

  String sendCommandLine = "AT+CIPSEND=";
  sendCommandLine += String(request.length());
  if (!sendCommand(sendCommandLine, ">")) return false;
  ESP_SERIAL.print(request);
  if (!waitFor("SEND OK", 7000)) return false;
  const bool accepted = readHttpStatusOk(7000);
  sendCommand("AT+CIPCLOSE", "CLOSED", 2000);
  return accepted;
}

void setup() {
  Serial.begin(115200);
  ESP_SERIAL.begin(115200);
  delay(1500);
  sendCommand("AT", "OK");
  sendCommand("AT+CWMODE=1", "OK");
  String join = "AT+CWJAP=\"";
  join += WIFI_SSID;
  join += "\",\"";
  join += WIFI_PASS;
  join += "\"";
  if (sendCommand(join, "WIFI GOT IP", 20000)) {
    Serial.println("[Kelyp] ESP-01 joined Wi-Fi");
  } else {
    Serial.println("[Kelyp] ESP-01 Wi-Fi join failed");
  }
}

void loop() {
  const unsigned long now = millis();
  if (now - lastTelemetryMs < TELEMETRY_INTERVAL_MS) return;
  lastTelemetryMs = now;

  const String payload = "{\"V0\":" + String(analogRead(PA0)) +
                         ",\"V1\":" + String(now / 1000UL) + "}";
  bool sent = false;
  if (connectKelyp()) {
    sent = postTelemetry(payload);
  }
  Serial.print("[Kelyp] telemetry ");
  Serial.println(sent ? "sent" : "failed");
  delay(100);
}
