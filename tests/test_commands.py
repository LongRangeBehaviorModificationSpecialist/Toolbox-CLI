#!/usr/bin/env python3

"""Tests for timestamp analysis, scan exports and the extra subcommands."""

import csv
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

import main
from resources.encode_decode import EncodeDecode
from resources.encrypt_decrypt._pgp import PGP
from resources.time_converter import TimestampConverter

PASSWORD = "Str0ng!Passphrase"


class CommandTestCase(unittest.TestCase):


    def setUp(self):
        """Create a temporary folder and use a wide terminal."""
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        width = patch.dict(os.environ, {"COLUMNS": "200"})
        width.start()
        self.addCleanup(width.stop)


    def run_cli(self, *argv) -> str:
        """Run one subcommand and return what it printed."""
        out = io.StringIO()
        with redirect_stdout(out):
            main.cli([str(a) for a in argv])
        return out.getvalue()


    def assert_exit(self, code, *argv):
        """Check that a subcommand exits with the given code."""
        with redirect_stdout(io.StringIO()), \
                self.assertRaises(SystemExit) as caught:
            main.cli([str(a) for a in argv])
        self.assertEqual(caught.exception.code, code)


class TimeTests(CommandTestCase):


    def test_ticks_round_trip(self):
        """A .NET ticks value made by encode decodes to the same time."""
        converter = TimestampConverter(MagicMock())
        ticks = converter.encode("2026-06-15 12:00:00", "ticks")
        result = converter.decode(str(ticks["Microsoft Ticks"]))
        self.assertEqual(result["format"], "microsoft_ticks")
        self.assertTrue(result["iso_format"].startswith("2026-06-15T12:00:00"))


    def test_little_endian_hex(self):
        """Hex bytes stored little-endian are read in reverse order."""
        result = TimestampConverter(MagicMock()).decode("0x00F15365")
        self.assertEqual(result["endianness"], "little")
        self.assertTrue(result["iso_format"].startswith("2023-11-14T22:13:20"))


    def test_analyze_command_lists_interpretations(self):
        """'time analyze' shows more than one reading of a value."""
        out = self.run_cli("time", "analyze", "3800000000")
        self.assertIn("unix_seconds", out)
        self.assertIn("hfs_plus", out)


    def test_analyze_without_interpretations_fails(self):
        """A value with no valid reading exits with code 1."""
        self.assert_exit(1, "time", "analyze", "hello")


    def test_decode_command(self):
        """'time decode' prints the UTC and requested local time."""
        out = self.run_cli(
            "time", "decode", "1700000000", "--tz", "America/New_York"
        )
        self.assertIn("2023-11-14T22:13:20", out)
        self.assertIn("05:13:20 PM EST", out)


    def test_unknown_timezone_fails(self):
        """A misspelled timezone is an error, not silently ignored."""
        self.assert_exit(1, "time", "decode", "1700000000", "--tz", "Mars/Base")


    def test_encode_command(self):
        """'time encode' prints the requested format."""
        out = self.run_cli(
            "time", "encode", "2023-11-14 22:13:20", "--format", "unix"
        )
        self.assertIn("1700000000", out)


    def test_menu_analysis_action(self):
        """The time menu offers the analysis and it runs."""
        ui = MagicMock()
        ui.prompt.side_effect = ["3800000000", ""]
        app = main.Main(ui)
        node = app.config.main_categories["4"].submenu_categories["3"]
        out = io.StringIO()
        with redirect_stdout(out):
            app.run_action(node)
        ui.error.assert_not_called()
        self.assertIn("hfs_plus", out.getvalue())


class ExportTests(CommandTestCase):


    def setUp(self):
        """Add a folder holding one file with a wrong extension."""
        super().setUp()
        self.data = self.dir / "data"
        self.data.mkdir()
        (self.data / "a.png").write_bytes(b"%PDF-1.7")


    def test_exports(self):
        """'check' and 'detect' write a CSV file when asked."""
        for command in ("check", "detect"):
            with self.subTest(command):
                report = self.dir / f"{command}.csv"
                self.run_cli(command, self.data, "--export", report)
                with open(report, newline="", encoding="utf-8") as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(len(rows), 1)


    def test_json_output_is_only_json(self):
        """With --json the standard output parses as JSON."""
        for command, key in (("check", "path"), ("detect", "file_name")):
            with self.subTest(command):
                rows = json.loads(self.run_cli(command, self.data, "--json"))
                self.assertTrue(rows[0][key].endswith("a.png"))


    def test_json_with_export_stays_clean(self):
        """The export message does not end up in the JSON."""
        report = self.dir / "r.csv"
        out = self.run_cli("check", self.data, "--json", "--export", report)
        json.loads(out)
        self.assertTrue(report.is_file())


    def test_export_does_not_overwrite_without_consent(self):
        """An existing report is kept when the user says no."""
        report = self.dir / "r.csv"
        report.write_text("keep me")
        with patch("rich.prompt.Confirm.ask", return_value=False):
            self.assert_exit(1, "check", self.data, "--export", report)
        self.assertEqual(report.read_text(), "keep me")


class RotateTests(CommandTestCase):


    def test_rotate_command(self):
        """'convert rotate' applies the shift without prompting."""
        out = self.run_cli("convert", "rotate", "Hello", "--shift", "13")
        self.assertIn("Uryyb", out)


    def test_large_and_negative_shifts_wrap(self):
        """Shifts outside 0-25 wrap around the alphabet."""
        converter = EncodeDecode(MagicMock())
        self.assertEqual(converter.run_rotate_string("abc", 27), "bcd")
        self.assertEqual(converter.run_rotate_string("abc", -27), "zab")


    def test_rotate_needs_a_shift(self):
        """Leaving out --shift is an error."""
        self.assert_exit(1, "convert", "rotate", "Hello")


class KeyTests(CommandTestCase):


    def make_key(self) -> Path:
        """Create a random key file through the command line."""
        self.run_cli("key", "create", "test", "-o", self.dir / "keys")
        return next((self.dir / "keys").glob("*_test.key"))


    def test_file_round_trip(self):
        """A file survives encryption and decryption with a new key file."""
        key = self.make_key()
        target = self.dir / "a.txt"
        target.write_text("hello")
        self.run_cli("key", "encrypt", target, "--key-file", key)
        target.unlink()
        self.run_cli(
            "key", "decrypt", f"{target}.encrypted", "--key-file", key
        )
        self.assertEqual(target.read_text(), "hello")


    def test_password_key_and_verify_file(self):
        """A password-derived key writes its salt and verification file."""
        with patch("utils.get_confirmed_password", return_value=PASSWORD):
            self.run_cli(
                "key", "create", "pw", "-o", self.dir,
                "--password", "--verify-file",
            )
        for pattern in ("*_pw.key", "*_pw.salt", "*_pw.key.sha256"):
            self.assertEqual(len(list(self.dir.glob(pattern))), 1, pattern)


    def test_folder_failure_exits_nonzero(self):
        """A file that cannot be decrypted makes a folder run fail."""
        key = self.make_key()
        data = self.dir / "data"
        data.mkdir()
        (data / "bad.encrypted").write_bytes(b"not a token")
        with patch("rich.prompt.Confirm.ask", return_value=True):
            self.assert_exit(
                1, "key", "decrypt", data, "--key-file", key
            )


@unittest.skipUnless(shutil.which("gpg"), "gpg is not installed")
class PgpCommandTests(CommandTestCase):


    def setUp(self):
        """Use a temporary keyring for every test."""
        super().setUp()
        home = self.dir / "home"
        home.mkdir()
        env = patch.dict(os.environ, {"GNUPGHOME": str(home)})
        env.start()
        self.addCleanup(env.stop)
        self.target = self.dir / "a.txt"
        self.target.write_text("hello")


    def make_key(self):
        """Put a small signing and encryption key in the keyring."""
        gpg = PGP(ui=MagicMock()).gpg
        key = gpg.gen_key(gpg.gen_key_input(
            key_type="RSA", key_length=2048, subkey_type="RSA",
            subkey_length=2048, name_email="t@example.com",
            passphrase=PASSWORD,
        ))
        self.assertTrue(key.fingerprint, key.stderr)
        return gpg, key.fingerprint


    def test_password_round_trip(self):
        """'pgp encrypt --password' can be undone by 'pgp decrypt'."""
        with patch("utils.get_confirmed_password", return_value=PASSWORD):
            self.run_cli("pgp", "encrypt", self.target, "--password")
        self.target.unlink()
        with patch("main.getpass", return_value=PASSWORD):
            self.run_cli("pgp", "decrypt", f"{self.target}.pgp")
        self.assertEqual(self.target.read_text(), "hello")


    def test_recipient_folder_round_trip(self):
        """A folder encrypted to a recipient can be decrypted again."""
        self.make_key()
        data = self.dir / "data"
        data.mkdir()
        (data / "b.txt").write_text("world")
        with patch("rich.prompt.Confirm.ask", return_value=True):
            self.run_cli("pgp", "encrypt", data, "-R", "t@example.com")
            (data / "b.txt").unlink()
            with patch("main.getpass", return_value=PASSWORD):
                self.run_cli("pgp", "decrypt", data)
        self.assertEqual((data / "b.txt").read_text(), "world")


    def test_encrypt_needs_one_method(self):
        """Encrypting with neither a password nor a recipient fails."""
        with patch("sys.stderr"):
            self.assert_exit(2, "pgp", "encrypt", self.target)


    def test_import_sign_and_verify(self):
        """An imported key signs a file and the signature verifies."""
        gpg, fingerprint = self.make_key()
        key_file = self.dir / "secret.asc"
        key_file.write_text(gpg.export_keys(
            fingerprint, secret=True, passphrase=PASSWORD
        ))
        other = self.dir / "other"
        other.mkdir()
        with patch.dict(os.environ, {"GNUPGHOME": str(other)}):
            self.run_cli("pgp", "import", key_file)
            with patch("main.getpass", return_value=PASSWORD):
                self.run_cli(
                    "pgp", "sign", self.target, "--signer", "t@example.com"
                )
            signature = f"{self.target}.sig"
            self.run_cli("pgp", "verify", signature, self.target)
            self.target.write_text("changed")
            self.assert_exit(1, "pgp", "verify", signature, self.target)


if __name__ == "__main__":
    unittest.main()
