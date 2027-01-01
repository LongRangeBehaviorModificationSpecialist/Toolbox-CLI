#!/usr/bin/env python3

"""Convert image files to Base64 text and back."""

import base64
import binascii
import codecs
from pathlib import Path

from rich.markup import escape

from config.log_config import get_logger
from resources.signatures import HEIF_BRANDS
import utils
from utils import UIHandlerProtocol, RichUIHandler, get_time


logger = get_logger("image_base64")


# Extension => (media type, other accepted extensions)
IMAGE_TYPES = {
    ".png": ("image/png", ()),
    ".jpg": ("image/jpeg", (".jpeg",)),
    ".gif": ("image/gif", ()),
    ".bmp": ("image/bmp", ()),
    ".webp": ("image/webp", ()),
    ".tif": ("image/tiff", (".tiff",)),
    ".ico": ("image/x-icon", ()),
    ".svg": ("image/svg+xml", ()),
    ".heic": ("image/heic", (".heif",)),
}


def image_extension(data: bytes) -> str:
    """Return the extension matching the data's header.

    Raises:
        ValueError: If the data is not a supported image.
    """
    headers = (
        (b"\x89PNG\r\n\x1a\n", ".png"),
        (b"\xff\xd8\xff", ".jpg"),
        (b"GIF87a", ".gif"),
        (b"GIF89a", ".gif"),
        (b"BM", ".bmp"),
        (b"II*\x00", ".tif"),
        (b"MM\x00*", ".tif"),
        (b"\x00\x00\x01\x00", ".ico"),
    )
    for header, extension in headers:
        if data.startswith(header):
            return extension
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ".webp"
    if data[4:8] == b"ftyp" and data[8:12] in HEIF_BRANDS:
        return ".heic"
    start = data[:1024].lstrip(codecs.BOM_UTF8).lstrip()
    if start.startswith((b"<svg", b"<?xml", b"<!--")) and b"<svg" in start:
        return ".svg"
    raise ValueError("Not a supported image.")


def encode_image(path: Path | str, data_uri: bool = False) -> str:
    """Return an image file as Base64 text."""
    data = Path(path).read_bytes()
    media_type = IMAGE_TYPES[image_extension(data)][0]
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{media_type};base64,{encoded}" if data_uri else encoded


def read_base64_file(path: Path | str) -> bytes:
    """Return the bytes held as Base64 (or a data URI) in a text file.

    Raises:
        ValueError: If the file does not hold valid Base64.
    """
    raw = Path(path).read_bytes()
    # Windows PowerShell redirection writes UTF-16
    utf16 = raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
    try:
        text = raw.decode("utf-16" if utf16 else "utf-8-sig").strip()
        if text.startswith("data:"):
            text = text.partition(",")[2]
        data = base64.b64decode("".join(text.split()), validate=True)
    except (UnicodeDecodeError, binascii.Error, ValueError) as err:
        raise ValueError(f"Not valid Base64 text => '{path}'.") from err
    if not data:
        raise ValueError(f"No Base64 data found => '{path}'.")
    return data


def default_image_path(source: Path | str) -> Path:
    """Suggest an image name: the text file's name without .txt and .b64."""
    path = Path(source)
    for suffix in (".txt", ".b64"):
        if path.suffix.lower() == suffix:
            path = path.with_suffix("")
    return path


class ImageConverter:

    def __init__(self, ui: UIHandlerProtocol | None = None) -> None:
        """Use the given UI handler, or create a Rich one."""
        self.ui = ui or RichUIHandler(get_time=get_time)


    def save_base64(
            self,
            image: Path | str,
            output: Path | str,
            data_uri: bool = False
    ) -> Path:
        """Write an image to a text file as Base64."""
        text = encode_image(image, data_uri)
        output = Path(output)
        utils.check_overwrite(self.ui, output)
        output.write_text(text, encoding="ascii")
        self._report(output)
        return output


    def save_image(
            self,
            source: Path | str,
            output: Path | str | None = None
    ) -> Path:
        """Decode a Base64 text file into an image file. The extension is
        added from the data if the output name has no image extension.
        """
        data = read_base64_file(source)
        extension = image_extension(data)
        output = Path(output) if output else default_image_path(source)

        accepted = (extension, *IMAGE_TYPES[extension][1])
        if output.suffix.lower() not in accepted:
            known = {e for k, v in IMAGE_TYPES.items() for e in (k, *v[1])}
            if output.suffix.lower() in known:
                self.ui.warning(
                    f"The data is a {extension} image, but the file is named "
                    f"{output.suffix}."
                )
            else:
                output = output.with_name(output.name + extension)

        utils.check_overwrite(self.ui, output)
        output.write_bytes(data)
        self._report(output)
        return output


    def _report(self, output: Path) -> None:
        """Say where the result was saved."""
        self.ui.success(f"Saved => {escape(str(output))}")
        logger.info(f"Saved => '{output}'.")


    def run_encode(self) -> None:
        """Prompt for an image and save it as Base64 text."""
        image = utils.get_file_path(self.ui, "Path of the image to encode")
        data_uri = self.ui.confirm(
            "Include the 'data:' prefix (for HTML or CSS)?", default=False
        )
        output = self.ui.prompt(
            "Save the Base64 to which file?", default=f"{image}.b64.txt"
        ).strip("\"'")
        self.save_base64(image, output, data_uri)


    def run_decode(self) -> None:
        """Prompt for a Base64 text file and save it as an image."""
        source = utils.get_file_path(
            self.ui, "Path of the text file holding the Base64"
        )
        output = self.ui.prompt(
            "Save the image as", default=str(default_image_path(source))
        ).strip("\"'")
        self.save_image(source, output)
