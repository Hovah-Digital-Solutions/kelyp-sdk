/*
 * Heltec WiFi LoRa 32 V3 (ESP32-S3 + SX1262), RadioLib 7.1.2 API.
 * Select AS923-1 or AS923-2 below, then provision a LoRaWAN 1.1 OTAA device.
 * Uplink payload is flat virtual-pin JSON on FPort 1 every five minutes.
 *
 * The node does not call Kelyp directly. Configure an LNS integration to send
 * the decoded flat object to https://api.kelyp.my/v1/telemetry with a device
 * bearer token. /v1/state downlink integration is intentionally not included.
 * Persist nonces/session state for production; resetting DevNonces is lab-only.
 */

#include <RadioLib.h>

#define KELYP_AS923_SUB_PLAN 1  // Set to 1 for AS923-1 or 2 for AS923-2.

#if KELYP_AS923_SUB_PLAN == 1
const LoRaWANBand_t* KELYP_REGION = &AS923;
#elif KELYP_AS923_SUB_PLAN == 2
const LoRaWANBand_t* KELYP_REGION = &AS923_2;
#else
#error "KELYP_AS923_SUB_PLAN must be 1 or 2"
#endif

// Heltec V3: NSS=8, DIO1=14, RST=12, BUSY=13; SPI SCK=9, MISO=11, MOSI=10.
SX1262 radio = new Module(8, 14, 12, 13);
LoRaWANNode node(&radio, KELYP_REGION, 0);

// Replace all provisioning placeholders before joining. Never commit real keys.
uint64_t joinEUI = 0x0000000000000000ULL;  // JoinEUI may be zero for some LNS labs.
uint64_t devEUI = 0x0000000000000000ULL;
uint8_t nwkKey[16] = {0};
uint8_t appKey[16] = {0};

const uint32_t UPLINK_INTERVAL_SECONDS = 5UL * 60UL;

bool allZero(const uint8_t* value, size_t length) {
  for (size_t i = 0; i < length; i++) {
    if (value[i] != 0) return false;
  }
  return true;
}

void haltWith(const char* message, int16_t state) {
  Serial.print(message);
  Serial.print(" (RadioLib ");
  Serial.print(state);
  Serial.println(")");
  while (true) delay(1000);
}

void setup() {
  Serial.begin(115200);
  delay(1000);
  if (devEUI == 0 || allZero(nwkKey, sizeof(nwkKey)) ||
      allZero(appKey, sizeof(appKey))) {
    Serial.println("Provision devEUI, nwkKey and appKey before joining");
    while (true) delay(1000);
  }

  SPI.begin(9, 11, 10, 8);
  int16_t state = radio.begin();
  if (state != RADIOLIB_ERR_NONE) haltWith("Radio init failed", state);

  state = node.beginOTAA(joinEUI, devEUI, nwkKey, appKey);
  if (state != RADIOLIB_ERR_NONE) haltWith("OTAA setup failed", state);
  state = node.activateOTAA();
  if (state != RADIOLIB_LORAWAN_NEW_SESSION) haltWith("OTAA join failed", state);
  Serial.print("Joined AS923-");
  Serial.println(KELYP_AS923_SUB_PLAN);
}

void loop() {
  // V0 = ADC GPIO1 raw sample, V1 = boot/uplink heartbeat.
  static uint32_t heartbeat = 0;
  heartbeat++;
  char payload[64];
  const int length = snprintf(payload, sizeof(payload), "{\"V0\":%u,\"V1\":%lu}",
                              analogRead(1),
                              static_cast<unsigned long>(heartbeat));
  if (length <= 0 || length >= static_cast<int>(sizeof(payload))) {
    Serial.println("Payload encoding failed");
    delay(UPLINK_INTERVAL_SECONDS * 1000UL);
    return;
  }

  const int16_t state = node.sendReceive(
      reinterpret_cast<uint8_t*>(payload), static_cast<size_t>(length), 1);
  if (state < RADIOLIB_ERR_NONE) {
    Serial.print("Uplink failed (RadioLib ");
    Serial.print(state);
    Serial.println(")");
  } else {
    Serial.println("Uplink complete");
  }
  delay(UPLINK_INTERVAL_SECONDS * 1000UL);
}
