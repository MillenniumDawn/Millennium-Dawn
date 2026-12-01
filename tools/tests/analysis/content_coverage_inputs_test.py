"""CLI regressions for partial and complete content roots."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "analysis" / "content_coverage.py"


class InputStatusTests(unittest.TestCase):
    def invoke(self, root, *extra):
        log = root / "game.log"
        log.write_text("", encoding="utf-8")
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--root",
                str(root),
                "--tag",
                "BRA",
                "--log",
                str(log),
                *extra,
            ],
            text=True,
            capture_output=True,
            check=False,
        )

    def test_partial_reports_missing_and_strict_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "events").mkdir()
            result = self.invoke(root, "--json")
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(
                [
                    report[k]["input_status"]
                    for k in ("focuses", "decisions", "events")
                ],
                ["missing", "missing", "scanned"],
            )
            strict = self.invoke(root, "--require-all-inputs")
            self.assertNotEqual(strict.returncode, 0)
            self.assertIn("common/national_focus", strict.stderr)

    def test_all_empty_and_nonmatching_tag_are_scanned(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in ("events", "common/national_focus", "common/decisions"):
                (root / path).mkdir(parents=True)
            for with_other_tag in (False, True):
                if with_other_tag:
                    (root / "common/national_focus/other.txt").write_text(
                        "focus = { id = USA_test }", encoding="utf-8"
                    )
                result = self.invoke(root, "--json", "--require-all-inputs")
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                for kind in ("focuses", "decisions", "events"):
                    self.assertEqual(report[kind]["input_status"], "scanned")
                    self.assertEqual(report[kind]["defined"], 0)

    def test_all_missing_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotEqual(self.invoke(Path(tmp), "--json").returncode, 0)
