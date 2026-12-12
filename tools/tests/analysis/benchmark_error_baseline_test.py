"""Regression tests for comparing complete error shapes across two headless logs."""

import contextlib
import io
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import benchmark_report as report


class ErrorBaselineTest(unittest.TestCase):
    def test_diff_is_by_shape_not_count_and_noise_is_ignored(self):
        with TemporaryDirectory() as temp:
            base = Path(temp) / "before.log"
            now = Path(temp) / "after.log"
            base.write_text("common 1\ngone 2\n", encoding="utf-8")
            now.write_text(
                "common 9\ncommon 8\nnew item\ncontext_type\n", encoding="utf-8"
            )
            argv = [
                "report",
                "errors",
                str(now),
                "--baseline",
                str(base),
                "--fail-on-new",
            ]
            output = io.StringIO()
            with patch.object(sys, "argv", argv), contextlib.redirect_stdout(output):
                self.assertEqual(report.main(), 1)
            self.assertIn("New: 1 shapes", output.getvalue())
            self.assertIn("Gone: 1 shapes", output.getvalue())
            self.assertNotIn("common", output.getvalue())
            now.write_text("common 3\n", encoding="utf-8")
            with patch.object(sys, "argv", argv), contextlib.redirect_stdout(output):
                self.assertEqual(report.main(), 0)
            prefix = "same context " * 26
            base.write_text(prefix + "old diagnostic\n", encoding="utf-8")
            now.write_text(prefix + "new diagnostic\n", encoding="utf-8")
            with patch.object(sys, "argv", argv), contextlib.redirect_stdout(output):
                self.assertEqual(report.main(), 1)
            self.assertIn(prefix + "old diagnostic", output.getvalue())
            self.assertIn(prefix + "new diagnostic", output.getvalue())
            now.write_text(
                prefix + "old diagnostic\n" + prefix + "new diagnostic\n",
                encoding="utf-8",
            )
            summary = io.StringIO()
            with (
                patch.object(sys, "argv", ["report", "errors", str(now)]),
                contextlib.redirect_stdout(summary),
            ):
                self.assertEqual(report.main(), 0)
            self.assertIn("2 lines in 1 shapes", summary.getvalue())
