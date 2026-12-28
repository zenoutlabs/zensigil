"""Read actual command output. Source coordinates and terminal cells differ."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from zensigil.__main__ import source_excerpt


class DiagnosticDisplay(unittest.TestCase):
    def check_bad_source(self, source, *flags, ending="\n"):
        # Text-mode pipes translate LF to CRLF on Windows. The CLI reads bytes.
        result = subprocess.run(
            [sys.executable, "-m", "zensigil", "check", "-", *flags],
            input=(source + ending).encode("utf-8"), env=dict(os.environ, PYTHONUTF8="1"),
            cwd=Path(__file__).resolve().parents[1], capture_output=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 1, result)
        result.stdout = result.stdout.decode("utf-8")
        result.stderr = result.stderr.decode("utf-8")
        return result

    def test_caret_under_unexpected_token(self):
        for source, shown, cells in (
            ('emit "X" @', 'emit "X" @', 9),
            ('emit\t"x" @', 'emit\\t"x" @', 10),
            ('emit "東京" @', 'emit "東京" @', 12),
            ('emit "e\u0301" @', 'emit "e\u0301" @', 9),
        ):
            with self.subTest(source=source):
                result = self.check_bad_source(source)
                self.assertEqual(result.stdout, "")
                header, excerpt, caret, *rest = result.stderr.splitlines()
                self.assertIn(f":1:{source.index('@') + 1} E_TOKEN", header)
                self.assertEqual(excerpt, "  " + shown)
                self.assertEqual(caret, " " * (cells + 2) + "^")
                self.assertIn("No proposals produced.", rest)

    def test_long_excerpt_preserves_error_and_json_keeps_full_source(self):
        source = 'emit\t"' + "a" * 200 + '" @ #' + "b" * 200
        result = self.check_bad_source(source)
        excerpt, caret = result.stderr.splitlines()[1:3]
        self.assertTrue(excerpt.startswith("  ...") and excerpt.endswith("..."))
        self.assertLessEqual(len(excerpt), 74)
        self.assertEqual(excerpt.index("@"), caret.index("^"))
        machine = self.check_bad_source(source, "--json")
        self.assertEqual(machine.stderr, "")
        error = json.loads(machine.stdout)["diagnostics"][0]
        self.assertEqual(error["source_line"], source)
        self.assertEqual(error["column"], source.index("@") + 1)

    def test_crlf_preserves_json_and_displays_like_lf(self):
        source = "emit @"
        lf = self.check_bad_source(source)
        crlf = self.check_bad_source(source, ending="\r\n")
        self.assertEqual(crlf.stderr, lf.stderr)
        machine = self.check_bad_source(source, "--json", ending="\r\n")
        error = json.loads(machine.stdout)["diagnostics"][0]
        self.assertEqual(error["source_line"], source + "\r")
        self.assertEqual(error["column"], 6)

    def test_control_and_end_of_line(self):
        self.assertEqual(source_excerpt("a\x1b[31m", 2), ("a\\x1b[31m", 1))
        self.assertEqual(source_excerpt("abc\r", 4), ("abc", 3))
        self.assertEqual(source_excerpt("\tname", 1), ("\\tname", 0))
        self.assertEqual(source_excerpt("a\u202eb", 3), ("a\\u202eb", 7))
