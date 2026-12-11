# Kelyp SDK Defensive Security Testing Plan

Date: 2026-12-11 (Asia/Kuala_Lumpur)

## Scope and rules

This plan covers the board catalog, host Python clients, USB serial gateway and embedded examples. Tests are local/host-side with fake serial, UART and HTTP adapters plus harmless unauthenticated API status checks. No real tokens, radio transmissions, hardware attacks, brute force, exploitation or payment traffic are used.

## Assets and trust boundaries

- Device tokens, Wi-Fi credentials and LoRaWAN keys must never enter git or logs.
- `https://api.kelyp.my/v1/*` is the device API origin; the website origin is not a substitute.
- Serial/UART bytes, HTTP redirects, JSON values, HTTP status lines and adapter framing are hostile inputs.
- Pico TLS trust requires a provisioned CA bundle and hostname verification. C++/MicroPython examples are not hardware-verified.
- LoRaWAN frequency plan, OTAA nonce/session persistence and the LNS integration are deployment responsibilities.

## Attack cases and expected defenses

| Attack scenario | Expected result | Evidence |
|---|---|---|
| Authenticated redirect to another origin | Refuse redirect; never forward bearer token | Host redirect tests |
| Plain HTTP API base or embedded URL credentials | Reject configuration | Host client tests |
| Oversized serial line without newline | Bound reads, drain to delimiter, resume | Serial gateway tests |
| Huge integer, malformed JSON or nested input | Skip safely without terminating forwarding | Decoder regression tests |
| Connection reset/abort or retryable HTTP failure | Bounded retry with sanitized errors | Gateway retry tests |
| Fragmented/coalesced ESP-AT `+IPD` frames | Decode exact lengths and preserve parser state | 16 framing regressions |
| Fake HTTP 200 text after a 401/500 body | Never report success; parse only initial status and require 2xx | Fake UART tests |
| `V2:10`, `V2: 1`, malformed or missing state | Exact typed JSON handling; no prefix match | ArduinoJson contract checks |
| Unbounded Uno R4 response/trickling peer | 8192-byte cap and 10-second absolute deadline | Static contract checks |
| Pico without CA/TLS support | Fail closed; no insecure `urequests` fallback | TLS contract checks and documented prerequisite |
| Wrong frontend `/v1` origin | Use `api.kelyp.my`; no redirect dependency | Live status checks and catalog tests |

## Verification performed

- `python -m unittest discover -s tests -q`: **67 tests passed**, no skips.
- `python -m compileall -q gateway clients tests`: passed.
- `npm --prefix cli run build`: passed.
- `git diff HEAD^ HEAD --check`: passed.
- Live unauthenticated `https://api.kelyp.my/v1/state?pins=V2`: `401`.
- Live unauthenticated GET `https://api.kelyp.my/v1/telemetry`: `405` (POST required).

The 67 tests are host/static verification. They do not establish Arduino/STM32 compilation, MicroPython-device execution, physical serial/UART behavior, TLS interoperability, LoRaWAN join, or live authenticated API acceptance.

## Remaining release gates

1. Compile each embedded example with its pinned board core/library versions; record failures separately from host checks.
2. Test one device per transport with a lab token, including TLS CA rotation and reconnect behavior.
3. Verify ESP-AT receive-mode configuration and current/power requirements on actual adapters.
4. Test LoRaWAN OTAA session persistence, AS923-1/AS923-2 selection and LNS-to-Kelyp authentication in a lab.
5. Keep production credentials out of examples, CI logs, issue reports and screenshots; rotate any exposed token immediately.

## Incident response

Disable the affected example or gateway, preserve sanitized logs, rotate exposed device credentials, verify API origin/TLS settings, rerun the complete host suite, and only then restore the lab integration. Do not claim hardware recovery from host tests alone.
