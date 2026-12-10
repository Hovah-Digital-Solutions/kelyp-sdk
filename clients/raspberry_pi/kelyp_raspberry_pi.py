#!/usr/bin/env python3
"""Raspberry Pi Kelyp telemetry/state client using only Python's stdlib."""

import argparse
import json
import os
from pathlib import Path
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _NoRedirect(HTTPRedirectHandler):
    """Authenticated requests must never be replayed to a redirect target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


DEFAULT_API_BASE = "https://api.kelyp.my"


class KelypClient:
    def __init__(self, token, api_base=DEFAULT_API_BASE, timeout=10.0):
        if not token.strip():
            raise ValueError("KELYP_DEVICE_TOKEN is required")
        parsed = urlsplit(api_base)
        if (parsed.scheme != "https" or not parsed.hostname
                or parsed.path not in ("", "/") or parsed.query or parsed.fragment
                or parsed.username or parsed.password):
            raise ValueError("api_base must be an HTTPS origin without credentials")
        self._open = build_opener(_NoRedirect()).open
        self._token = token
        self._base = api_base.rstrip("/")
        self._timeout = timeout

    def _request(self, path, payload=None):
        data = None
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
            "User-Agent": "kelyp-raspberry-pi/2.4.0",
        }
        method = "GET"
        if payload is not None:
            data = json.dumps(payload, allow_nan=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
            method = "POST"
        request = Request(
            self._base + path, data=data, headers=headers, method=method
        )
        try:
            with self._open(request, timeout=self._timeout) as response:
                body = response.read()
                return response.status, body
        except HTTPError as exc:
            status = exc.code
            exc.close()
            raise RuntimeError(f"Kelyp request failed: HTTP {status}") from None
        except (URLError, OSError):
            raise RuntimeError("Kelyp request failed: network error") from None

    def send_telemetry(self, payload):
        status, _ = self._request("/v1/telemetry", payload)
        return status

    def get_state(self, pin):
        if not _valid_pin(pin):
            raise ValueError("state pin must be V0 through V99")
        status, body = self._request("/v1/state?pins=" + quote(pin))
        try:
            state = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise RuntimeError("Kelyp state response was not valid JSON") from None
        if not isinstance(state, dict):
            raise RuntimeError("Kelyp state response was not an object")
        return status, state


def _valid_pin(pin):
    return (
        pin.startswith("V")
        and pin[1:].isdigit()
        and 0 <= int(pin[1:]) <= 99
    )


def read_cpu_temperature():
    """Return Raspberry Pi CPU temperature in Celsius, or None off Linux."""
    try:
        raw = Path("/sys/class/thermal/thermal_zone0/temp").read_text(
            encoding="ascii"
        )
        return round(int(raw.strip()) / 1000.0, 2)
    except (OSError, ValueError):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="send/poll once and exit")
    parser.add_argument(
        "--interval",
        type=float,
        default=float(os.environ.get("KELYP_INTERVAL_SECONDS", "10")),
    )
    parser.add_argument("--state-pin", default="V2")
    parser.add_argument(
        "--api-base", default=os.environ.get("KELYP_API_BASE", DEFAULT_API_BASE)
    )
    args = parser.parse_args()
    if args.interval <= 0:
        parser.error("--interval must be positive")
    if not _valid_pin(args.state_pin):
        parser.error("--state-pin must be V0 through V99")

    token = os.environ.get("KELYP_DEVICE_TOKEN", "")
    if not token.strip():
        print("Set KELYP_DEVICE_TOKEN in the environment", file=sys.stderr)
        return 2
    client = KelypClient(token, api_base=args.api_base)
    heartbeat = 0

    while True:
        heartbeat += 1
        payload = {"V1": heartbeat}
        temperature = read_cpu_temperature()
        if temperature is not None:
            payload["V0"] = temperature
        try:
            client.send_telemetry(payload)
            _, state = client.get_state(args.state_pin)
            print(
                json.dumps(
                    {
                        "telemetry": payload,
                        "state_pin": args.state_pin,
                        "state": state.get(args.state_pin),
                    },
                    separators=(",", ":"),
                )
            )
        except (RuntimeError, ValueError) as exc:
            print(str(exc).replace(token, "[redacted]"), file=sys.stderr)
            if args.once:
                return 1

        if args.once:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
