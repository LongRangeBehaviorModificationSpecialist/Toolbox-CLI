#!/usr/bin/env python3

"""Run with: python -m unittest discover tests"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import utils
from resources.encode_decode import EncodeDecode
from resources.encrypt_decrypt._key import KEY
from resources.encrypt_decrypt._pgp import PGP
from resources.encrypt_decrypt.detect import EncryptionDetector
from resources.file_checker import FileTypeValidator
from resources.hashing import Hashing

PASSWORD = "Str0ng!Passphrase"


class FixTests(unittest.TestCase):


    def setUp(self):
        """Create a temporary folder that is removed after the test."""
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)


    def test_hex_conversions(self):
        """Hexadecimal input converts to the matching ASCII text."""
        results = EncodeDecode(MagicMock())._build_conversion_dict(
            "hexadecimal", "4869"
        )
        self.assertTrue(results["Validation OK"])
        self.assertEqual(results["Ascii"], "Hi")


    def test_every_conversion_succeeds(self):
        """Each input type converts "Hi" without an error."""
        samples = {
            "ascii": "Hi", "base64": "SGk=", "binary": "01001000 01101001",
            "decimal_int": "18537", "decimal_str": "72 105",
            "hexadecimal": "4869", "morse_code": ".... ..", "octal": "110 151",
        }
        converter = EncodeDecode(MagicMock())
        for input_type, value in samples.items():
            with self.subTest(input_type):
                results = converter._build_conversion_dict(input_type, value)
                self.assertTrue(results["Validation OK"], results.get("error"))


    def test_merged_signatures_match(self):
        """Headers from both of the former signature lists are recognised."""
        checker = FileTypeValidator(ui=MagicMock())
        cases = {
            "a.html": b"<!DOCTYPE html>",
            "b.html": b"<!doctype html>",
            "c.bz": b"BZh91AY",
        }
        for name, header in cases.items():
            path = self.dir / name
            path.write_bytes(header)
            with self.subTest(name):
                self.assertTrue(checker.validate_file_type(path)[0])


    def test_detector_verdicts(self):
        """Plain text is not flagged as encrypted and random bytes are."""
        detector = EncryptionDetector(MagicMock())
        cases = {
            b"hello": False,
            b"plain text " * 500: False,
            os.urandom(8192): True
        }
        for data, expected in cases.items():
            path = self.dir / "f.bin"
            path.write_bytes(data)
            self.assertEqual(detector.inspect_file(path)["is_encrypted"], expected)


    def test_overwrite_needs_a_yes(self):
        """Declining the overwrite prompt raises FileExistsError."""
        path = self.dir / "a"
        path.write_text("old")
        ui = MagicMock()
        ui.confirm.return_value = False
        with self.assertRaises(FileExistsError):
            utils.check_overwrite(ui, path)

    def test_unreadable_file_counts_as_failed(self):
        """A file that cannot be read is counted as failed, not successful."""
        (self.dir / "a").write_text("x")
        hashing = Hashing(MagicMock())
        with patch.object(
            hashing, "_compute_hashes_for_file",
            side_effect=PermissionError("no")
        ):
            result = hashing.compute_directory_hash(self.dir, ["md5"])
        self.assertEqual((result["Failed"], result["Successful"]), ("1", "0"))


    def test_password_derived_key_saves_salt(self):
        """Generating a key from a password also writes a .salt file."""
        ui = MagicMock()
        ui.prompt.side_effect = [str(self.dir), "k", PASSWORD, PASSWORD]
        ui.confirm.side_effect = [True, False]
        KEY(ui).generate_and_save_key()
        self.assertEqual(len(list(self.dir.glob("*.salt"))), 1)


    def test_detector_keeps_backslashes(self):
        """Windows paths typed into the detector keep their backslashes."""
        ui = MagicMock()
        ui.prompt.return_value = r'"C:\my dir\a.txt" C:\b.txt'
        detector = EncryptionDetector(ui)
        with patch.object(detector, "scan_files", create=True) as scan:
            detector._handle_inspect_file()
        self.assertEqual(
            scan.call_args.kwargs["file_paths"],
            [Path(r"C:\my dir\a.txt"), Path(r"C:\b.txt")],
        )


@unittest.skipUnless(shutil.which("gpg"), "gpg not installed")
class PgpTests(unittest.TestCase):


    def setUp(self):
        """Set up a throwaway GnuPG home, a PGP instance and a data folder."""
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        # A throwaway keyring, so the real one is never touched
        env = patch.dict(os.environ, {"GNUPGHOME": str(self.dir / "home")})
        env.start()
        self.addCleanup(env.stop)
        (self.dir / "home").mkdir()
        self.ui = MagicMock()
        self.pgp = PGP(ui=self.ui)
        self.data = self.dir / "data"
        self.data.mkdir()
        (self.data / "a.txt").write_text("hello")


    def test_folder_round_trip(self):
        """A folder survives symmetric PGP encryption and decryption."""
        done = self.pgp.pgp_process_folder(
            self.data, "encrypt", password=PASSWORD, symmetric=True
        )
        self.assertEqual(len(done), 1)
        (self.data / "a.txt").unlink()
        self.pgp.pgp_process_folder(
            self.data, "decrypt", password=PASSWORD, symmetric=True
        )
        self.assertEqual((self.data / "a.txt").read_text(), "hello")


    def test_single_file_uses_prompted_path(self):
        """Single-file encryption acts on the path the user typed."""
        self.ui.prompt.side_effect = [
            "1", PASSWORD, PASSWORD, str(self.data / "a.txt"), ""
        ]
        self.ui.confirm.return_value = False
        self.pgp._handle_pgp_process_file("encrypt")
        self.assertTrue((self.data / "a.txt.pgp").is_file())


    def test_failed_decrypt_keeps_existing_file(self):
        """A wrong password leaves the existing output file untouched."""
        source = self.data / "a.txt"
        encrypted = self.pgp.pgp_process_file(
            "encrypt", source, password=PASSWORD, symmetric=True
        )
        self.ui.confirm.return_value = True
        with self.assertRaises(RuntimeError):
            self.pgp.pgp_process_file(
                "decrypt", encrypted, password="wrong", symmetric=True
            )
        self.assertEqual(source.read_text(), "hello")


    def test_folder_menu_action(self):
        """The folder menu handler encrypts the files in the chosen folder."""
        self.ui.prompt.side_effect = [str(self.data), "", PASSWORD, PASSWORD]
        self.ui.confirm.side_effect = [False, True, False, True]
        self.pgp._handle_pgp_process_folder("encrypt")
        self.assertTrue((self.data / "a.txt.pgp").is_file())


    def test_sign_and_verify(self):
        """A detached signature made with a new key verifies."""
        key = self.pgp.gpg.gen_key(self.pgp.gpg.gen_key_input(
            name_email="t@example.com", passphrase=PASSWORD,
            key_type="RSA", key_length=2048,
        ))
        self.assertTrue(key.fingerprint, key.stderr)
        source = str(self.data / "a.txt")
        self.ui.prompt.side_effect = [source, "t@example.com", PASSWORD, "2"]
        signature = self.pgp.pgp_sign_file()
        self.ui.prompt.side_effect = [str(signature), source]
        self.assertTrue(self.pgp.pgp_verify_signature())


if __name__ == "__main__":
    unittest.main()
