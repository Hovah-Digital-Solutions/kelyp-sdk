import io
import json
import sys
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from gateway.kelyp_serial_gateway import (  # noqa: E402
    KelypHttpClient,
    KelypRequestError,
    TelemetryValidationError,
    forward_serial,
    parse_telemetry_line,
    redact_secret,
)


class FakeResponse:
    def __init__(self, status=200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def getcode(self):
        return self.status

    def read(self):
        return b""


class FakeOpener:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    def __call__(self, request, timeout):
        self.requests.append((request, timeout))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class FakeSerial:
    def __init__(self, lines):
        self.lines = list(lines)

    def readline(self, size):
        if not self.lines:
            return b""
        line = self.lines.pop(0)
        if len(line) > size:
            self.lines.insert(0, line[size:])
        return line[:size]


class TelemetryLineValidationTests(unittest.TestCase):
    def test_accepts_flat_virtual_pin_ndjson(self):
        payload = parse_telemetry_line(
            b'{"V0": 25.5, "V2": true, "V99": "ready"}\r\n'
        )
        self.assertEqual(payload, {"V0": 25.5, "V2": True, "V99": "ready"})

    def test_rejects_malformed_or_non_telemetry_lines(self):
        invalid_lines = [
            b"\n",
            b"not-json\n",
            b"[]\n",
            b'{"V0": 1, "V0": 2}\n',
            b'{"V100": 1}\n',
            b'{"v0": 1}\n',
            b'{"V0": null}\n',
            b'{"V0": {"nested": 1}}\n',
            b'{"V0": NaN}\n',
            b'{"V0": 1e999}\n',
            b"\xff\n",
        ]
        for line in invalid_lines:
            with self.subTest(line=line):
                with self.assertRaises(TelemetryValidationError):
                    parse_telemetry_line(line)

    def test_enforces_configured_line_limit(self):
        with self.assertRaises(TelemetryValidationError):
            parse_telemetry_line(b'{"V0": "too long"}\n', max_bytes=8)


class KelypHttpClientTests(unittest.TestCase):
    def setUp(self):
        self.token = "test-device-token"

    def client(self, opener, **overrides):
        options = {
            "api_base": "https://example.test/",
            "opener": opener,
            "sleep": lambda delay: None,
            "initial_backoff": 0.25,
            "max_backoff": 1.0,
        }
        options.update(overrides)
        return KelypHttpClient(self.token, **options)

    def test_posts_bearer_authenticated_flat_json_to_v1(self):
        opener = FakeOpener([FakeResponse(200)])
        status = self.client(opener).send_telemetry({"V0": 21.5, "V1": 1})
        self.assertEqual(status, 200)
        request, timeout = opener.requests[0]
        self.assertEqual(request.full_url, "https://example.test/v1/telemetry")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {self.token}")
        self.assertEqual(request.get_header("Content-type"), "application/json")
        self.assertEqual(json.loads(request.data), {"V0": 21.5, "V1": 1})
        self.assertNotIn("token=", request.full_url.lower())
        self.assertEqual(timeout, 10.0)

    def test_retries_retryable_http_with_bounded_backoff(self):
        opener = FakeOpener([FakeResponse(503), FakeResponse(200)])
        sleeps = []
        client = self.client(opener, sleep=sleeps.append)
        self.assertEqual(client.send_telemetry({"V0": 1}), 200)
        self.assertEqual(len(opener.requests), 2)
        self.assertEqual(sleeps, [0.25])

    def test_does_not_retry_permanent_http_rejection(self):
        opener = FakeOpener([FakeResponse(400)])
        with self.assertRaisesRegex(KelypRequestError, "HTTP 400"):
            self.client(opener).send_telemetry({"V0": 1})
        self.assertEqual(len(opener.requests), 1)

    def test_network_retries_are_attempt_and_delay_bounded(self):
        opener = FakeOpener([URLError("offline")] * 4)
        sleeps = []
        client = self.client(
            opener,
            sleep=sleeps.append,
            initial_backoff=0.5,
            max_backoff=0.75,
            max_attempts=4,
        )
        with self.assertRaisesRegex(KelypRequestError, "after 4 attempts"):
            client.send_telemetry({"V0": 1})
        self.assertEqual(len(opener.requests), 4)
        self.assertEqual(sleeps, [0.5, 0.75, 0.75])

    def test_handles_http_error_exceptions_without_logging_response_secrets(self):
        error = HTTPError(
            "https://example.test/v1/telemetry",
            429,
            "rate limited",
            hdrs=None,
            fp=io.BytesIO(b"private response"),
        )
        opener = FakeOpener([error, FakeResponse(200)])
        sleeps = []
        self.assertEqual(
            self.client(opener, sleep=sleeps.append).send_telemetry({"V0": 1}),
            200,
        )
        self.assertEqual(sleeps, [0.25])

    def test_redacts_token_from_operational_errors(self):
        message = redact_secret(f"request failed for {self.token}", self.token)
        self.assertNotIn(self.token, message)
        self.assertIn("[redacted]", message)

    def test_rejects_blank_token_and_invalid_attempt_count(self):
        with self.assertRaises(ValueError):
            KelypHttpClient("  ")
        with self.assertRaises(ValueError):
            self.client(FakeOpener([]), max_attempts=0)


class SerialForwardingTests(unittest.TestCase):
    def test_fake_serial_and_http_forward_valid_lines_and_skip_invalid(self):
        serial_port = FakeSerial(
            [b'{"V0": 1}\n', b'{"bad": 2}\n', b'{"V1": true}\n']
        )
        opener = FakeOpener([FakeResponse(200), FakeResponse(200)])
        client = KelypHttpClient(
            "serial-test-token",
            api_base="https://example.test",
            opener=opener,
            sleep=lambda delay: None,
        )
        logs = []
        stats = forward_serial(serial_port, client, logger=logs.append)
        self.assertEqual(stats.received, 3)
        self.assertEqual(stats.forwarded, 2)
        self.assertEqual(stats.invalid, 1)
        self.assertEqual(stats.failed, 0)
        self.assertEqual(len(opener.requests), 2)
        self.assertNotIn("serial-test-token", "\n".join(logs))
        self.assertNotIn('{"bad"', "\n".join(logs))

    def test_failed_delivery_is_counted_and_error_is_redacted(self):
        serial_port = FakeSerial([b'{"V0": 1}\n'])
        opener = FakeOpener([FakeResponse(400)])
        client = KelypHttpClient(
            "serial-test-token",
            api_base="https://example.test",
            opener=opener,
        )
        logs = []
        stats = forward_serial(serial_port, client, logger=logs.append)
        self.assertEqual(stats.failed, 1)
        self.assertIn("HTTP 400", logs[0])
        self.assertNotIn("serial-test-token", "\n".join(logs))


if __name__ == "__main__":
    unittest.main()
