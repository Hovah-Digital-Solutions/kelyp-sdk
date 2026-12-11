# USB serial to Kelyp gateway

`kelyp_serial_gateway.py` lets a non-WiFi board publish telemetry through a tethered computer. The board writes one flat JSON object per line; the gateway validates it and sends `POST <KELYP_API_BASE>/v1/telemetry` with an Authorization bearer header.

This is a **one-way telemetry adapter**. It does not poll `/v1/state` or return actuator commands to the board.

## Install and run

Python 3.9+ is recommended. Only `pyserial` is external; HTTP, JSON, retry, and argument handling use the standard library.

```bash
python -m pip install -r gateway/requirements.txt
export KELYP_DEVICE_TOKEN='replace-with-your-device-token'
# Optional; defaults to https://api.kelyp.my. Do not include /v1/telemetry.
export KELYP_API_BASE='https://api.kelyp.my'
python gateway/kelyp_serial_gateway.py --port /dev/ttyUSB0 --baud 115200
```

On Windows, set the environment variable in the current shell and use the assigned COM port:

```powershell
$env:KELYP_DEVICE_TOKEN = 'replace-with-your-device-token'
python gateway/kelyp_serial_gateway.py --port COM5 --baud 115200
```

`--api-base` / `KELYP_API_BASE` must be an HTTPS origin (optional port, no path beyond `/`, credentials, query, or fragment). Plain HTTP is rejected, including localhost; there is no insecure test override. All authenticated redirects are refused, even to the same origin: configure the final HTTPS origin explicitly. Default certificate verification remains enabled.

Do not use the API-token CLI login here: this adapter requires the **device** token in `KELYP_DEVICE_TOKEN`. It never prints the token, puts it in a URL, or echoes input lines.

## Serial wire format (NDJSON)

Each UTF-8 line must be a non-empty object with keys `V0` through `V99` and string, Boolean, or finite-number values:

```json
{"V0":23.75,"V1":1}
{"V2":true,"V10":"ready"}
```

Unknown keys, nested arrays/objects, `null`, duplicate keys, non-finite numbers, invalid UTF-8, blank lines, decoder resource-limit failures, and lines over 16 KiB (including the delimiter) are rejected. Ingestion uses reads of at most 1 KiB and buffers at most 16 KiB; oversized records are drained through their newline before the next record is accepted. Fragmented records are reassembled before validation. Invalid input is counted and skipped without being echoed. The example sketches avoid boot logs on the data serial port so every line remains valid NDJSON.

## Retry and failure behavior

- Defaults to four total attempts per valid line, with delays of 0.25, 0.5, 1.0 seconds (bounded at 2.0 seconds by default).
- Retries network errors (including connection resets/aborts and socket `OSError`), HTTP 408, 425, 429, and 5xx responses. Network exception messages and response bodies are never logged.
- Does not retry redirects or other HTTP 4xx responses.
- Stops retrying at the configured attempt/delay bounds and continues with later serial lines.
- Tune with `--timeout`, `--max-attempts`, `--initial-backoff`, and `--max-backoff`.
- Reads serial in blocking mode, so an idle sensor does not cause a busy loop. EOF/disconnection closes the gateway and prints aggregate counters only.

## Test without hardware or network

The test suite uses fake serial input and fake HTTP responses; it does not open a COM port or contact Kelyp. `test_review_regressions.py` also executes urllib's real redirect handling with a fake HTTPS transport and checks resource errors, bounded serial reads/draining, and network retry bounds:

```bash
python -m unittest discover -s tests -v
```

Board-side producers are listed in [`boards/catalog.json`](../boards/catalog.json), including Arduino Uno/Nano/Mega, micro:bit V1/V2, and non-W Raspberry Pi Pico.
