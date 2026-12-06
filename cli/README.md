# Kelyp Agent CLI (`kelyp-cli`)

Terminal companion for **Kelyp IoT Platform** (`kelyp.my`). Available on **FYP Solo (RM15)** and above.

## Quick Start

```bash
cd cli
npm install && npm run build
# 1. Generate your token at https://kelyp.my/billing#cli-token
#    (Profile Menu -> My Kelyp Pass -> API & CLI Access -> Create)
node dist/index.js login --token YOUR_KELYP_TOKEN
node dist/index.js agent "ESP32 smart fertigation with soil moisture V0 and pump V1"
node dist/index.js tail <project_id> V0
node dist/index.js feature-request "LoRaWAN Gateway Support" "Add TTN webhook template"
```
