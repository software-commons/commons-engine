"""One explicit input for each CLI option."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from commons_engine import __main__ as cli


class OptionTests(unittest.TestCase):
    def refused(self, argv):
        errors = StringIO()
        with patch.object(cli.Engine, "open") as opened, patch.object(Path, "read_bytes") as receipt:
            with redirect_stderr(errors), self.assertRaises(SystemExit) as stopped:
                cli.main(argv)
            self.assertEqual(stopped.exception.code, 2)
            opened.assert_not_called()
            receipt.assert_not_called()
        return errors.getvalue()

    def test_duplicate_option_never_reaches_the_reader(self):
        for option, first, second in [
            ("--input", "-", "{}"),
            ("--sha256", "0" * 64, "1" * 64),
            ("--receipt", "first.json", "second.json"),
            ("--receipt-sha256", "2" * 64, "3" * 64),
            ("--replay-at", "2025-01-01T00:00:00Z", "2026-01-01T00:00:00Z"),
        ]:
            for a, b in [(first, first), (first, second), (second, first)]:
                with self.subTest(option=option, first=a, second=b):
                    message = self.refused([option, a, "example.json", option + "=" + b])
                    self.assertIn("supply only once", message)

    def test_abbreviations_are_not_options(self):
        for short in ("--in", "--sha", "--receip", "--receipt-s", "--repl"):
            with self.subTest(short=short):
                self.assertIn("unrecognized arguments", self.refused(["example.json", short + "=x"]))

    def test_cli_preserves_valid_forms_and_refuses_duplicates(self):
        root = Path(__file__).resolve().parents[1]
        cmd = [sys.executable, "-B", "-m", "commons_engine", "examples/observatories.json", "eligible"]
        text = b'{"id":"w","minimum":300}'

        def run(*args):
            return subprocess.run([*cmd, *args], cwd=root, input=text, capture_output=True, timeout=30)

        normal = run("--input", text.decode())
        self.assertEqual(normal.returncode, 0, normal.stderr)
        self.assertTrue(normal.stdout)
        self.assertEqual(run("--input=" + text.decode()).stdout, normal.stdout)
        self.assertEqual(run("--input", "-").stdout, normal.stdout)
        for args in (["--input=", "--input", "-"], ["--sha256", "a" * 64, "--sha256=" + "b" * 64]):
            rejected = run(*args)
            self.assertEqual((rejected.returncode, rejected.stdout), (2, b""))
            self.assertIn(b"supply only once", rejected.stderr)
