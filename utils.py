#!/usr/bin/env python3

from argon2.low_level import hash_secret_raw, Type
from datetime import datetime
import os
from pathlib import Path
import re
from rich.console import Console
from rich.progress import Progress
from rich.prompt import Prompt, Confirm
from rich.traceback import install
import subprocess
import sys
from typing import Callable, Protocol, Sequence

from config.log_config import get_logger
from resources import install


logger = get_logger("utils")
install()


def get_time() -> str:
    """Return the current time as YYYY-MM-DD_HH:MM:SS.mmm."""
    dt = datetime.now()
    time = dt.strftime("%Y-%m-%d_%H:%M:%S")
    # Pad to 6 then slice to 4
    microseconds = str(dt.microsecond).zfill(6)[:3]

    return f"{time}.{microseconds}"


class UIHandlerProtocol(Protocol):
    """Protocol defining the interface for UI message formatting."""

    def info(self, msg: str) -> None:
        """Show an informational message."""
        ...
    def success(self, msg: str) -> None:
        """Show a success message."""
        ...
    def warning(self, msg: str) -> None:
        """Show a warning message."""
        ...
    def error(self, msg: str) -> None:
        """Show an error message."""
        ...


class RichUIHandler:
    """Handles Rich console outputs with standardized timestamping and
    color themes.
    """

    def __init__(
            self,
            console: Console | None = None,
            get_time: Callable[[], str] = get_time
    ) -> None:
        """Set the console, timestamp function and message colours."""
        self.console = console or Console()
        self.get_time = get_time
        self.default_color = "bright_white"
        self.success_color = "bright_green"
        self.warning_color = "bright_yellow"
        self.error_color = "bright_red"
        self.menu_prompt_color = "light_goldenrod1"

    def _format(
            self,
            message: str,
            color: str,
            exited: bool | None = None,
            menu_prompt: bool | None = None
    ) -> str:
        """Wrap a message in Rich colour markup, usually with a timestamp."""
        timestamp = f"[magenta][{self.get_time()}][/magenta]"
        if not exited and not menu_prompt:
            return f"{timestamp} [{color}]{message}[/{color}]"
        elif menu_prompt:
            return f"[{color}]{message}[/{color}]"
        else:
            return f"\n{timestamp} [{color}]{message}[/{color}]"


    def info(self, message: str) -> None:
        """Print an informational message."""
        self.console.print(self._format(message, self.default_color))


    def success(self, message: str, exited: bool | None = None) -> None:
        """Print a success message."""
        self.console.print(self._format(message, self.success_color, exited))


    def warning(self, message: str) -> None:
        """Print a warning message."""
        self.console.print(self._format(message, self.warning_color))


    def error(self, message: str) -> None:
        """Print an error message."""
        self.console.print(self._format(message, self.error_color))


    def confirm(self, message: str, default: str | None = None) -> bool:
        """Asks a boolean yes/no question in the console."""
        formatted_prompt = self._format(message, self.default_color)
        return Confirm.ask(
            formatted_prompt,
            console=self.console,
            default=default,
        )


    def prompt(
            self,
            message: str,
            choices: Sequence[str] | None = None,
            default: str | None = None,
            password: bool = False,
            show_choices: bool = False,
            menu_prompt: bool = False
    ) -> str:
        """Prompts the user for text input."""
        if not menu_prompt:
            formatted_prompt = self._format(
                message=message,
                color=self.default_color,
            )
        else:
            formatted_prompt = self._format(
                message=f"\n{message}",
                color=self.menu_prompt_color,
                menu_prompt=menu_prompt,
            )

        return Prompt.ask(
            formatted_prompt,
            console=self.console,
            choices=choices,
            default=default,
            password=password,
            show_choices=show_choices,
        )


def _derive_key(
        password: bytearray | bytes | str,
        salt: bytes
) -> bytes:
    """Derives a 256-bit key from a password buffer using Argon2id
    (memory-hard, side-channel resistant KDF).

    Uses recommended OWASP parameters:
    - time_cost = 3 (iterations)
    - memory_cost = 65536 (64 MB)
    - parallelism = 4

    Args:
        password: password from which the key will be derived.
        salt: value of the salt to use when deriving the key.

    Returns:
        The key as a byte string.
    """
    # If a string gets passed, encode it; otherwise use raw buffer
    # Convert string to bytes
    if isinstance(password, str):
        pwd_buffer = password.encode("utf-8")
    elif isinstance(password, bytearray):
        # Convert bytearray to immutable bytes
        pwd_buffer = bytes(password)
    else:
        pwd_buffer = password

    key = hash_secret_raw(
        secret=pwd_buffer,
        salt=salt,
        time_cost=3,         # Number of iterations
        memory_cost=65536,   # 64 MB memory requirement
        parallelism=4,       # Utilize 4 threads
        hash_len=32,         # 256-bit key for Fernet
        type=Type.ID,        # Argon2id (hybrid side-channel resistance)
    )

    logger.info("Key derived successfully.")
    return key


def clear_screen() -> None:
    """Clear the terminal window."""
    command = "cls" if os.name == "nt" else "clear"
    subprocess.run(command, shell=True)


def exit_application(ui) -> None:
    """Print message to screen then exit the application."""
    ui.success(f"Exiting the application...\n", exited=True)
    sys.exit(0)


def get_date_time(format: str) -> str:
    """Gets local date/time info.

    Args:
        format: either 'display' or 'file' (safe for file naming).

    Returns:
        Current date/time formatted in the requested style.
    """
    date_time_formats = {
        "display": "%d-%b-%Y %H:%M:%S",
        "file": "%Y-%m-%d_%H.%M.%S",
    }
    local_time = datetime.now().astimezone()
    dt_format = date_time_formats[format]
    current_time = local_time.strftime(f"{dt_format}")

    return current_time


def get_time_converter_input(ui, method: str) -> str:
    """Prompt for a timestamp to decode or a datetime to encode."""
    if method == "decode":
        return ui.prompt("Input the timestamp to be decoded")
    else:
        return ui.prompt(
            "Enter a datetime to encode (format: "
            "YYYY-MM-DD HH:MM:SS[.fff]) UTC"
        )


def ask_path(ui, message: str, is_valid, kind: str) -> str:
    """Prompt until the path exists. Ctrl+C cancels."""
    while True:
        path = ui.prompt(f"{message} (Ctrl+C to cancel)").strip().strip("\"'")
        if path and is_valid(Path(path)):
            return path
        ui.warning(f"Not a {kind} => '{path}'.")


def get_file_path(
        ui,
        message: str = "Path of the file to be processed"
) -> str:
    """Prompt until the user enters an existing file."""
    return ask_path(ui, message, Path.is_file, "file")


def get_directory_path(
        ui,
        message: str = "Enter the path of the directory to be processed"
) -> str:
    """Prompt until the user enters an existing directory."""
    return ask_path(ui, message, Path.is_dir, "directory")


def get_output_path(
        ui,
        target_path: Path | str,
        prompt_text: str = None
) -> Path:
    """Ask user for output path, defaulting to target file's directory
    if left blank.

    Args:
        target_file: Source/target file whose directory will be used as
            default.
        prompt_text: Custom prompt message (optional).

    Returns:
        Path object for the output destination.
    """
    # Resolve to absolute path
    resolved_target = Path(target_path).resolve()

    # Determine default directory (SAME folder as target)
    if resolved_target.is_file():
        default_dir = str(resolved_target.parent)
    elif resolved_target.is_dir():
        default_dir = str(resolved_target)
    else:
        # Doesn't exist yet, use parent of whatever path was given
        default_dir = (
            str(resolved_target.parent)
            if resolved_target.parent != resolved_target
            else str(Path.cwd())
        )

    # Build helpful prompt text
    if prompt_text:
        base_prompt = prompt_text
    else:
        base_prompt = (
            "Enter the directory where you want to save the processed "
            "files (press [ENTER] to use the current folder)"
        )

    # Show default location clearly in the prompt
    prompt_display = (
        f"{base_prompt} [dim](current => [i]{default_dir}[/i])"
    )

    # Ask user for input
    output_input = ui.prompt(
        prompt_display,
    )

    # Handle empty/whitespace input
    if not output_input or output_input.strip("\"'") == "":
        output_path = Path(default_dir)
        ui.info(
            f"Using same directory => [bright_blue][i]{output_path}"
            )
    else:
        output_path = Path(output_input).resolve()
        ui.info(f"Output directory => {output_path}")

    # Ensure output directory exists
    if not output_path.exists():
        msg = f"Creating output directory => '{output_path}'."
        ui.info(msg)
        logger.info(msg)
        try:
            output_path.mkdir(parents=True, exist_ok=True)
            dir_made_msg = f"Output directory '{output_path}' was created."
            ui.success(dir_made_msg)
            logger.info(dir_made_msg)
        except Exception as err:
            failed_make_dir_msg = (
                f"Failed to create output folder '{output_path}' => {err}."
            )
            ui.error(failed_make_dir_msg)
            logger.error(failed_make_dir_msg)
            raise RuntimeError(failed_make_dir_msg) from err

    return output_path


def select_recursive_option(ui) -> bool:
    """Prompts the user for a yes/no answer

    Args:
        None.

    Returns:
        boolean (True or False).
    """
    while True:
        recursive = ui.confirm(
            "Process sub-directories recursively?",
            default="y"
        )
        if not recursive:
            return False
        else:
            return True


def get_confirmed_password(ui) -> str | None:
    """Prompt user for passphrase until confirmation matches.

    Args:
        None.

    Returns:
        The password as a string.
    """
    max_attempts = 3  # prevent infinite loops
    attempts = 0

    while True:
        attempts += 1

        if attempts > max_attempts:
            ui.error("Too many failed attempts. Exiting...")
            raise ValueError("Max passphrase attempts exceeded.")

        password = ui.prompt(
            "Enter passphrase (or press [ENTER] to generate one)",
            password=True
        )

        if not password:
            if not ui.confirm("Generate a strong password?", default=True):
                ui.warning("Passphrase cannot be empty.")
                continue
            # Imported here because resources.password imports this module
            from resources.password import generate_password
            generated = generate_password()
            # Plain print: Rich would read [brackets] as markup
            print(f"\n    {generated}\n")
            if ui.confirm(
                "Have you saved it? It cannot be recovered",
                default=False
            ):
                return generated
            ui.warning("Password discarded.")
            continue

        # Confirmation entry
        confirm_password = ui.prompt(
            "Re-enter passphrase to confirm",
            password=True
        )

        if not confirm_password:
            ui.warning("Passphrase cannot be empty")
            continue

        # Check if they match
        if password == confirm_password:
            ui.success("Passphrases match. Continuing...")
            return password
        else:
            ui.error(
                f"Passphrases do not match! Try again (attempt {attempts}/"
                f"{max_attempts})"
            )


def format_key_file_log(timestamp: str,
        key_path: Path | str,
        hash_value: str
) -> str:
    """Build the log entry describing a key file."""
    return (
        "------------------------------------------\n"
        f"[{timestamp}]\n"
        f"Key file name : {key_path.name}\n"
        f"Key file hash value (SHA-256) : {hash_value}\n"
        "------------------------------------------"
    )


def print_not_file_error(ui, target_file: Path) -> str:
    """Report that a path is not an existing file."""
    return ui.error(
        f"Validation for '{target_file.name}' failed => the file does not "
        "exist or is not a file."
    )


def verify_file_access(ui, target_file: Path | str) -> bool:
    """Returns True if the user has permission to read the file.

    Args:
        target_file: path to the file to verify.

    Returns:
        True if user has correct permissions, False otherwise.
    """
    target_path = Path(target_file)
    if not os.access(target_path, os.R_OK):
        ui.error(
            f"The current user does not have permission to access the "
            f"file => '{target_path.name}'."
        )
        logger.warning(f"The user did not have valid file permissions.")
        return False
    return True


def verify_is_directory(ui, target_dir: Path | str) -> Path:
    """Validates target_dir and returns its resolved Path object.

    Args:
        target_dir: path to the directory to be verified.

    Returns:
        bool: True if target_dir is a directory that exists, False
            otherwise.

    Raises:
        FileNotFoundError: If the path does not exist.
        NotADirectoryError: If the path exists but is a file.
    """
    path = Path(target_dir).resolve()

    if not path.exists():
        msg = f"Directory not found => '{path}'."
        ui.error(msg)
        raise FileNotFoundError(msg)

    if not path.is_dir():
        msg = f"Expected a directory, but found a file => '{path}'."
        ui.error(msg)
        raise NotADirectoryError(msg)

    return path


def get_pgp_key_expire_date(ui) -> str | None:
    """Get expiration from user, return as GNU format string.

    Args:
        None.

    Returns:
        str: expiration date or None.
    """
    expire_option = ui.confirm(
        "Do you want to set an expiration date for the new key?"
    )

    if expire_option:
        expire_type = ui.prompt(
            "Enter the expiration type (1=Days, 2=Date)",
            choices=["1", "2"],
            show_choices=True
        )

        if expire_type == "1":
            # GNU format: "365d", "1y", "6m" - most compatible!
            days = ui.prompt(
                "Enter number of days (e.g., '365d', '1y', '6m')"
            ).strip()
            if days.isdigit() and int(days) > 0:
                num_days = int(days)
                # Convert to appropriate unit for shorter strings
                if num_days >= 365:
                    years = num_days // 365
                    remainder = num_days % 365
                    if remainder == 0:
                        return f"{years}y"
                    else:
                        return f"{years}y{remainder}d"
                elif num_days >= 30:
                    months = num_days // 30
                    remainder = num_days % 30
                    if remainder == 0:
                        return f"{months}m"
                    else:
                        return f"{months}m{remainder}d"
                else:
                    return f"{num_days}d"
            else:
                ui.warning("Invalid number.")
                return None
        else:
            date_str = ui.prompt(
                "Enter date (in 'YYYYMMDD' format)"
            ).strip()
            try:
                from datetime import datetime
                parsed = datetime.strptime(date_str, "%Y%m%d").date()
                if parsed <= datetime.now().date():
                    ui.warning("The date must be in future.")
                    return None
                # Add time with "T" separator
                return f"{date_str}T000000"
            except ValueError:
                ui.warning("An invalid date format was entered.")
                return None
    return None


def get_pgp_full_name(ui) -> str:
    """Get full name of the PGP key owner."""
    full_name = ui.prompt(
        "Enter full name of the PGP key owner"
    ).strip()

    if not full_name:
        ui.warning("A valid name is required.")
        logger.warning("The name of the PGP key owner was not provided.")
        raise ValueError("A name must be provided.")
    return full_name


def get_pgp_email_address(ui) -> str:
    """Get email address of the PGP key owner."""
    email_address = ui.prompt(
        "Enter email address of the PGP key owner"
    ).strip().lower()

    if not email_address or "@" not in email_address:
        ui.warning(
            f"Invalid or missing email address provided => '{email_address}'."
        )
        raise ValueError(
            f"Invalid or missing email address provided => '{email_address}'."
        )
    return email_address


_progress: Progress | None = None


def check_overwrite(ui, path: Path) -> None:
    """Raise FileExistsError unless it is fine to write to 'path'."""
    if not path.exists():
        return
    if _progress:
        _progress.stop()
    try:
        if ui.confirm(
            f"'{path.name}' already exists. Overwrite?",
            default=False
        ):
            return
    finally:
        if _progress:
            _progress.start()
    raise FileExistsError(f"Not overwritten => '{path}'.")


def confirm_and_track(ui, files: list, verb: str):
    """Show the file count, ask to go ahead, then yield files with a
    progress bar.
    """
    if ui.confirm(f"{verb.title()} {len(files)} file(s)?", default=True):
        global _progress
        with Progress() as _progress:
            yield from _progress.track(files, description=f"{verb.title()}ing")
        _progress = None
    else:
        ui.warning("Nothing was changed.")
