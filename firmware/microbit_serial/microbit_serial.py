# BBC micro:bit V1.5 / V2.2 MicroPython USB serial producer.
# Flash with the MicroPython editor, then run the host serial gateway.
# V0 = P0 raw ADC count, V1 = uptime in seconds.

from microbit import pin0, running_time, sleep

# Stock V1 has neither ujson nor json. These two fields are integers only.
while True:
    print('{"V0":%d,"V1":%d}' % (pin0.read_analog(), running_time() // 1000))
    sleep(3000)
