# Raspberry Pi Pico W / Pico 2 W MicroPython direct HTTPS client.
# Secure transport requires a CA bundle copied to CA_FILE on the device.
# No insecure fallback: missing CA/TLS support stops the request.
# V0 = ADC0/GPIO26 raw count, V1 = Wi-Fi RSSI, V2 = onboard LED state.
import json
import machine
import network
import socket
import ssl
import time

WIFI_SSID = "YOUR_WIFI_SSID"
WIFI_PASS = "YOUR_WIFI_PASSWORD"
DEVICE_TOKEN = "YOUR_KELYP_DEVICE_TOKEN"
HOST = "api.kelyp.my"
CA_FILE = "/certs/kelyp-ca.pem"
sensor = machine.ADC(26)
led = machine.Pin("LED", machine.Pin.OUT)
MAX_RESPONSE_BYTES = 16384

wlan = network.WLAN(network.STA_IF)

def connect_wifi():
    wlan.active(True)
    if not wlan.isconnected():
        wlan.connect(WIFI_SSID, WIFI_PASS)
        while not wlan.isconnected():
            time.sleep_ms(400)
    return wlan

def request(method, path, payload=None):
    # MicroPython SSLContext: certificate and hostname verification are mandatory.
    # Provision a CA bundle for api.kelyp.my; never disable certificate verification.
    raw = None
    tls = None
    try:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.verify_mode = ssl.CERT_REQUIRED
        context.check_hostname = True
        context.load_verify_locations(cafile=CA_FILE)
        address = socket.getaddrinfo(HOST, 443)[0][-1]
        raw = socket.socket()
        raw.settimeout(10)
        raw.connect(address)
        tls = context.wrap_socket(raw, server_hostname=HOST)
        body = payload if payload is not None else ""
        request_text = (method + " " + path + " HTTP/1.1\r\n" +
            "Host: " + HOST + "\r\n" +
            "Authorization: Bearer " + DEVICE_TOKEN + "\r\n" +
            "Accept: application/json\r\nConnection: close\r\n")
        if body:
            request_text += "Content-Type: application/json\r\nContent-Length: " + str(len(body)) + "\r\n"
        request_text += "\r\n" + body
        tls.write(request_text.encode("utf-8"))
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = tls.recv(512)
            if not chunk:
                raise RuntimeError("incomplete HTTP headers")
            response += chunk
            if len(response) > MAX_RESPONSE_BYTES:
                raise RuntimeError("HTTP headers too large")
        header_bytes, body_bytes = response.split(b"\r\n\r\n", 1)
        status_line = header_bytes.split(b"\r\n", 1)[0].decode("ascii", "ignore")
        parts = status_line.split(" ")
        if len(parts) < 2 or not parts[1].isdigit():
            raise RuntimeError("invalid HTTP status")
        status = int(parts[1])
        content_length = None
        for line in header_bytes.split(b"\r\n")[1:]:
            if line.lower().startswith(b"content-length:"):
                content_length = int(line.split(b":", 1)[1].strip())
        if content_length is not None and content_length > MAX_RESPONSE_BYTES:
            raise RuntimeError("HTTP body too large")
        while content_length is not None and len(body_bytes) < content_length:
            chunk = tls.recv(min(512, content_length - len(body_bytes)))
            if not chunk:
                raise RuntimeError("incomplete HTTP body")
            body_bytes += chunk
        if content_length is None:
            while len(body_bytes) < MAX_RESPONSE_BYTES:
                chunk = tls.recv(512)
                if not chunk:
                    break
                body_bytes += chunk
        if len(body_bytes) > MAX_RESPONSE_BYTES:
            raise RuntimeError("HTTP body too large")
        return status, body_bytes
    finally:
        if tls is not None:
            tls.close()
        elif raw is not None:
            raw.close()

def post_telemetry(wlan):
    payload = json.dumps({"V0": sensor.read_u16(), "V1": wlan.status("rssi")})
    status, _ = request("POST", "/v1/telemetry", payload)
    if status < 200 or status >= 300:
        print("telemetry HTTP", status)

def poll_led_state():
    status, body = request("GET", "/v1/state?pins=V2")
    if status != 200:
        print("state HTTP", status)
        return
    state = json.loads(body.decode("utf-8"))
    value = state.get("V2", 0)
    if value is True or value == 1 or value == "on" or value == "true":
        led.value(1)
    elif value is False or value == 0 or value == "off" or value == "false":
        led.value(0)

connect_wifi()
last_telemetry = time.ticks_ms()
last_poll = time.ticks_ms()
while True:
    now = time.ticks_ms()
    try:
        if not wlan.isconnected():
            connect_wifi()
        if time.ticks_diff(now, last_telemetry) >= 3000:
            last_telemetry = now
            post_telemetry(wlan)
        if time.ticks_diff(now, last_poll) >= 800:
            last_poll = now
            poll_led_state()
    except (OSError, ValueError, RuntimeError) as error:
        print("request error:", type(error).__name__)
        time.sleep_ms(1000)
    time.sleep_ms(20)
