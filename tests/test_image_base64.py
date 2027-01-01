#!/usr/bin/env python3

"""Tests for converting images to and from Base64."""

import base64
import io
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

import main

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256))
ENCODED = base64.b64encode(PNG).decode()


class ImageBase64Tests(unittest.TestCase):


    def setUp(self):
        """Create a temporary folder holding one image."""
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        width = patch.dict(os.environ, {"COLUMNS": "200"})
        width.start()
        self.addCleanup(width.stop)
        self.image = self.dir / "photo.png"
        self.image.write_bytes(PNG)


    def run_cli(self, *argv) -> tuple:
        """Run one command and return its exit code and output."""
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with redirect_stdout(out), redirect_stderr(err):
            try:
                main.cli([str(a) for a in argv])
            except SystemExit as stop:
                code = stop.code
        return code, out.getvalue()


    def decode_text(self, text, *extra, encoding="utf-8") -> int:
        """Write text to in.txt and decode it."""
        source = self.dir / "in.txt"
        source.write_text(text, encoding=encoding)
        return self.run_cli("image", "decode", source, *extra)[0]


    def test_encode_prints_only_base64(self):
        """Without -o the output can be piped straight on."""
        code, out = self.run_cli("image", "encode", self.image)
        self.assertEqual((code, out.strip()), (0, ENCODED))


    def test_encode_data_uri(self):
        """--data-uri adds the image's media type."""
        out = self.run_cli("image", "encode", self.image, "--data-uri")[1]
        self.assertEqual(out.strip(), f"data:image/png;base64,{ENCODED}")


    def test_round_trip_through_a_file(self):
        """An encoded file decodes back to the original image."""
        text = self.dir / "photo.png.b64.txt"
        self.run_cli("image", "encode", self.image, "-o", text)
        self.image.unlink()
        code, _ = self.run_cli("image", "decode", text)
        self.assertEqual(code, 0)
        self.assertEqual(self.image.read_bytes(), PNG)


    def test_decode_accepts_data_uri_and_line_breaks(self):
        """Wrapped data URIs saved by other tools still decode."""
        wrapped = "\n".join(
            ENCODED[i:i + 76] for i in range(0, len(ENCODED), 76)
        )
        for encoding in ("utf-8-sig", "utf-16"):
            with self.subTest(encoding):
                target = self.dir / f"{encoding}.png"
                code = self.decode_text(
                    f"data:image/png;base64,{wrapped}\n",
                    "-o", target, encoding=encoding,
                )
                self.assertEqual(code, 0)
                self.assertEqual(target.read_bytes(), PNG)


    def test_decode_adds_the_right_extension(self):
        """The file type comes from the data."""
        self.assertEqual(self.decode_text(ENCODED, "-o", self.dir / "x"), 0)
        self.assertEqual((self.dir / "x.png").read_bytes(), PNG)


    def test_rejects_bad_input(self):
        """Invalid Base64, non-images and non-text files write nothing."""
        cases = {
            "garbage": "not base64 !!!",
            "not an image": base64.b64encode(b"MZ program").decode(),
            "empty": "",
        }
        for name, text in cases.items():
            with self.subTest(name):
                target = self.dir / "out.png"
                self.assertEqual(self.decode_text(text, "-o", target), 1)
                self.assertFalse(target.exists())
        self.assertEqual(self.run_cli("image", "decode", self.image)[0], 1)


    def test_encoding_a_non_image_fails(self):
        """Only image files are encoded."""
        other = self.dir / "a.txt"
        other.write_text("hello")
        self.assertEqual(self.run_cli("image", "encode", other)[0], 1)


    def test_existing_file_is_kept_unless_confirmed(self):
        """Decoding asks before replacing a file."""
        target = self.dir / "keep.png"
        target.write_bytes(b"original")
        with patch("rich.prompt.Confirm.ask", return_value=False):
            self.assertEqual(self.decode_text(ENCODED, "-o", target), 1)
        self.assertEqual(target.read_bytes(), b"original")


    def test_menu_actions(self):
        """Both menu actions work with the default output names."""
        ui = MagicMock()
        app = main.Main(ui)
        menu = app.config.main_categories["7"].submenu_categories
        text = self.dir / "photo.png.b64.txt"

        ui.prompt.side_effect = [str(self.image), str(text)]
        ui.confirm.return_value = False
        app.run_action(menu["1"])
        self.image.unlink()

        ui.prompt.side_effect = [str(text), str(self.image)]
        app.run_action(menu["2"])

        ui.error.assert_not_called()
        self.assertEqual(self.image.read_bytes(), PNG)


if __name__ == "__main__":
    unittest.main()
