"""Execute MicroPython example logic on CPython with fake board I/O.

These are host-side behavioral checks, not firmware or hardware validation.
"""
import ast
import builtins
import io
import json
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class StopLoop(BaseException):
    pass


def fake_microbit():
    module = types.ModuleType('microbit')
    module.pin0 = types.SimpleNamespace(read_analog=lambda: 512)
    module.pin8 = object()
    module.pin12 = object()
    clock = [12000]
    module.running_time = lambda: clock[0]
    def sleep(ms):
        clock[0] += ms
    module.sleep = sleep
    return module


class MicrobitSerialRuntimeTests(unittest.TestCase):
    def test_stock_v1_emits_numeric_json_without_json_modules(self):
        board = fake_microbit()
        def stop(ms):
            raise StopLoop()
        board.sleep = stop
        real_import = builtins.__import__
        def limited_import(name, *args, **kwargs):
            if name in ('json', 'ujson'):
                raise ImportError('stock micro:bit v1 has no JSON module')
            return real_import(name, *args, **kwargs)
        output = io.StringIO()
        source = (ROOT / 'firmware/microbit_serial/microbit_serial.py').read_text()
        with patch.dict(sys.modules, {'microbit': board}), redirect_stdout(output):
            with self.assertRaises(StopLoop):
                exec(compile(source, 'microbit_serial.py', 'exec'),
                     {'__builtins__': dict(vars(builtins), __import__=limited_import)})
        self.assertEqual(output.getvalue().count('\n'), 1)
        self.assertEqual(json.loads(output.getvalue()), {'V0': 512, 'V1': 12})


class FakeUART:
    def __init__(self, status=200, coalesced=True):
        self.status = status
        self.coalesced = coalesced
        self.pending = []
        self.writes = []

    def init(self, **kwargs):
        pass

    def any(self):
        return bool(self.pending)

    def read(self, count=None):
        chunk = self.pending.pop(0)
        if count is not None and len(chunk) > count:
            self.pending.insert(0, chunk[count:])
            return chunk[:count]
        return chunk

    def write(self, text):
        self.writes.append(text)
        if text.startswith('AT+CIPSTART'):
            self.pending.append(b'CONNECT\r\nOK\r\n')
        elif text.startswith('AT+CIPSEND'):
            self.pending.append(b'>')
        elif text.startswith('POST '):
            payload = ('HTTP/1.1 %d Result\r\n\r\n' % self.status).encode()
            status = ('+IPD,%d:' % len(payload)).encode() + payload
            if self.coalesced:
                self.pending.append(b'SEND OK\r\n' + status)
            else:
                self.pending.extend([b'SEND OK\r\n', status[:18], status[18:]])
        elif text.startswith('AT+CIPCLOSE'):
            self.pending.append(b'CLOSED\r\n')


def load_iotbit(uart):
    board = fake_microbit()
    board.uart = uart
    path = ROOT / 'firmware/microbit_iotbit_uart/microbit_iotbit_uart.py'
    tree = ast.parse(path.read_text())
    # Load actual imports/constants/functions; omit device startup/infinite loop.
    tree.body = [node for node in tree.body if isinstance(
        node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.Assign))]
    namespace = {}
    with patch.dict(sys.modules, {'microbit': board}):
        exec(compile(tree, str(path), 'exec'), namespace)
    return namespace


class IotbitUartRuntimeTests(unittest.TestCase):
    def check_status(self, status, coalesced):
        uart = FakeUART(status, coalesced)
        firmware = load_iotbit(uart)
        self.assertEqual(firmware['post_telemetry']('{"V0":1}'), 200 <= status < 300)
        self.assertTrue(any(text.startswith('POST /v1/telemetry') for text in uart.writes))

    def test_200_status_is_success(self):
        self.check_status(200, False)

    def test_401_status_is_failure(self):
        self.check_status(401, False)

    def test_500_status_is_failure(self):
        self.check_status(500, False)

    def test_coalesced_send_ok_and_http_status_are_preserved(self):
        for status in (200, 401, 500):
            with self.subTest(status=status):
                self.check_status(status, True)

    def test_all_2xx_status_codes_are_accepted(self):
        for status in (201, 204, 299):
            with self.subTest(status=status):
                self.check_status(status, True)

    def test_malformed_status_and_timeout_fail_closed(self):
        for response in (b"HTTP/1.1 2000 Wrong\r\n", b"HTTP/1.1 2xx Wrong\r\n",
                         b"HTTP/1.2 200 Wrong\r\n", b"HTTP/1.1 200 OK", b""):
            with self.subTest(response=response):
                uart = FakeUART()
                uart.pending = [(('+IPD,%d:' % len(response)).encode() + response)] if response else []
                firmware = load_iotbit(uart)
                self.assertFalse(firmware['http_status_ok'](100))

    def test_sequential_posts_recover_after_rejection(self):
        uart = FakeUART(401)
        firmware = load_iotbit(uart)
        self.assertFalse(firmware['post_telemetry']('{"V0":1}'))
        uart.status = 200
        self.assertTrue(firmware['post_telemetry']('{"V0":2}'))

    def test_wait_for_accepts_text_and_byte_markers(self):
        for marker in ('SEND OK', b'SEND OK'):
            with self.subTest(marker=marker):
                uart = FakeUART()
                uart.pending = [b'SEND OK\r\n']
                firmware = load_iotbit(uart)
                self.assertTrue(firmware['wait_for'](marker, 100))
