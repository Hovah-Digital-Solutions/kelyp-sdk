# Kelyp SDK Changelog

## v2.3.0 — 6 Dec 2026
- **Initial Public Release (`Hovah-Digital-Solutions/kelyp-sdk`):** Extracted Kelyp CLI and sanitized ESP32 firmware starter sketches into a dedicated public MIT-licensed repository.
- **Kelyp Agent CLI (`cli/`):** Supports `login --token`, `prompt`, `agent`, `tail` (MYT UTC+8), and `feature-request` routed to `@kelyp_aiot_bot`.
- **ESP32 Firmware Sketches (`firmware/`):**
  - `esp32_gpio2_blink`: Standalone GPIO2 hardware sanity sketch.
  - `esp32_kelyp_telemetry`: HTTPS REST telemetry (`POST https://kelyp.my/api/telemetry`) + 800ms virtual-pin polling (`GET https://kelyp.my/api/state?pins=V2`) for instant GPIO2 LED control.
- **Governance & Protection:** Added `CODEOWNERS` (`* @hovahyii`), structured PR & Issue templates, automated `needs-admin-approval` triage workflow, and protected `main` branch rules requiring admin approval.
