"""Regression tests for minimum samples in the headless script report."""

import contextlib
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import script_test_report as report


class MinimumRunsTest(unittest.TestCase):
    def check_log(self, text, minimum=1):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "tests_run.log"
            path.write_text(text, encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = report.main([str(path), "--min-runs", str(minimum), "--json"])
            return code, json.loads(output.getvalue())

    def test_empty_and_config_only_are_inconclusive(self):
        self.assertEqual(self.check_log("")[0], 2)
        code, data = self.check_log('CONFIG - sample {"acceptable_fail_rate": 0.2}\n')
        self.assertEqual(code, 2)
        self.assertEqual(data["inconclusive"], ["sample"])

    def test_minimum_counts_resolutions_per_test(self):
        raw = "FAIL - first ( 2001.1.1 )\nOK - second ( 2001.1.1 )\n"
        code, data = self.check_log(raw, 2)
        self.assertEqual((code, data["over_threshold"]), (2, 0))
        code, data = self.check_log(raw + "FAIL - first ( 2001.2.1 )\n", 2)
        self.assertEqual((code, data["verdict"]), (1, "fail"))
        self.assertEqual(data["inconclusive"], ["second"])
        self.assertEqual(self.check_log("OK - first ( 2001.1.1 )\n")[0], 0)
