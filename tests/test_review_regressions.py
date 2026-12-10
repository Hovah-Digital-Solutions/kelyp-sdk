"""Behavioral regressions for the SDK security/correctness review."""
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gateway.kelyp_serial_gateway import (
    KelypHttpClient, KelypRequestError, TelemetryValidationError,
    forward_serial, parse_telemetry_line,
)
from test_gateway import FakeOpener, FakeResponse


class HttpSecurityRegressionTests(unittest.TestCase):
    def test_clients_reject_non_https_and_embedded_credentials(self):
        from clients.raspberry_pi.kelyp_raspberry_pi import KelypClient
        for cls in (KelypHttpClient, KelypClient):
            for base in ('http://example.test', 'http://localhost:8000',
                         'https://user:pass@example.test', 'https://example.test?q=x',
                         'https://example.test#x', 'https://example.test/base'):
                with self.subTest(client=cls.__name__, base=base):
                    with self.assertRaises(ValueError):
                        cls('test-token', api_base=base)

    def test_real_redirect_handler_never_sends_authenticated_redirect(self):
        from email.message import Message
        from urllib.request import HTTPSHandler
        from urllib.response import addinfourl
        from clients.raspberry_pi.kelyp_raspberry_pi import KelypClient

        for cls in (KelypHttpClient, KelypClient):
            for method in ('send_telemetry', 'get_state'):
                if cls is KelypHttpClient and method == 'get_state':
                    continue
                for status in (301, 302, 303, 307, 308):
                    calls = []
                    def transport(handler, request):
                        calls.append((request.full_url, request.get_header('Authorization')))
                        headers = Message()
                        headers['Location'] = 'https://attacker.test/stolen'
                        code = status if len(calls) == 1 else 200
                        response = addinfourl(io.BytesIO(b'{}'), headers, request.full_url, code)
                        response.msg = 'redirect' if code != 200 else 'OK'
                        return response
                    with self.subTest(client=cls.__name__, method=method, status=status):
                        with patch.object(HTTPSHandler, 'https_open', transport):
                            client = cls('redirect-test-token', api_base='https://example.test')
                            with self.assertRaises(RuntimeError) as caught:
                                getattr(client, method)({'V0': 1} if method == 'send_telemetry' else 'V2')
                        self.assertEqual(len(calls), 1, calls)
                        self.assertNotIn('redirect-test-token', str(caught.exception))

    def test_connection_oserrors_retry_with_sanitized_bounded_failure(self):
        for error in (ConnectionResetError, ConnectionAbortedError, OSError):
            opener = FakeOpener([error('private-test-token')] * 3)
            sleeps = []
            client = KelypHttpClient('private-test-token', opener=opener,
                                     max_attempts=3, sleep=sleeps.append)
            with self.subTest(error=error.__name__):
                with self.assertRaisesRegex(KelypRequestError, 'after 3 attempts') as caught:
                    client.send_telemetry({'V0': 1})
                self.assertEqual(len(opener.requests), 3)
                self.assertEqual(sleeps, [0.25, 0.5])
                self.assertNotIn('private-test-token', str(caught.exception))

    def test_exhausted_connection_errors_do_not_stop_following_record(self):
        opener = FakeOpener([ConnectionAbortedError('secret-token')] * 3 + [FakeResponse()])
        client = KelypHttpClient('secret-token', opener=opener,
                                 max_attempts=3, sleep=lambda _: None)
        logs = []
        stats = forward_serial(io.BytesIO(b'{"V0":1}\n{"V1":2}\n'), client, logger=logs.append)
        self.assertEqual((stats.received, stats.forwarded, stats.failed), (2, 1, 1))
        self.assertEqual(len(opener.requests), 4)
        self.assertNotIn('secret-token', ''.join(logs))

    def test_connection_reset_can_recover_and_forward_next_record(self):
        opener = FakeOpener([ConnectionResetError('private'), FakeResponse(), FakeResponse()])
        client = KelypHttpClient('test', opener=opener, sleep=lambda _: None)
        stats = forward_serial(io.BytesIO(b'{"V0":1}\n{"V1":2}\n'), client)
        self.assertEqual((stats.forwarded, stats.failed), (2, 0))


class FragmentedSerial:
    def __init__(self, fragments):
        self.fragments = list(fragments)
        self.read_sizes = []

    def readline(self, size=None):
        if size is None or not 0 < size <= 1024:
            raise AssertionError('serial ingestion must use bounded reads')
        self.read_sizes.append(size)
        if not self.fragments:
            return b''
        fragment = self.fragments.pop(0)
        end = fragment.find(b'\n')
        count = min(size, len(fragment), end + 1 if end >= 0 else len(fragment))
        if count < len(fragment):
            self.fragments.insert(0, fragment[count:])
        return fragment[:count]


class SerialIngestionRegressionTests(unittest.TestCase):
    def forward(self, fragments):
        stream = FragmentedSerial(fragments)
        opener = FakeOpener([FakeResponse(), FakeResponse()])
        stats = forward_serial(stream, KelypHttpClient('test', opener=opener), logger=lambda _: None)
        return stats, opener

    def test_fragmented_valid_record_is_reassembled(self):
        stats, opener = self.forward([b'{"V0":', b'12}', b'\n', b'{"V1":3}\n'])
        self.assertEqual((stats.received, stats.forwarded, stats.invalid), (2, 2, 0))
        self.assertEqual(opener.requests[0][0].data, b'{"V0":12}')

    def test_oversized_record_is_drained_before_valid_next_record(self):
        stats, opener = self.forward([b'x' * 100000, b'{"V0":99}\n', b'{"V1":3}\n'])
        self.assertEqual((stats.received, stats.forwarded, stats.invalid), (2, 1, 1))
        self.assertEqual(opener.requests[0][0].data, b'{"V1":3}')

    def test_oversized_record_at_eof_is_counted_once(self):
        stats, _ = self.forward([b'x' * 100000])
        self.assertEqual((stats.received, stats.invalid, stats.forwarded), (1, 1, 0))


class DecoderRegressionTests(unittest.TestCase):
    def setUp(self):
        # The real integer-limit regression needs Python 3.11+ (or a backport).
        # Keep the suite runnable for supported older gateway interpreters.
        if hasattr(sys, 'set_int_max_str_digits'):
            self.addCleanup(sys.set_int_max_str_digits, sys.get_int_max_str_digits())
            sys.set_int_max_str_digits(4300)

    def test_recursionerror_is_normalized_and_next_record_continues(self):
        opener = FakeOpener([FakeResponse()])
        with patch('gateway.kelyp_serial_gateway.json.loads',
                   side_effect=[RecursionError('private raw input'), {"V1": 2}]):
            logs = []
            stats = forward_serial(io.BytesIO(b'{"V0":1}\n{"V1":2}\n'),
                                   KelypHttpClient('test', opener=opener), logger=logs.append)
        self.assertEqual((stats.received, stats.invalid, stats.forwarded), (2, 1, 1))
        self.assertNotIn('private raw input', ''.join(logs))

    @unittest.skipUnless(hasattr(sys, 'set_int_max_str_digits'),
                         "requires Python's configurable integer decoder limit")
    def test_decoder_resource_errors_are_validation_errors(self):
        records = ['{"V0":' + '9' * 5000 + '}\n',
                   '{"V0":' + '[' * 2000 + '0' + ']' * 2000 + '}\n']
        for record in records:
            with self.subTest(kind=record[:12]):
                with self.assertRaises(TelemetryValidationError):
                    parse_telemetry_line(record)

    @unittest.skipUnless(hasattr(sys, 'set_int_max_str_digits'),
                         "requires Python's configurable integer decoder limit")
    def test_forwarding_continues_after_decoder_resource_errors(self):
        stream = io.BytesIO((' {"V0":' + '9' * 5000 + '}\n'
                             + '{"V0":' + '[' * 2000 + '0' + ']' * 2000 + '}\n'
                             + '{"V1":2}\n').encode())
        opener = FakeOpener([FakeResponse()])
        stats = forward_serial(stream, KelypHttpClient('test', opener=opener), logger=lambda _: None)
        self.assertEqual((stats.received, stats.invalid, stats.forwarded), (3, 2, 1))
        self.assertEqual(len(opener.requests), 1)
