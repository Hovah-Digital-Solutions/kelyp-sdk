import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "boards" / "catalog.json").read_text(encoding="utf-8"))
EXAMPLE_PATHS = sorted({board["example_path"] for board in CATALOG["boards"]})
EXAMPLE_PATHS.append(CATALOG["serial_gateway"]["example_path"])

ESP32 = "firmware/esp32_kelyp_telemetry/esp32_kelyp_telemetry.ino"
ESP8266 = "firmware/nodemcu_esp8266_kelyp/nodemcu_esp8266_kelyp.ino"
UNO_R4 = "firmware/arduino_uno_r4_wifi_kelyp/arduino_uno_r4_wifi_kelyp.ino"
PICO_W = "firmware/pico_w_kelyp/pico_w_kelyp.py"
RASPBERRY_PI = "clients/raspberry_pi/kelyp_raspberry_pi.py"
STM32 = "firmware/stm32_esp01_at_kelyp/stm32_esp01_at_kelyp.ino"
IOTBIT = "firmware/microbit_iotbit_uart/microbit_iotbit_uart.py"
LORAWAN = "firmware/esp32_lorawan_as923/esp32_lorawan_as923.ino"
ARDUINO_SERIAL = (
    "firmware/arduino_uno_nano_mega_serial/arduino_uno_nano_mega_serial.ino"
)
MICROBIT_SERIAL = "firmware/microbit_serial/microbit_serial.py"
PICO_SERIAL = "firmware/pico_serial/pico_serial.py"


def read_example(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


class ExampleContractTests(unittest.TestCase):
    def test_all_executable_http_examples_use_only_v1_device_endpoints(self):
        for relative in EXAMPLE_PATHS:
            with self.subTest(example=relative):
                text = read_example(relative)
                self.assertNotIn("/api/telemetry", text)
                self.assertNotIn("/api/state", text)
                self.assertNotIn("?token=", text)
                self.assertNotIn("&token=", text)

        for relative in (
            ESP32,
            ESP8266,
            UNO_R4,
            PICO_W,
            RASPBERRY_PI,
            STM32,
            IOTBIT,
            CATALOG["serial_gateway"]["example_path"],
        ):
            with self.subTest(example=relative):
                self.assertIn("/v1/telemetry", read_example(relative))

    def test_direct_state_clients_use_v1_state(self):
        for relative in (ESP32, ESP8266, UNO_R4, PICO_W, RASPBERRY_PI):
            with self.subTest(example=relative):
                self.assertIn("/v1/state", read_example(relative))

    def test_board_specific_frameworks_are_real(self):
        self.assertIn("#include <WiFiS3.h>", read_example(UNO_R4))
        self.assertIn("#include <ESP8266WiFi.h>", read_example(ESP8266))
        self.assertIn("#include <ESP8266HTTPClient.h>", read_example(ESP8266))
        pico = read_example(PICO_W)
        self.assertIn("import network", pico)
        self.assertIn("import ssl", pico)
        self.assertIn("CERT_REQUIRED", pico)
        self.assertIn("check_hostname", pico)
        self.assertIn("load_verify_locations", pico)
        self.assertNotIn("urequests", pico)
        self.assertNotIn("CERT_NONE", pico)
        stm32 = read_example(STM32)
        self.assertIn("Serial2", stm32)
        self.assertIn('AT+CIPSTART=\\"SSL\\"', stm32)
        iotbit = read_example(IOTBIT)
        self.assertIn("tx=pin8", iotbit)
        self.assertIn("rx=pin12", iotbit)
        self.assertIn("uart.write", iotbit)

    def test_lorawan_has_explicit_as923_1_and_as923_2_selection(self):
        text = read_example(LORAWAN)
        self.assertIn("#define KELYP_AS923_SUB_PLAN", text)
        self.assertIn("&AS923_2", text)
        self.assertIn("&AS923;", text)
        self.assertIn("beginOTAA", text)
        self.assertIn("activateOTAA", text)
        self.assertIn("SX1262", text)

    def test_serial_boards_emit_json_without_boot_log_lines(self):
        arduino = read_example(ARDUINO_SERIAL)
        self.assertIn("Serial.begin(115200)", arduino)
        self.assertIn("Serial.println(payload)", arduino)
        self.assertNotIn("Serial.printf", arduino)
        self.assertNotIn("Serial.print(\"", arduino)

        microbit = read_example(MICROBIT_SERIAL)
        self.assertIn('"V0"', microbit)
        self.assertIn("print(", microbit)
        self.assertNotIn("display.show", microbit)

        pico = read_example(PICO_SERIAL)
        self.assertIn("sys.stdout.write", pico)
        self.assertIn("json.dumps", pico)

    def test_raspberry_pi_client_uses_standard_library_only(self):
        tree = ast.parse(read_example(RASPBERRY_PI))
        allowed = {
            "argparse",
            "json",
            "os",
            "pathlib",
            "sys",
            "time",
            "urllib",
        }
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
        self.assertTrue(imports)
        self.assertTrue(imports.issubset(allowed), imports - allowed)

    def test_no_embedded_credentials_or_query_tokens(self):
        allowed_placeholders = {
            "YOUR_WIFI_SSID",
            "YOUR_WIFI_PASSWORD",
            "YOUR_KELYP_DEVICE_TOKEN",
            "",
        }
        assignment = re.compile(
            r"(?:WIFI_SSID|WIFI_PASS|DEVICE_TOKEN)\s*=\s*[\"']([^\"']*)[\"']"
        )
        for relative in EXAMPLE_PATHS:
            with self.subTest(example=relative):
                text = read_example(relative)
                for match in assignment.finditer(text):
                    self.assertIn(match.group(1), allowed_placeholders)
                self.assertNotRegex(text, r"Bearer [A-Za-z0-9_-]{20,}")

    def test_cpp_state_parsers_use_exact_json_values_static_only(self):
        # Source contract only: no C++ toolchain or hardware is exercised here.
        for relative in (ESP8266, UNO_R4):
            with self.subTest(example=relative):
                source = read_example(relative)
                self.assertIn('#include <ArduinoJson.h>', source)
                self.assertIn('deserializeJson(', source)
                self.assertIn('value.as<int>() == 1', source)
                self.assertNotIn('value.startsWith(', source)
        self.assertIn('response.substring(bodyStart + 4)', read_example(UNO_R4))
        self.assertIn('MAX_RESPONSE_BYTES', read_example(UNO_R4))
        self.assertIn('RESPONSE_DEADLINE_MS', read_example(UNO_R4))
        self.assertIn('readV2State', read_example(ESP32))
        self.assertIn('ArduinoJson.h', read_example(ESP32))

    def test_stm32_requires_parsed_2xx_status_static_only(self):
        source = read_example(STM32)
        self.assertIn('readHttpStatusOk(7000)', source)
        self.assertIn('status >= 200 && status < 300', source)
        self.assertIn('String espResponse;', source)
        self.assertIn('espResponse.remove(0, end)', source)
        self.assertNotIn('accepted = waitFor("HTTP/1."', source)
        self.assertIn('void feedAt(char byte)', source)
        self.assertIn('if (ipdMode == 2)', source)
        self.assertIn('feedHttp(byte)', source)
        self.assertIn('ipdRemaining = length', source)
        self.assertIn('MAX_IPD_PAYLOAD = 4096', source)
        self.assertIn('MAX_STATUS_LINE = 128', source)
        self.assertIn('MAX_HTTP_HEADERS = 1024', source)
        self.assertIn('httpStatusLine.startsWith("HTTP/1.1 ")', source)
        self.assertIn('if (httpHeadersDone) return;', source)
        self.assertIn('httpHeadersDone && ipdMode == 0', source)
        self.assertNotIn('readUntil("HTTP/1."', source)

    def test_ci_runs_python_tests_and_cli_build(self):
        workflow = (ROOT / ".github" / "workflows" / "validate.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("python -m unittest discover -s tests -v", workflow)
        self.assertIn("python -m compileall", workflow)
        self.assertIn("npm ci", workflow)
        self.assertIn("npm run build", workflow)


if __name__ == "__main__":
    unittest.main()
