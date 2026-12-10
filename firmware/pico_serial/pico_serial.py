# Raspberry Pi Pico (RP2040, non-W) MicroPython USB serial producer.
# Save as main.py and run gateway/kelyp_serial_gateway.py on the host.
# V0 = ADC0/GPIO26 raw count, V1 = uptime in seconds.

import json
import sys
import time
import machine

sensor = machine.ADC(26)
started = time.ticks_ms()

while True:
    uptime_seconds = time.ticks_diff(time.ticks_ms(), started) // 1000
    payload = {"V0": sensor.read_u16(), "V1": uptime_seconds}
    sys.stdout.write(json.dumps(payload) + "\n")
    time.sleep_ms(3000)
