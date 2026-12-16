import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.standardization.fold_treasury_math import fold, main


class TreasuryFoldTest(unittest.TestCase):
    def test_statement_forms_scope_and_order(self):
        for scope in ("_variable", "_temp_variable"):
            for long_set in (False, True):
                with self.subTest(scope=scope, long_set=long_set):
                    set_body = (
                        "var = treasury_change value = gdp_total"
                        if long_set
                        else "treasury_change = gdp_total"
                    )
                    rows = [
                        f"set{scope} = {{ {set_body} }}",
                        f"multiply{scope} = {{ treasury_change = -0.003 }}",
                        f"divide{scope} = {{",
                        "  var = treasury_change",
                        "  value = 2",
                        "}",
                        f"add_to{scope} = {{ var = treasury_change value = levy }}",
                        f"subtract_from{scope} = {{ treasury_change = 1 }}",
                        "modify_treasury_effect = yes",
                    ]
                    expected = (
                        f"set{scope} = {{ treasury_change = {{ value = gdp_total "
                        "multiply = -0.003 divide = 2 add = levy subtract = 1 } }\n"
                        "modify_treasury_effect = yes\n"
                    )
                    result = fold("\n".join(rows) + "\n")
                    self.assertEqual(result, expected)
                    self.assertEqual(fold(result), result)

    def test_untouched_boundaries(self):
        start = "\tset_temp_variable = { treasury_change = gdp_total }\n"
        step = "\tmultiply_temp_variable = { treasury_change = -0.003 }\n"
        for barrier in ("# why\n", "\n", "if = { always = yes }\n", "other = yes\n"):
            source = start + barrier + step
            self.assertEqual(fold(source), source)
        for changed in (
            step.lstrip(),
            step.replace("_temp_variable", "_variable"),
            step.replace("treasury_change", "other"),
            step.replace("}", "} # why"),
            step.replace("-0.003", "{ value = 2 }"),
            step.replace("-0.003", "FROM.x"),
            step.replace("-0.003", "treasury_change"),
            step.replace("-0.003", "1.0004"),
        ):
            self.assertEqual(fold(start + changed), start + changed)
        for value in ("0", "-0.000", "unknown", "treasury_change"):
            unsafe = (
                start
                + step
                + step.replace("multiply", "divide").replace("-0.003", value)
            )
            self.assertEqual(fold(unsafe), unsafe)
        quoted = 'log = "multiple lines\n' + start + step + '"\n'
        self.assertEqual(fold(quoted), quoted)

    def test_encoding_scope_and_opt_in(self):
        source = (
            "\ufeff\tset_variable = { example = 1 }\r\n"
            "\tadd_to_variable = { example = 2 }"
        )
        self.assertEqual(fold(source), source)
        self.assertEqual(
            fold(source, True),
            "\ufeff\tset_variable = { example = { value = 1 add = 2 } }",
        )

    def test_cli_previews_without_editing(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "example.txt"
            original = (
                b"\tset_variable = { treasury_change = gdp_total }\r\n"
                b"\tmultiply_variable = { treasury_change = -0.003 }\r\n"
            )
            p.write_bytes(original)
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main([tmp, str(p)]), 0)
            self.assertEqual(p.read_bytes(), original)
            self.assertEqual(output.getvalue().count("@@ -"), 1)
            self.assertIn("value = gdp_total multiply = -0.003", output.getvalue())

    def test_cli_rejects_a_missing_path(self):
        with TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "missing.txt")
            with redirect_stderr(io.StringIO()) as error:
                with self.assertRaises(SystemExit) as exit_:
                    main([missing])
            self.assertEqual(exit_.exception.code, 2)
            self.assertIn(f"not a file or directory: {missing}", error.getvalue())

    def test_cli_marks_a_last_line_without_a_newline(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "example.txt"
            p.write_bytes(
                b"set_variable = { treasury_change = gdp_total }\n"
                b"multiply_variable = { treasury_change = 2 }"
            )
            output = io.StringIO()
            with redirect_stdout(output):
                main([str(p)])
            self.assertIn("\n\\ No newline at end of file\n", output.getvalue())

    def test_statement_shapes_at_the_edges(self):
        start = "set_variable = { treasury_change = gdp_total }\n"
        step = "multiply_variable = { treasury_change = 2 }\n"
        folded = (
            "set_variable = { treasury_change = { value = gdp_total multiply = 2 } }\n"
        )
        # A hash inside a closed string does not hide the statements after it.
        self.assertEqual(
            fold('log = "a # b"\n' + start + step), 'log = "a # b"\n' + folded
        )
        long_step = (
            "multiply_variable = {\n\tvar = treasury_change\n\tvalue = 2\n"
            "\tother = 3\n}\n"
        )
        self.assertEqual(fold(start + long_step), start + long_step)
        unmatched = "multiply_variable = {\n\t= = }\n"
        self.assertEqual(fold(start + unmatched), start + unmatched)
        # `var` and `value` are field names, never the variable.
        for field in ("var", "value"):
            fields = (
                f"set_variable = {{ {field} = 1 }}\n"
                f"multiply_variable = {{ {field} = 2 }}\n"
            )
            self.assertEqual(fold(fields, True), fields)
