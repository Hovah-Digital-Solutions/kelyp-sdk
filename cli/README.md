# Kelyp Agent CLI (`kelyp-cli`)

Terminal companion for **Kelyp IoT Platform** (`kelyp.my`). Available on **FYP Solo (RM15)** and above.

## Quick Start

```bash
cd cli
npm install && npm run build
# 1. Generate your token at https://kelyp.my/billing#cli-token
#    (Profile Menu -> My Kelyp Pass -> API & CLI Access -> Create)
node dist/index.js login --token YOUR_KELYP_TOKEN
node dist/index.js agent "Pico W flood monitor with distance V0 and siren V2"
node dist/index.js tail <project_id> V0
node dist/index.js feature-request "LoRaWAN Gateway Support" "Add TTN webhook template"
```

The CLI is not limited to ESP32 prompts. For ready-to-edit firmware/client examples across ESP32, ESP8266, Arduino, micro:bit, Pico, Raspberry Pi, STM32, and LoRaWAN adapters, see [`../boards/README.md`](../boards/README.md). Non-WiFi boards can publish through [`../gateway/README.md`](../gateway/README.md).

The CLI login token and the device token used by firmware/gateway examples are separate credentials. Keep both out of source control.
