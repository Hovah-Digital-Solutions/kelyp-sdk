import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FinalIntegrationContractTests(unittest.TestCase):
    def test_canonical_device_origin_is_served_api_host(self):
        catalog = json.loads((ROOT / "boards/catalog.json").read_text())
        self.assertEqual(catalog["api"]["base_url"], "https://api.kelyp.my")
        self.assertEqual(catalog["api"]["telemetry_path"], "/v1/telemetry")
        self.assertEqual(catalog["api"]["state_path"], "/v1/state")
        for path in [
            "gateway/kelyp_serial_gateway.py",
            "clients/raspberry_pi/kelyp_raspberry_pi.py",
            "firmware/pico_w_kelyp/pico_w_kelyp.py",
            "firmware/esp32_kelyp_telemetry/esp32_kelyp_telemetry.ino",
            "firmware/microbit_iotbit_uart/microbit_iotbit_uart.py",
            "firmware/stm32_esp01_at_kelyp/stm32_esp01_at_kelyp.ino",
        ]:
            source = (ROOT / path).read_text()
            self.assertTrue("api.kelyp.my" in source)
            self.assertNotIn("https://kelyp.my/v1", source)

    def test_pico_tls_fails_closed_and_preserves_telemetry_sensor(self):
        source = (ROOT / "firmware/pico_w_kelyp/pico_w_kelyp.py").read_text()
        self.assertIn("context.verify_mode = ssl.CERT_REQUIRED", source)
        self.assertIn("context.check_hostname = True", source)
        self.assertIn("context.load_verify_locations(cafile=CA_FILE)", source)
        self.assertIn("server_hostname=HOST", source)
        self.assertNotIn("import urequests", source)
        self.assertNotIn("CERT_NONE", source)
        self.assertIn("sensor.read_u16()", source)
        self.assertIn("except (OSError, ValueError, RuntimeError)", source)

    def test_esp32_and_uno_state_and_response_guards(self):
        esp = (ROOT / "firmware/esp32_kelyp_telemetry/esp32_kelyp_telemetry.ino").read_text()
        self.assertIn("ArduinoJson.h", esp)
        self.assertIn("readV2State", esp)
        self.assertIn("value.as<int>() == 1", esp)
        self.assertNotIn('body.indexOf("true")', esp)
        uno = (ROOT / "firmware/arduino_uno_r4_wifi_kelyp/arduino_uno_r4_wifi_kelyp.ino").read_text()
        self.assertIn("MAX_RESPONSE_BYTES = 8192", uno)
        self.assertIn("RESPONSE_DEADLINE_MS = 10000", uno)
        self.assertIn("responseTooLarge", uno)
        self.assertIn("startedMs", uno)


if __name__ == "__main__":
    unittest.main()
