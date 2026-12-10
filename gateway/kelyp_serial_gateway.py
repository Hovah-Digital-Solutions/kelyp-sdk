#!/usr/bin/env python3
"""Forward flat Kelyp virtual-pin NDJSON from a USB serial device."""

import argparse
import json
import math
import os
import re
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Union
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _NoRedirect(HTTPRedirectHandler):
    """Authenticated requests must never be replayed to a redirect target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


DEFAULT_API_BASE = "https://api.kelyp.my"
DEFAULT_MAX_LINE_BYTES = 16 * 1024
PIN_PATTERN = re.compile(r"^V(?:[0-9]|[1-9][0-9])$")


class TelemetryValidationError(ValueError):
    """A serial line is not safe, flat Kelyp virtual-pin JSON."""


class KelypRequestError(RuntimeError):
    """An HTTP request failed without exposing credentials or response data."""


def redact_secret(text: str, secret: str) -> str:
    """Remove a credential before an error reaches a terminal or log."""
    if secret:
        return text.replace(secret, "[redacted]")
    return text


def _reject_constant(value: str) -> None:
    raise TelemetryValidationError(f"non-finite number {value} is not allowed")


def _unique_object(pairs: Any) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise TelemetryValidationError("duplicate virtual pin")
        result[key] = value
    return result


def _validate_payload(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, dict) or not payload:
        raise TelemetryValidationError("expected a non-empty JSON object")

    for pin, value in payload.items():
        if not isinstance(pin, str) or not PIN_PATTERN.fullmatch(pin):
            raise TelemetryValidationError("keys must be virtual pins V0 through V99")
        if isinstance(value, bool) or isinstance(value, str):
            continue
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if isinstance(value, float) and not math.isfinite(value):
                raise TelemetryValidationError("numbers must be finite")
            continue
        raise TelemetryValidationError(
            "values must be strings, booleans, or finite numbers"
        )
    return payload


def parse_telemetry_line(
    line: Union[bytes, str], max_bytes: int = DEFAULT_MAX_LINE_BYTES
) -> Dict[str, Any]:
    """Parse and validate one newline-delimited flat virtual-pin JSON object."""
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    if isinstance(line, str):
        try:
            raw = line.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise TelemetryValidationError("line is not valid UTF-8") from exc
    elif isinstance(line, bytes):
        raw = line
    else:
        raise TelemetryValidationError("serial input must be bytes or text")

    if len(raw) > max_bytes:
        raise TelemetryValidationError("line exceeds the configured size limit")
    if not raw.strip():
        raise TelemetryValidationError("blank line")

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise TelemetryValidationError("line is not valid UTF-8") from exc

    try:
        payload = json.loads(
            text,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except TelemetryValidationError:
        raise
    except (ValueError, RecursionError) as exc:
        raise TelemetryValidationError("invalid JSON or decoder resource limit") from exc
    return _validate_payload(payload)


def _retryable_status(status: int) -> bool:
    return status in (408, 425, 429) or 500 <= status <= 599


class KelypHttpClient:
    """Small urllib client with injectable HTTP and sleep functions for tests."""

    def __init__(
        self,
        token: str,
        api_base: str = DEFAULT_API_BASE,
        timeout: float = 10.0,
        max_attempts: int = 4,
        initial_backoff: float = 0.25,
        max_backoff: float = 2.0,
        opener: Optional[Callable[..., Any]] = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not token or not token.strip():
            raise ValueError("KELYP_DEVICE_TOKEN is required")
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least one")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if initial_backoff < 0 or max_backoff < initial_backoff:
            raise ValueError("backoff values are invalid")

        parsed_base = urlsplit(api_base)
        if (
            parsed_base.scheme != "https"
            or not parsed_base.hostname
            or parsed_base.path not in ("", "/")
            or parsed_base.query
            or parsed_base.fragment
            or parsed_base.username
            or parsed_base.password
        ):
            raise ValueError("api_base must be an HTTPS origin without credentials")

        self._token = token
        self._telemetry_url = api_base.rstrip("/") + "/v1/telemetry"
        self.timeout = timeout
        self.max_attempts = max_attempts
        self.initial_backoff = initial_backoff
        self.max_backoff = max_backoff
        self._open = opener or build_opener(_NoRedirect()).open
        self._sleep = sleep

    def redact(self, text: str) -> str:
        return redact_secret(text, self._token)

    def send_telemetry(self, payload: Dict[str, Any]) -> int:
        """Send one validated payload, retrying only transient failures."""
        _validate_payload(payload)
        body = json.dumps(
            payload, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")
        request = Request(
            self._telemetry_url,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "kelyp-serial-gateway/2.4.0",
            },
        )

        attempts = 0
        last_failure = "network error"
        while attempts < self.max_attempts:
            attempts += 1
            retryable = False
            try:
                with self._open(request, timeout=self.timeout) as response:
                    status = response.getcode()
                    if status is not None and 200 <= status <= 299:
                        return status
                    last_failure = f"HTTP {status}"
                    retryable = status is not None and _retryable_status(status)
            except HTTPError as exc:
                last_failure = f"HTTP {exc.code}"
                retryable = _retryable_status(exc.code)
                exc.close()
            except (URLError, OSError):
                last_failure = "network error"
                retryable = True

            if not retryable:
                break
            if attempts < self.max_attempts:
                delay = min(
                    self.initial_backoff * (2 ** (attempts - 1)),
                    self.max_backoff,
                )
                self._sleep(delay)

        message = (
            f"Kelyp telemetry failed after {attempts} attempts: {last_failure}"
        )
        raise KelypRequestError(self.redact(message))


@dataclass
class GatewayStats:
    received: int = 0
    forwarded: int = 0
    invalid: int = 0
    failed: int = 0


def _serial_records(serial_port: Any):
    """Bound ingestion memory, discard oversize input through its newline."""
    pending = b""
    oversized = False
    while True:
        chunk = serial_port.readline(1024)
        if not chunk:
            if oversized or pending:
                yield None if oversized else pending
            return
        if not oversized:
            if len(pending) + len(chunk) > DEFAULT_MAX_LINE_BYTES:
                pending = b""
                oversized = True
            else:
                pending += chunk
        if chunk.endswith(b"\n"):
            yield None if oversized else pending
            pending = b""
            oversized = False


def forward_serial(
    serial_port: Any,
    client: KelypHttpClient,
    logger: Callable[[str], None] = lambda message: print(
        message, file=sys.stderr
    ),
) -> GatewayStats:
    """Forward a blocking serial stream until EOF; invalid input is never echoed."""
    stats = GatewayStats()
    for line in _serial_records(serial_port):
        stats.received += 1
        try:
            if line is None:
                raise TelemetryValidationError("line exceeds the configured size limit")
            payload = parse_telemetry_line(line)
        except TelemetryValidationError as exc:
            stats.invalid += 1
            logger(f"line {stats.received} ignored: {exc}")
            continue

        try:
            client.send_telemetry(payload)
            stats.forwarded += 1
        except KelypRequestError as exc:
            stats.failed += 1
            logger(client.redact(f"line {stats.received} delivery failed: {exc}"))
    return stats


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Forward Kelyp virtual-pin NDJSON from USB serial to HTTPS."
    )
    parser.add_argument("--port", required=True, help="serial port, e.g. COM5 or /dev/ttyUSB0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument(
        "--api-base", default=os.environ.get("KELYP_API_BASE", DEFAULT_API_BASE)
    )
    parser.add_argument("--timeout", type=float, default=10.0)
    parser.add_argument("--max-attempts", type=int, default=4)
    parser.add_argument("--initial-backoff", type=float, default=0.25)
    parser.add_argument("--max-backoff", type=float, default=2.0)
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    token = os.environ.get("KELYP_DEVICE_TOKEN", "")
    if not token.strip():
        print("KELYP_DEVICE_TOKEN must be set in the environment", file=sys.stderr)
        return 2

    try:
        import serial
    except ImportError:
        print(
            "pyserial is required: python -m pip install -r gateway/requirements.txt",
            file=sys.stderr,
        )
        return 2

    try:
        client = KelypHttpClient(
            token,
            api_base=args.api_base,
            timeout=args.timeout,
            max_attempts=args.max_attempts,
            initial_backoff=args.initial_backoff,
            max_backoff=args.max_backoff,
        )
        with serial.Serial(args.port, args.baud, timeout=None) as serial_port:
            stats = forward_serial(serial_port, client)
    except Exception as exc:
        print(redact_secret(f"gateway stopped: {exc}", token), file=sys.stderr)
        return 1

    print(
        "gateway closed: "
        f"received={stats.received} forwarded={stats.forwarded} "
        f"invalid={stats.invalid} failed={stats.failed}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
