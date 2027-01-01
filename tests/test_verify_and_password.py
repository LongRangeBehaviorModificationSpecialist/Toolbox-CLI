#!/usr/bin/env python3

"""Tests for hash verification and password generation."""

import hashlib
import io
import os
import shutil
import string
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

import main
import utils
from resources.encrypt_decrypt._pgp import PGP
from resources.password import AMBIGUOUS, generate_password


class CliTestCase(unittest.TestCase):


    def setUp(self):
        """Create a temporary folder holding two files."""
        width = patch.dict(os.environ, {"COLUMNS": "200"})
        width.start()
        self.addCleanup(width.stop)
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.data = self.dir / "data"
        (self.data / "sub").mkdir(parents=True)
        (self.data / "a.txt").write_text("hello")
        (self.data / "sub" / "b.txt").write_text("world")


    def run_cli(self, *argv) -> tuple:
        """Run one command and return its exit code and output."""
        out = io.StringIO()
        code = 0
        with redirect_stdout(out), redirect_stderr(out):
            try:
                main.cli([str(a) for a in argv])
            except SystemExit as err:
                code = err.code
        return code, out.getvalue()


class VerifyFileTests(CliTestCase):


    def test_matching_hash_for_each_algorithm(self):
        """The algorithm is worked out from the length of the hash."""
        target = self.data / "a.txt"
        for name in ("md5", "sha1", "sha256", "sha512", "blake2b"):
            with self.subTest(name):
                digest = hashlib.new(name, b"hello").hexdigest()
                code, out = self.run_cli(
                    "hash", target, "--verify", f"  {digest.upper()} "
                )
                self.assertEqual(code, 0, out)
                self.assertIn(f"MATCH ({name.upper()})", out.upper())


    def test_mismatch_fails(self):
        """A wrong hash exits with code 1."""
        code, out = self.run_cli(
            "hash", self.data / "a.txt", "--verify", "0" * 64
        )
        self.assertEqual(code, 1)
        self.assertIn("MISMATCH", out)


    def test_invalid_hash_is_rejected(self):
        """A value that cannot be a hash is an error, not a mismatch."""
        code, out = self.run_cli(
            "hash", self.data / "a.txt", "--verify", "nonsense"
        )
        self.assertEqual(code, 1)
        self.assertNotIn("MISMATCH", out)


class ManifestTests(CliTestCase):


    def setUp(self):
        """Save the folder's hashes."""
        super().setUp()
        self.manifest = self.dir / "hashes.json"
        code, out = self.run_cli(
            "hash", self.data, "-r", "--save", self.manifest
        )
        self.assertEqual(code, 0, out)


    def check(self):
        """Check the folder against the saved hashes."""
        return self.run_cli("hash", self.data, "--check", self.manifest)


    def test_unchanged_folder_passes(self):
        """Nothing is reported for an unchanged folder."""
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("Unchanged: 2", out)


    def test_changes_are_reported(self):
        """Changed, missing and new files are each listed."""
        (self.data / "a.txt").write_text("tampered")
        (self.data / "sub" / "b.txt").unlink()
        (self.data / "c.txt").write_text("new")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("CHANGED => a.txt", out)
        self.assertIn("MISSING => sub/b.txt", out)
        self.assertIn("NEW => c.txt", out)


    def test_manifest_inside_the_folder_is_ignored(self):
        """A manifest saved in the folder does not count as a new file."""
        inside = self.data / "hashes.json"
        self.run_cli("hash", self.data, "--save", inside)
        code, out = self.run_cli("hash", self.data, "--check", inside)
        self.assertEqual(code, 0, out)


    def test_unreadable_file_fails(self):
        """A file that cannot be read is an error, not a pass."""
        with patch(
            "resources.hashing.Hashing._compute_hashes_for_file",
            side_effect=PermissionError("locked"),
        ):
            code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("ERROR => a.txt", out)


    def test_not_a_manifest(self):
        """A file with other contents gives a clear error."""
        self.manifest.write_text("[]")
        code, out = self.check()
        self.assertEqual(code, 1)
        self.assertIn("Not a saved hash file", out)


class PasswordTests(CliTestCase):


    def test_default_password_uses_every_character_type(self):
        """The default is 20 characters of all four types."""
        for _ in range(200):
            password = generate_password()
            self.assertEqual(len(password), 20)
            for group in (string.ascii_lowercase, string.ascii_uppercase,
                          string.digits, string.punctuation):
                self.assertTrue(set(password) & set(group), password)


    def test_options(self):
        """Character types and look-alike characters can be left out."""
        password = generate_password(
            200, upper=False, symbols=False, ambiguous=False
        )
        allowed = set(string.ascii_lowercase + string.digits) - set(AMBIGUOUS)
        self.assertTrue(set(password) <= allowed, password)


    def test_impossible_requests(self):
        """Too short, or no character types, is an error."""
        with self.assertRaises(ValueError):
            generate_password(3)
        with self.assertRaises(ValueError):
            generate_password(
                lower=False, upper=False, digits=False, symbols=False
            )


    def test_command(self):
        """'password' prints the requested number of passwords as they are."""
        with patch(
            "resources.password.generate_password", return_value="a[b]c[/]"
        ):
            code, out = self.run_cli("password", "--count", "3")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.split(), ["a[b]c[/]"] * 3)


    def test_command_options(self):
        """Length and character options reach the generator."""
        code, out = self.run_cli(
            "password", "--length", "32", "--no-symbols"
        )
        self.assertEqual(len(out.strip()), 32)
        self.assertTrue(out.strip().isalnum(), out)


    def test_menu(self):
        """The menu action prints passwords using the default answers."""
        ui = MagicMock()
        ui.prompt.side_effect = ["16", "2"]
        ui.confirm.return_value = True
        app = main.Main(ui)
        node = app.config.main_categories["6"].submenu_categories["1"]
        out = io.StringIO()
        with redirect_stdout(out):
            app.run_action(node)
        ui.error.assert_not_called()
        self.assertEqual(len(out.getvalue().split()), 2)


class PgpPromptTests(unittest.TestCase):


    def test_menu_encryption_uses_the_confirmed_password_prompt(self):
        """PGP password encryption asks twice and can generate one."""
        for handler in ("_handle_pgp_process_file",
                        "_handle_pgp_process_folder"):
            with self.subTest(handler):
                pgp = PGP.__new__(PGP)
                pgp.ui = MagicMock()
                # file: method "1"; folder: no recipient, go symmetric
                pgp.ui.prompt.side_effect = (
                    ["1", ""] if handler.endswith("file") else [""]
                )
                pgp.ui.confirm.return_value = True
                with patch("utils.get_confirmed_password",
                           return_value="pw") as ask, \
                        patch("utils.get_file_path", return_value="f"), \
                        patch("utils.get_directory_path",
                              return_value="."), \
                        patch.object(PGP, "pgp_process_file") as one, \
                        patch.object(PGP, "pgp_process_folder",
                                     return_value=[]) as many:
                    getattr(pgp, handler)("encrypt")
                ask.assert_called_once()
                used = one if handler.endswith("file") else many
                self.assertEqual(used.call_args.kwargs["password"], "pw")


class PasswordPromptTests(unittest.TestCase):


    def ask(self, prompts, confirms):
        """Run the password prompt with scripted answers."""
        ui = MagicMock()
        ui.prompt.side_effect = prompts
        ui.confirm.side_effect = confirms
        with redirect_stdout(io.StringIO()) as out:
            return utils.get_confirmed_password(ui), out.getvalue()


    def test_empty_answer_offers_a_generated_password(self):
        """Accepting the offer returns the password that was shown."""
        password, shown = self.ask([""], [True, True])
        self.assertEqual(len(password), 20)
        self.assertIn(password, shown)


    def test_unsaved_generated_password_is_not_used(self):
        """Without confirming it was saved, the user is asked again."""
        password, _ = self.ask(["", "typed", "typed"], [True, False])
        self.assertEqual(password, "typed")


    def test_declining_the_offer_asks_again(self):
        """Declining keeps the normal typed password flow."""
        password, _ = self.ask(["", "typed", "typed"], [False])
        self.assertEqual(password, "typed")


if __name__ == "__main__":
    unittest.main()
