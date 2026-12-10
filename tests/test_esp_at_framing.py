"""Run the actual IoT:bit AT/HTTP parser against framed socket responses.

CPython plus fake UART/clock only: not MicroPython, C++, or hardware validation.
"""
import unittest
from test_microbit_runtime import FakeUART, load_iotbit


def ipd(payload):
    return ('+IPD,%d:' % len(payload)).encode() + payload


class ScriptUART(FakeUART):
    def __init__(self, response_chunks):
        super().__init__()
        self.response_chunks = response_chunks

    def write(self, text):
        if text.startswith('POST '):
            self.writes.append(text)
            self.pending.extend(self.response_chunks)
        else:
            super().write(text)


class EspAtFramingTests(unittest.TestCase):
    def post(self, chunks):
        uart = ScriptUART(chunks)
        firmware = load_iotbit(uart)
        result = firmware['post_telemetry']('{"V0":1}')
        self.assertTrue(any(text.startswith('POST /v1/telemetry') for text in uart.writes))
        return result

    def test_200_status_split_at_every_byte_across_distinct_ipd_frames(self):
        status = b'HTTP/1.1 200 OK\r\n'
        for boundary in range(1, len(status)):
            with self.subTest(boundary=boundary):
                wire = ipd(status[:boundary]) + ipd(status[boundary:] + b'\r\n')
                self.assertTrue(self.post([b'SEND OK\r\n' + wire]))

    def test_fragmented_401_never_accepts_fake_200_in_body(self):
        status = b'HTTP/1.1 401 Unauthorized\r\n'
        body = b'HTTP/1.1 200 OK\r\n\r\n'
        for boundary in range(1, len(status)):
            with self.subTest(boundary=boundary):
                wire = ipd(status[:boundary]) + ipd(status[boundary:] + b'\r\n' + body)
                self.assertFalse(self.post([b'SEND OK\r\n' + wire]))
                self.assertFalse(self.post([wire[i:i + 1] for i in range(len(wire))]
                                           + [b'SEND OK\r\n']))

    def test_multiple_coalesced_ipd_frames_reassemble_socket_bytes(self):
        payload = b'HTTP/1.1 200 OK\r\nX-Test: yes\r\n\r\nbody'
        wire = b''.join(ipd(payload[i:i + 1]) for i in range(len(payload)))
        self.assertTrue(self.post([b'SEND OK\r\n' + wire]))

    def test_uart_fragmentation_at_every_envelope_and_payload_boundary(self):
        wire = b'SEND OK\r\n' + ipd(b'HTTP/1.') + ipd(b'1 200 OK\r\n\r\n')
        for boundary in range(1, len(wire)):
            with self.subTest(boundary=boundary):
                self.assertTrue(self.post([wire[:boundary], wire[boundary:]]))

    def test_bytewise_uart_metadata_and_payload_are_reassembled(self):
        wire = b'SEND OK\r\n' + ipd(b'HTTP/1.1 200 OK\r\n') + ipd(b'\r\n')
        self.assertTrue(self.post([wire[i:i + 1] for i in range(len(wire))]))

    def test_socket_bytes_before_send_ok_are_retained(self):
        wire = ipd(b'HTTP/1.1 200 OK\r\n\r\n') + b'SEND OK\r\n'
        self.assertTrue(self.post([wire]))

    def test_only_initial_socket_status_line_is_parsed(self):
        cases = [b'junk\r\nHTTP/1.1 200 OK\r\n\r\n',
                 b'HTTP/1.1 401 No\r\nX-Text: HTTP/1.1 200 OK\r\n\r\n',
                 b'HTTP/1.1 500 Error\r\n\r\nHTTP/1.1 200 OK\r\n\r\n']
        for payload in cases:
            with self.subTest(payload=payload):
                self.assertFalse(self.post([b'SEND OK\r\n' + ipd(payload)]))

    def test_unframed_http_cannot_become_socket_status(self):
        self.assertFalse(self.post([b'SEND OK\r\nHTTP/1.1 200 OK\r\n\r\n']))

    def test_malformed_lengths_fail_closed_before_later_valid_frame(self):
        for length in (b'', b'-1', b'+20', b'1x', b'0,20', b'0', b'4097',
                       b'9999999999999999999999'):
            with self.subTest(length=length):
                wire = b'+IPD,' + length + b':' + b'x' + ipd(b'HTTP/1.1 200 OK\r\n\r\n')
                self.assertFalse(self.post([b'SEND OK\r\n' + wire]))

    def test_incomplete_metadata_or_payload_times_out(self):
        for wire in (b'+IPD,', b'+IPD,20', b'+IPD,100:HTTP/1.1 200 OK\r\n\r\n'):
            with self.subTest(wire=wire):
                self.assertFalse(self.post([b'SEND OK\r\n' + wire]))

    def test_oversized_status_line_and_total_headers_are_rejected(self):
        for payload in (b'HTTP/1.1 200 ' + b'x' * 200 + b'\r\n\r\n',
                        b'HTTP/1.1 200 OK\r\nX-Fill: ' + b'x' * 1100 + b'\r\n\r\n'):
            with self.subTest(size=len(payload)):
                self.assertFalse(self.post([b'SEND OK\r\n' + ipd(payload)]))

    def test_payload_control_words_cannot_spoof_send_ok_or_errors(self):
        payload = b'HTTP/1.1 200 OK\r\n\r\nSEND OK\r\nERROR FAIL +IPD,999999:'
        self.assertFalse(self.post([ipd(payload)]))  # No real AT acknowledgement.
        self.assertTrue(self.post([b'SEND OK\r\n' + ipd(payload)]))

    def test_http_1_0_initial_status_is_accepted(self):
        self.assertTrue(self.post([b'SEND OK\r\n' + ipd(b'HTTP/1.0 200 OK\r\n\r\n')]))

    def test_exact_header_and_frame_limits_are_enforced(self):
        status = b'HTTP/1.1 200 OK\r\n'
        for size in (1024, 1025):
            headers = status + b'X: ' + b'x' * (size - len(status) - len(b'X: \r\n\r\n')) + b'\r\n\r\n'
            with self.subTest(header_bytes=size):
                self.assertEqual(self.post([b'SEND OK\r\n' + ipd(headers)]), size == 1024)
        for size in (4096, 4097):
            headers = status + b'\r\n'
            payload = headers + b'x' * (size - len(headers))
            with self.subTest(frame_bytes=size):
                self.assertEqual(self.post([b'SEND OK\r\n' + ipd(payload)]), size == 4096)
        for size in (128, 129):
            line = b'HTTP/1.1 200 ' + b'x' * (size - len(b'HTTP/1.1 200 \r\n')) + b'\r\n'
            with self.subTest(status_line_bytes=size):
                self.assertEqual(self.post([b'SEND OK\r\n' + ipd(line + b'\r\n')]), size == 128)

    def test_hostile_input_keeps_decoder_buffers_bounded(self):
        for wire in (b'+' * 10000, b'+IPD,' + b'9' * 10000,
                     ipd(b'HTTP/1.1 200 ' + b'x' * 1000),
                     ipd(b'HTTP/1.1 200 OK\r\nX: ' + b'x' * 2000)):
            with self.subTest(wire_prefix=wire[:20]):
                uart = FakeUART()
                firmware = load_iotbit(uart)
                uart.pending = [wire]
                while uart.any():
                    firmware['poll_uart']()
                self.assertLessEqual(len(firmware['_at']), 256)
                self.assertLessEqual(len(firmware['_ipd_digits']), 4)
                self.assertLessEqual(len(firmware['_ipd_prefix']), len(b'+IPD,'))
                self.assertLessEqual(len(firmware['_http_line']), 128)
                self.assertLessEqual(len(firmware['_http_tail']), 4)
                self.assertLessEqual(firmware['_http_count'], 1024)

    def test_decoder_does_not_buffer_socket_body(self):
        # Inspect parser state before command cleanup, not just a model of it.
        uart = FakeUART()
        firmware = load_iotbit(uart)
        payload = b'HTTP/1.1 200 OK\r\n\r\n' + b'x' * 3000
        uart.pending = [ipd(payload)]
        self.assertTrue(firmware['http_status_ok'](100))
        self.assertLessEqual(len(firmware['_http_line']), 128)
        self.assertLessEqual(len(firmware['_at']), 256)
        self.assertLessEqual(len(firmware['_ipd_digits']), 4)
        self.assertLessEqual(len(firmware['_ipd_prefix']), len(b'+IPD,'))
