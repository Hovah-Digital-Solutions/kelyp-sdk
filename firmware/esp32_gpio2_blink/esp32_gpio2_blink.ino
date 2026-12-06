// Standalone ESP32 GPIO 2 LED test. No Wi-Fi or external libraries.
const int LED_PIN = 2;

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  Serial.println("ESP32 GPIO2 blink test started");
}

void loop() {
  digitalWrite(LED_PIN, HIGH);
  Serial.println("GPIO2 HIGH");
  delay(500);
  digitalWrite(LED_PIN, LOW);
  Serial.println("GPIO2 LOW");
  delay(500);
}
