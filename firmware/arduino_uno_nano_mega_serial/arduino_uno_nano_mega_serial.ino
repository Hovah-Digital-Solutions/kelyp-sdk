/*
 * Arduino Uno R3 / Nano (ATmega328P) / Mega 2560 Rev3.
 * Emits only gateway-compatible NDJSON on USB Serial at 115200 baud.
 * V0 = A0 raw ADC count, V1 = uptime in seconds.
 * Run gateway/kelyp_serial_gateway.py on the attached computer.
 */

const uint8_t SENSOR_PIN = A0;
const unsigned long SEND_INTERVAL_MS = 3000;
unsigned long lastSentMs = 0;

void setup() {
  Serial.begin(115200);
}

void loop() {
  const unsigned long now = millis();
  if (now - lastSentMs < SEND_INTERVAL_MS) return;
  lastSentMs = now;

  const unsigned int sample = analogRead(SENSOR_PIN);
  char payload[80];
  snprintf(payload, sizeof(payload), "{\"V0\":%u,\"V1\":%lu}",
           sample, now / 1000UL);
  Serial.println(payload);
}
