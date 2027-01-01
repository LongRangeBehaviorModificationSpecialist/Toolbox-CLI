#!/usr/bin/env python3

"""Convert HEIC/HEIF photos to JPG or PNG."""

import os
from pathlib import Path

from rich.markup import escape

from config.log_config import get_logger
import utils
from utils import UIHandlerProtocol, RichUIHandler, get_time


logger = get_logger("heic")

HEIC_SUFFIXES = (".heic", ".heif")
# Output extension => Pillow format name
FORMATS = {"jpg": "JPEG", "png": "PNG"}


class HeicConverter:

    def __init__(self, ui: UIHandlerProtocol | None = None) -> None:
        """Use the given UI handler, or create a Rich one."""
        self.ui = ui or RichUIHandler(get_time=get_time)
        self.failed: list = []


    def convert_file(
            self,
            source: Path | str,
            output_dir: Path | str | None = None,
            to: str = "jpg",
            quality: int = 95
    ) -> Path:
        """Convert one photo, keeping its EXIF data and colour profile.
        Only the main image of a multi-image file is converted.

        Args:
            source: HEIC or HEIF file.
            output_dir: Destination folder. Next to the source if None.
            to: 'jpg' or 'png'.
            quality: JPG quality from 1 to 100.

        Returns:
            Path: Path of the new image.
        """
        # Imported here so the rest of the app runs without these packages
        from PIL import Image
        from pillow_heif import register_heif_opener
        register_heif_opener()

        source = Path(source)
        if source.suffix.lower() not in HEIC_SUFFIXES:
            raise ValueError(f"Not a HEIC or HEIF file => '{source}'.")
        if to not in FORMATS:
            raise ValueError(f"Choose jpg or png, not '{to}'.")

        folder = Path(output_dir) if output_dir else source.parent
        output = folder / f"{source.stem}.{to}"

        with Image.open(source) as image:
            options = {
                key: image.info[key]
                for key in ("exif", "icc_profile") if image.info.get(key)
            }
            if to == "jpg":
                image = image.convert("RGB")
                options["quality"] = quality

            utils.check_overwrite(self.ui, output)
            folder.mkdir(parents=True, exist_ok=True)
            # Write here first, so a failure leaves any existing file alone
            part = output.with_name(f"{output.name}.part")
            try:
                image.save(part, format=FORMATS[to], **options)
                os.replace(part, output)
            finally:
                part.unlink(missing_ok=True)

        self.ui.success(
            f"Converted {escape(source.name)} => {escape(str(output))}"
        )
        logger.info(f"Converted '{source}' => '{output}'.")
        return output


    def convert_folder(
            self,
            folder: Path | str,
            output_dir: Path | str | None = None,
            to: str = "jpg",
            quality: int = 95,
            recursive: bool = False
    ) -> list:
        """Convert every HEIC photo in a folder. Subfolders are mirrored in
        the output folder. Files that fail are listed in self.failed.
        """
        folder = Path(folder)
        found = folder.rglob("*") if recursive else folder.iterdir()
        photos = sorted(
            f for f in found
            if f.is_file() and f.suffix.lower() in HEIC_SUFFIXES
        )
        self.failed = []
        if not photos:
            self.ui.warning("No HEIC or HEIF files found.")
            return []

        converted = []
        for photo in utils.confirm_and_track(self.ui, photos, "convert"):
            destination = (
                Path(output_dir) / photo.parent.relative_to(folder)
                if output_dir else None
            )
            try:
                converted.append(
                    self.convert_file(photo, destination, to, quality)
                )
            except Exception as err:
                logger.error(f"Could not convert '{photo}' => {err}.")
                self.ui.error(
                    f"Could not convert {escape(photo.name)} => "
                    f"{escape(str(err))}"
                )
                self.failed.append(photo)

        self.ui.info(
            f"Converted: {len(converted)}  Failed: {len(self.failed)}"
        )
        return converted


    def run(self) -> None:
        """Prompt for a file or folder and a format, then convert."""
        path = Path(utils.ask_path(
            self.ui, "Path of the HEIC file or folder", Path.exists,
            "file or folder",
        ))
        to = self.ui.prompt(
            "Convert to", choices=list(FORMATS), default="jpg",
            show_choices=True,
        )
        if path.is_file():
            self.convert_file(path, to=to)
        else:
            recursive = utils.select_recursive_option(self.ui)
            self.convert_folder(path, to=to, recursive=recursive)
