# BBC micro:bit V1/V2 + Elecfreaks IoT:bit EF03426 (ESP-12F).
# IoT:bit: micro:bit P8 TX -> ESP RX, P12 RX <- ESP TX, 115200 baud.
# Requires ESP-AT firmware with AT+CIPSTART SSL support and suitable TLS setup.
# V0 = P0 raw ADC count, V1 = uptime seconds.

from microbit import pin0, pin8, pin12, running_time, sleep, uart

WIFI_SSID = "YOUR_WIFI_SSID"
WIFI_PASS = "YOUR_WIFI_PASSWORD"
DEVICE_TOKEN = "YOUR_KELYP_DEVICE_TOKEN"
KELYP_TELEMETRY_PATH = "/v1/telemetry"

uart.init(baudrate=115200, bits=8, parity=None, stop=1, tx=pin8, rx=pin12)


# Single-connection, active receive mode: +IPD,<length>:<socket bytes>.
# Configure CIPMUX=0, CIPRECVMODE=0, CIPDINFO=0 on compatible ESP-AT first.
# Stream payloads; never allocate a frame/body buffer or search HTTP in AT text.
MAX_IPD_PAYLOAD = 4096
MAX_STATUS_LINE = 128
MAX_HTTP_HEADERS = 1024
_at = b""
_ipd_prefix = b""
_ipd_digits = b""
_ipd_mode = 0  # 0: AT text/prefix, 1: length, 2: exact payload byte count
_ipd_remaining = 0
_decoder_error = False
_http_line = b""
_http_tail = b""
_http_count = 0
_http_status = None
_http_done = False


def clear_input():
    global _at, _ipd_prefix, _ipd_digits, _ipd_mode, _ipd_remaining
    global _decoder_error, _http_line, _http_tail, _http_count, _http_status, _http_done
    _at = b""
    _ipd_prefix = b""
    _ipd_digits = b""
    _ipd_mode = 0
    _ipd_remaining = 0
    _decoder_error = False
    _http_line = b""
    _http_tail = b""
    _http_count = 0
    _http_status = None
    _http_done = False
    while uart.any():
        uart.read(64)


def feed_http(byte):
    global _http_line, _http_tail, _http_count, _http_status, _http_done, _decoder_error
    if _http_done:
        return  # Body bytes can never be interpreted as another status line.
    if _http_count >= MAX_HTTP_HEADERS:
        _decoder_error = True
        return
    _http_count += 1
    _http_tail = (_http_tail + byte)[-4:]
    if _http_status is None:
        if len(_http_line) >= MAX_STATUS_LINE:
            _decoder_error = True
            return
        _http_line += byte
        if _http_line.endswith(b"\r\n"):
            line = _http_line
            if (len(line) < len(b"HTTP/1.1 200 \r\n")
                    or line[:9] not in (b"HTTP/1.0 ", b"HTTP/1.1 ")
                    or not line[9:12].isdigit() or line[12:13] != b" "):
                _decoder_error = True
                return
            _http_status = int(line[9:12])
    if _http_tail == b"\r\n\r\n":
        _http_done = True


def feed_at(byte):
    global _at, _ipd_prefix, _ipd_digits, _ipd_mode, _ipd_remaining, _decoder_error
    if _decoder_error:
        return
    if _ipd_mode == 2:
        feed_http(byte)
        _ipd_remaining -= 1
        if _ipd_remaining == 0:
            _ipd_mode = 0
        return
    if _ipd_mode == 1:
        if b"0" <= byte <= b"9" and len(_ipd_digits) < 4:
            _ipd_digits += byte
        elif byte == b":" and _ipd_digits:
            length = int(_ipd_digits)
            if not 1 <= length <= MAX_IPD_PAYLOAD:
                _decoder_error = True
                return
            _ipd_remaining = length
            _ipd_mode = 2
        else:
            _decoder_error = True
        return
    prefix = b"+IPD,"
    position = len(_ipd_prefix)
    if byte == prefix[position:position + 1]:
        _ipd_prefix += byte
        if _ipd_prefix == prefix:
            _ipd_prefix = b""
            _ipd_digits = b""
            _ipd_mode = 1
    else:
        if _ipd_prefix == b"+IPD":
            _decoder_error = True
            return
        _at = (_at + _ipd_prefix)[-256:]
        _ipd_prefix = b"+" if byte == b"+" else b""
        if not _ipd_prefix:
            _at = (_at + byte)[-256:]


def poll_uart():
    if not uart.any():
        return False
    chunk = uart.read(64) or b""
    for index in range(len(chunk)):
        feed_at(chunk[index:index + 1])
    return bool(chunk)


def wait_for(marker, timeout_ms):
    global _at
    if isinstance(marker, str):
        marker = marker.encode("ascii")
    started = running_time()
    while running_time() - started < timeout_ms:
        if _decoder_error:
            return False
        position = _at.find(marker)
        if position >= 0:
            _at = _at[position + len(marker):]
            return True
        if b"ERROR" in _at or b"FAIL" in _at:
            return False
        if not poll_uart():
            sleep(10)
    return False


def http_status_ok(timeout_ms):
    started = running_time()
    while running_time() - started < timeout_ms:
        if _decoder_error:
            return False
        # Require complete bounded headers and a complete IPD envelope.
        if _http_done and _ipd_mode == 0 and not _ipd_prefix:
            return 200 <= _http_status < 300
        if b"ERROR" in _at or b"FAIL" in _at:
            return False
        if not poll_uart():
            sleep(10)
    return False


def command(text, marker, timeout_ms=3000):
    clear_input()
    uart.write(text + "\r\n")
    return wait_for(marker, timeout_ms)


def post_telemetry(payload):
    if not command('AT+CIPSTART="SSL","api.kelyp.my",443', "CONNECT", 10000):
        return False
    request = (
        "POST "
        + KELYP_TELEMETRY_PATH
        + " HTTP/1.1\r\nHost: api.kelyp.my\r\nAuthorization: Bearer "
        + DEVICE_TOKEN
        + "\r\nContent-Type: application/json\r\nContent-Length: "
        + str(len(payload))
        + "\r\nConnection: close\r\n\r\n"
        + payload
    )
    if not command("AT+CIPSEND=" + str(len(request)), ">"):
        command("AT+CIPCLOSE", "CLOSED", 2000)
        return False
    clear_input()
    uart.write(request)
    if not wait_for("SEND OK", 7000):
        return False
    accepted = http_status_ok(7000)
    command("AT+CIPCLOSE", "CLOSED", 2000)
    return accepted


def show_status(success):
    # Status dots use the LED matrix, not the UART data stream.
    from microbit import Image, display

    display.show(Image.YES if success else Image.NO)
    sleep(300)
    display.clear()


command("AT", "OK")
command("AT+CWMODE=1", "OK")
command('AT+CWJAP="' + WIFI_SSID + '","' + WIFI_PASS + '"', "WIFI GOT IP", 20000)
last_sent = running_time() - 5000

while True:
    now = running_time()
    if now - last_sent >= 5000:
        last_sent = now
        payload = (
            '{"V0":'
            + str(pin0.read_analog())
            + ',"V1":'
            + str(now // 1000)
            + "}"
        )
        show_status(post_telemetry(payload))
    sleep(50)
