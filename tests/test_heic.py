#!/usr/bin/env python3

"""Tests for converting HEIC photos."""

import io
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

import pillow_heif
from PIL import Image

import main
from resources.file_checker import FileTypeValidator
from resources.image_base64 import encode_image

pillow_heif.register_heif_opener()


class HeicTests(unittest.TestCase):


    def setUp(self):
        """Create a temporary folder holding one HEIC photo."""
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        width = patch.dict(os.environ, {"COLUMNS": "200"})
        width.start()
        self.addCleanup(width.stop)
        self.photo = self.make_heic(self.dir / "IMG_1.HEIC")


    def make_heic(self, path: Path) -> Path:
        """Save a small red HEIC image with a camera name in its EXIF."""
        exif = Image.Exif()
        exif[0x010F] = "TestCam"
        Image.new("RGB", (32, 16), "red").save(
            path, format="HEIF", exif=exif.tobytes()
        )
        return path


    def run_cli(self, *argv) -> int:
        """Run one command and return its exit code."""
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            try:
                main.cli([str(a) for a in argv])
            except SystemExit as stop:
                return stop.code
        return 0


    def test_converts_to_jpg_by_default_and_keeps_exif(self):
        """The JPG sits next to the photo with its size, colour and EXIF."""
        self.assertEqual(self.run_cli("image", "convert", self.photo), 0)
        with Image.open(self.dir / "IMG_1.jpg") as image:
            self.assertEqual((image.format, image.size), ("JPEG", (32, 16)))
            self.assertGreater(image.convert("RGB").getpixel((5, 5))[0], 200)
            self.assertEqual(image.getexif()[0x010F], "TestCam")


    def test_converts_to_png_in_another_folder(self):
        """--to and -o choose the format and destination."""
        out = self.dir / "out"
        code = self.run_cli(
            "image", "convert", self.photo, "--to", "png", "-o", out
        )
        self.assertEqual(code, 0)
        with Image.open(out / "IMG_1.png") as image:
            self.assertEqual(image.format, "PNG")


    def test_folder_conversion_continues_past_a_bad_file(self):
        """Good files convert, and the run reports the failure."""
        (self.dir / "sub").mkdir()
        self.make_heic(self.dir / "sub" / "IMG_2.heif")
        (self.dir / "broken.heic").write_bytes(b"not a photo")
        out = self.dir / "out"
        with patch("rich.prompt.Confirm.ask", return_value=True):
            code = self.run_cli(
                "image", "convert", self.dir, "-r", "-o", out
            )
        self.assertEqual(code, 1)
        self.assertEqual(
            sorted(p.relative_to(out).as_posix() for p in out.rglob("*.*")),
            ["IMG_1.jpg", "sub/IMG_2.jpg"],
        )


    def test_existing_file_is_kept_unless_confirmed(self):
        """Converting asks before replacing a file."""
        target = self.dir / "IMG_1.jpg"
        target.write_bytes(b"original")
        with patch("rich.prompt.Confirm.ask", return_value=False):
            self.assertEqual(
                self.run_cli("image", "convert", self.photo), 1
            )
        self.assertEqual(target.read_bytes(), b"original")


    def test_non_heic_file_is_rejected(self):
        """Only HEIC and HEIF files are converted."""
        other = self.dir / "a.txt"
        other.write_text("hello")
        self.assertEqual(self.run_cli("image", "convert", other), 1)


    def test_heic_can_be_base64_encoded(self):
        """HEIC photos are recognised by the Base64 converter."""
        self.assertTrue(
            encode_image(self.photo, data_uri=True)
            .startswith("data:image/heic;base64,")
        )


    def test_type_checker_accepts_any_header_length(self):
        """HEIC and HEIF files match whatever the size of their first box."""
        checker = FileTypeValidator(ui=MagicMock())
        for size in (0x18, 0x1C, 0x24, 0x2C):
            for brand in (b"heic", b"heix", b"mif1"):
                for name in ("a.heic", "a.heif"):
                    with self.subTest(size=size, brand=brand, name=name):
                        path = self.dir / name
                        path.write_bytes(
                            size.to_bytes(4, "big") + b"ftyp" + brand
                            + bytes(8)
                        )
                        self.assertTrue(checker.validate_file_type(path)[0])
        self.assertTrue(checker.validate_file_type(self.photo)[0])


    def test_type_checker_flags_a_renamed_heic(self):
        """A HEIC photo with another extension is reported as HEIC."""
        renamed = self.dir / "clip.mp4"
        shutil.copy(self.photo, renamed)
        valid, detected, _ = FileTypeValidator(
            ui=MagicMock()
        ).validate_file_type(renamed)
        self.assertEqual((valid, detected), (False, [".heic", ".heif"]))


    def test_menu_action(self):
        """The menu converts the chosen photo."""
        ui = MagicMock()
        ui.prompt.side_effect = [str(self.photo), "png"]
        app = main.Main(ui)
        menu = app.config.main_categories["7"].submenu_categories
        app.run_action(menu["3"])
        ui.error.assert_not_called()
        self.assertTrue((self.dir / "IMG_1.png").is_file())


if __name__ == "__main__":
    unittest.main()
