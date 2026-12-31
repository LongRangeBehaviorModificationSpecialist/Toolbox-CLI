#!/usr/bin/env python3

import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

import main
import utils


class MenuAndCliTests(unittest.TestCase):


    def setUp(self):
        """Create a temporary folder holding one small text file."""
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        (self.dir / "a.txt").write_text("hello")


    def test_every_menu_action_exists(self):
        """Every menu item points to a method that exists on its class."""
        app = main.Main(MagicMock())

        def walk(entries):
            """Check each menu item, recursing into submenus."""
            for node in entries.values():
                if main.children(node):
                    walk(main.children(node))
                    continue
                with self.subTest(node.label):
                    path, name = main.MODULES[node.handler_module].split(":")
                    cls = getattr(__import__(path, fromlist=[name]), name)
                    self.assertTrue(callable(getattr(cls, node.handler_method)))

        walk(app.config.main_categories)


    def test_cancel_returns_to_menu(self):
        """Ctrl+C during an action shows a warning and does not exit."""
        app = main.Main(MagicMock())
        app._modules["hashing"] = MagicMock(
            run_hash_with_ui_selection=MagicMock(side_effect=KeyboardInterrupt)
        )
        app.run_action(app.config.main_categories["5"].submenu_categories["1"])
        app.ui.warning.assert_called_with("Operation cancelled.")


    def test_bad_path_is_asked_again(self):
        """An invalid file path makes the prompt repeat."""
        ui = MagicMock()
        ui.prompt.side_effect = ["nope", str(self.dir / "a.txt")]
        self.assertEqual(utils.get_file_path(ui), str(self.dir / "a.txt"))


    def test_folder_work_can_be_declined(self):
        """Declining the confirmation processes no files."""
        ui = MagicMock()
        ui.confirm.return_value = False
        self.assertEqual(list(utils.confirm_and_track(ui, [1], "encrypt")), [])


    def test_hash_command(self):
        """The hash subcommand prints the expected SHA-256 digest."""
        out = io.StringIO()
        with redirect_stdout(out):
            main.cli(["hash", str(self.dir / "a.txt"), "--sha256"])
        self.assertIn("2cf24dba", out.getvalue())


    def test_encrypt_decrypt_commands(self):
        """A file survives an encrypt and decrypt round trip on the command
        line.
        """
        target = self.dir / "a.txt"
        with patch("utils.get_confirmed_password", return_value="pw"):
            main.cli(["encrypt", str(target)])
        target.unlink()
        with patch("main.getpass", return_value="pw"):
            main.cli(["decrypt", str(target) + ".encrypted"])
        self.assertEqual(target.read_text(), "hello")


    def test_folder_failure_exits_nonzero(self):
        """A file that cannot be decrypted makes a folder run exit with code 1.
        """
        (self.dir / "bad.encrypted").write_bytes(b"not really encrypted")
        with patch("main.getpass", return_value="pw"), \
                patch("rich.prompt.Confirm.ask", return_value=True), \
                self.assertRaises(SystemExit) as caught:
            main.cli(["decrypt", str(self.dir)])
        self.assertEqual(caught.exception.code, 1)


    def test_missing_path_exits_nonzero(self):
        """A path that does not exist exits with code 1."""
        with self.assertRaises(SystemExit) as caught:
            main.cli(["check", str(self.dir / "missing")])
        self.assertEqual(caught.exception.code, 1)
