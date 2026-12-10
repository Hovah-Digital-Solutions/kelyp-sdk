# Kelyp Open-Source CLI & Firmware SDK

Official open-source CLI (`kelyp-cli`), board firmware/client examples, and USB-serial gateway for the **[Kelyp AIoT Platform](https://kelyp.my)**.

- **Platform:** https://kelyp.my
- **Docs & API Reference:** https://kelyp.my/docs
- **Board catalog:** [`boards/README.md`](boards/README.md)
- **Telegram Community & Bot:** [@kelyp_aiot_bot](https://t.me/kelyp_aiot_bot)

## Repository Structure

```text
kelyp-sdk/
├── boards/                 # Exact board/adapter matrix and machine-readable catalog
├── cli/                    # Kelyp IoT Agent CLI (TypeScript / Node.js)
├── clients/raspberry_pi/   # Standard-library Python telemetry/state client
├── firmware/               # Direct network, LoRaWAN, UART, and serial examples
├── gateway/                # USB NDJSON -> Kelyp HTTPS gateway (Python + pyserial)
└── tests/                  # Standard-library unittest suite with fake serial/HTTP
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

## 2. Choose a Board Example

The [university board catalog](boards/README.md) maps exact models to transport, adapter, example path, official source, and verification status. It includes:

- ESP32, ESP32-S3, ESP32-C3, and NodeMCU ESP8266.
- Arduino Uno R4 WiFi over WiFiS3; Uno R3/Nano/Mega over USB serial.
- BBC micro:bit V1/V2 over USB serial or Elecfreaks IoT:bit UART.
- Raspberry Pi Pico W/Pico 2 W over Wi-Fi; non-W Pico over USB serial.
- Raspberry Pi Zero 2 W, Raspberry Pi 4 Model B, and Raspberry Pi 5 using a Python standard-library client.
- STM32 NUCLEO-F103RB and Blue Pill STM32F103C8T6 with ESP-01 AT firmware.
- Heltec WiFi LoRa 32 V3 using RadioLib OTAA with selectable AS923-1/AS923-2.

Direct HTTP examples target `https://api.kelyp.my` and use `POST /v1/telemetry` for flat virtual-pin JSON; examples with actuator polling use `GET /v1/state`. Authentication is `Authorization: Bearer <KELYP_DEVICE_TOKEN>`. Do not commit real Wi-Fi credentials, device tokens, or LoRaWAN keys.

For example, open `firmware/esp32_kelyp_telemetry/esp32_kelyp_telemetry.ino`, replace the three placeholders, install ArduinoJson 7, select the matching ESP32-family board, and upload. Other examples have adapter and library notes in their source and in `boards/README.md`.

**Verification boundary:** repository checks are static and host-side only. No example has been hardware-in-the-loop, firmware-toolchain, radio, or live-API verified in this repository. Check pinout, power, adapter firmware, TLS configuration, and regional radio rules before use.

## 3. Non-WiFi Boards: USB Serial Gateway

Arduino Uno/Nano/Mega, micro:bit, and non-W Pico producers emit newline-delimited JSON such as:

```json
{"V0":512,"V1":42}
```

Install the gateway dependency, provide the device token through the environment, and attach the correct serial port:

```bash
python -m pip install -r gateway/requirements.txt
export KELYP_DEVICE_TOKEN='replace-with-your-device-token'
python gateway/kelyp_serial_gateway.py --port /dev/ttyUSB0 --baud 115200
```

On Windows, set `$env:KELYP_DEVICE_TOKEN` in PowerShell and pass `--port COM5` (or the assigned port). The gateway validates `V0`–`V99` flat JSON, retries transient HTTP failures with bounded backoff, and never logs the token or echoes input lines. See [`gateway/README.md`](gateway/README.md) for protocol and retry details. This path is telemetry-only; it does not return `/v1/state` commands to the board.

## 4. Raspberry Pi Python Client

```bash
export KELYP_DEVICE_TOKEN='replace-with-your-device-token'
python clients/raspberry_pi/kelyp_raspberry_pi.py --once --state-pin V2
```

The client uses only the Python standard library. Both host Python clients require an HTTPS origin and refuse authenticated redirects (including same-origin redirects); there is no plaintext localhost override. It sends CPU temperature (when available) and a heartbeat, then prints the selected state value. Omit `--once` for periodic operation; `--interval` controls the period.

## 5. Validate Changes

```bash
python -m unittest discover -s tests -v
python -m compileall -q gateway clients tests
cd cli && npm ci && npm run build
```

Tests use fake serial ports, fake HTTPS transport with real urllib redirect handling, and fake micro:bit UART/clock modules; they require neither hardware nor network access. C++ example checks are source/static contracts only; Python firmware syntax checks use CPython, not a MicroPython toolchain. CI runs the same Python tests, bytecode compilation, and CLI build.

## License

MIT © 2026 [Hovah Digital Solutions](https://hovahdigitalsolutions.com)
