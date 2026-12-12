"""Regression coverage for state definition parsing."""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "analysis" / "inspect_save.py"
spec = importlib.util.spec_from_file_location("inspect_save_states", SCRIPT)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)


class StateProvinceTests(unittest.TestCase):
    def test_direct_fields_ignore_comments_quotes_and_nested_blocks(self):
        content = """# previous id = 999
        state = {
          history = { id = 888 provinces = { 44 } }
          label = "id = 777 # { provinces = { 55 }"
          id = 123
          provinces = {
            7 # decoy 6
            8
          }
        }
        """
        self.assertEqual(module._state_provinces(content), ("123", ["7", "8"]))

    def test_inline_and_missing_direct_id(self):
        self.assertEqual(
            module._state_provinces("state = { id = 1 provinces = { 2 3 } }"),
            ("1", ["2", "3"]),
        )
        self.assertEqual(
            module._state_provinces(
                "state = { history = { id = 4 } provinces = { 5 } }"
            ),
            (None, ["5"]),
        )

    def test_load_mod_maps_real_state_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            states = Path(tmp) / "history" / "states"
            states.mkdir(parents=True)
            (states / "test.txt").write_text(
                "# id = 999\nstate = { id = 123 provinces = { 7 8 } }",
                encoding="utf-8",
            )
            self.assertEqual(
                module.load_mod(tmp).province_state, {"7": "123", "8": "123"}
            )
