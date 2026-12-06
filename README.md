# Kelyp Open-Source CLI & Firmware SDK

Official open-source CLI (`kelyp-cli`) and ESP32 Arduino firmware starter sketches for the **[Kelyp AIoT Platform](https://kelyp.my)**.

- **Platform:** https://kelyp.my
- **Docs & API Reference:** https://kelyp.my/docs
- **Telegram Community & Bot:** [@kelyp_aiot_bot](https://t.me/kelyp_aiot_bot)

## Repository Structure

```text
kelyp-sdk/
├── cli/                             # Kelyp IoT Agent CLI (TypeScript / Node.js)
│   ├── src/index.ts
│   ├── package.json
│   └── tsconfig.json
└── firmware/
    ├── esp32_gpio2_blink/           # Standalone GPIO2 LED sanity test
    └── esp32_kelyp_telemetry/       # Live HTTP REST telemetry + 800ms LED control
```

## 1. CLI Quick Start

```bash
cd cli
npm install && npm run build

# Save your Kelyp API key (generated in Account -> API keys)
node dist/index.js login --token YOUR_KELYP_TOKEN

# Compile a dashboard & firmware spec from natural language
node dist/index.js prompt "ESP32 smart fertigation with soil moisture V0 and pump V1"

# Run autonomous multi-step AIoT Agent Mode (FYP Solo+)
node dist/index.js agent "Flood monitoring with ultrasonic distance V0 and siren V2"

# Tail live MYT (UTC+8) telemetry in your terminal
node dist/index.js tail <project_id> V0
```

## 2. ESP32 Firmware Quick Start

1. Open `firmware/esp32_kelyp_telemetry/esp32_kelyp_telemetry.ino` in Arduino IDE or PlatformIO.
2. Replace `WIFI_SSID`, `WIFI_PASS`, and `DEVICE_TOKEN` with your Wi-Fi credentials and Kelyp project device token.
3. Upload to your **ESP-WROOM-32** DevKit — the sketch immediately streams `V0` + Wi-Fi RSSI (`V1`) to `https://kelyp.my/api/telemetry` every 3s and polls `V2` every 800ms for onboard GPIO2 LED control.

## License

MIT © 2026 [Hovah Digital Solutions](https://hovahdigitalsolutions.com)
