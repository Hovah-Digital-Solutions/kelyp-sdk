import json
import re
import unittest
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "boards" / "catalog.json"

REQUIRED_BOARD_IDS = {
    "esp32-devkitc-v4",
    "esp32-s3-devkitc-1",
    "esp32-c3-devkitm-1",
    "nodemcu-v1-esp12e",
    "arduino-uno-r3",
    "arduino-nano-atmega328p",
    "arduino-mega-2560-r3",
    "arduino-uno-r4-wifi",
    "microbit-v1-5-serial",
    "microbit-v2-2-serial",
    "microbit-v1-5-iotbit",
    "microbit-v2-2-iotbit",
    "raspberry-pi-pico",
    "raspberry-pi-pico-w",
    "raspberry-pi-pico-2-w",
    "raspberry-pi-zero-2-w",
    "raspberry-pi-4-model-b",
    "raspberry-pi-5",
    "stm32-nucleo-f103rb-esp01",
    "stm32-blue-pill-f103c8t6-esp01",
    "heltec-wifi-lora-32-v3-as923",
}


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        cls.boards = cls.catalog["boards"]

    def test_api_contract_is_the_v1_device_api(self):
        self.assertEqual(
            self.catalog["api"],
            {
                "base_url": "https://api.kelyp.my",
                "telemetry_path": "/v1/telemetry",
                "state_path": "/v1/state",
                "authentication": "Authorization: Bearer <KELYP_DEVICE_TOKEN>",
            },
        )

    def test_full_teaching_matrix_is_present_with_unique_slug_ids(self):
        ids = [board["id"] for board in self.boards]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), 21)
        self.assertEqual(REQUIRED_BOARD_IDS, set(ids))
        for board_id in ids:
            with self.subTest(board_id=board_id):
                self.assertRegex(board_id, re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$"))

    def test_each_entry_has_transport_adapter_source_and_existing_example(self):
        required_fields = {
            "id",
            "name",
            "family",
            "language",
            "transport",
            "adapter",
            "example_path",
            "source_url",
            "verification_status",
        }
        for board in self.boards:
            with self.subTest(board_id=board.get("id")):
                self.assertTrue(required_fields.issubset(board))
                for field in required_fields:
                    self.assertIsInstance(board[field], str)
                    self.assertTrue(board[field].strip())
                source = urlsplit(board["source_url"])
                self.assertEqual(source.scheme, "https")
                self.assertTrue(source.netloc)
                example = PurePosixPath(board["example_path"])
                self.assertFalse(example.is_absolute())
                self.assertNotIn("..", example.parts)
                self.assertTrue((ROOT / Path(*example.parts)).is_file())

    def test_verification_status_does_not_claim_hardware_testing(self):
        for board in self.boards:
            with self.subTest(board_id=board["id"]):
                self.assertIn(board["verification_status"], {"static-checks-only", "compile-checked"})
        compiled = {board["id"] for board in self.boards if board["verification_status"] == "compile-checked"}
        self.assertEqual(compiled, {"esp32-devkitc-v4", "nodemcu-v1-esp12e", "arduino-uno-r3", "arduino-uno-r4-wifi", "stm32-nucleo-f103rb-esp01", "heltec-wifi-lora-32-v3-as923"})

    def test_gateway_companion_files_exist(self):
        gateway = self.catalog["serial_gateway"]
        for field in ("example_path", "requirements_path", "documentation_path"):
            relative = PurePosixPath(gateway[field])
            self.assertNotIn("..", relative.parts)
            self.assertTrue((ROOT / Path(*relative.parts)).is_file(), gateway[field])
        self.assertIn("KELYP_DEVICE_TOKEN", gateway["token_environment_variable"])

    def test_board_readme_lists_every_catalog_id_and_verification_legend(self):
        readme = (ROOT / "boards" / "README.md").read_text(encoding="utf-8")
        for board in self.boards:
            with self.subTest(board_id=board["id"]):
                self.assertIn(board["id"], readme)
        self.assertIn("static-checks-only", readme)
        self.assertIn("compile-checked", readme)
        self.assertIn("No hardware-in-the-loop", readme)


if __name__ == "__main__":
    unittest.main()
