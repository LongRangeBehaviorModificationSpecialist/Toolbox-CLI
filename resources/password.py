#!/usr/bin/env python3

"""Random password generation using the 'secrets' module."""

import secrets
import string

from config.log_config import get_logger
from utils import UIHandlerProtocol, RichUIHandler, get_time


logger = get_logger("password")

# Characters that are easy to mistake for one another
AMBIGUOUS = "Il1O0o|"


def generate_password(
        length: int = 20,
        lower: bool = True,
        upper: bool = True,
        digits: bool = True,
        symbols: bool = True,
        ambiguous: bool = True
) -> str:
    """Return a random password with at least one character of each
    selected type.

    Args:
        length: Number of characters.
        lower, upper, digits, symbols: Character types to use.
        ambiguous: Set False to leave out look-alike characters.

    Raises:
        ValueError: If no type is selected, or the length is too short.
    """
    groups = [
        chars for wanted, chars in (
            (lower, string.ascii_lowercase),
            (upper, string.ascii_uppercase),
            (digits, string.digits),
            (symbols, string.punctuation),
        ) if wanted
    ]
    if not ambiguous:
        groups = [
            "".join(c for c in chars if c not in AMBIGUOUS)
            for chars in groups
        ]
    if not groups:
        raise ValueError("Select at least one type of character.")
    if length < 8:
        raise ValueError("The length must be at least 8.")

    alphabet = "".join(groups)
    # Retry rather than patching characters in, to keep every result equally
    # likely
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(length))
        if all(set(password) & set(chars) for chars in groups):
            return password


class PasswordGenerator:

    def __init__(self, ui: UIHandlerProtocol | None = None) -> None:
        """Use the given UI handler, or create a Rich one."""
        self.ui = ui or RichUIHandler(get_time=get_time)


    def run(self) -> None:
        """Ask for the options, then print the passwords."""
        length = int(self.ui.prompt("Password length", default="20"))
        count = int(self.ui.prompt("How many passwords", default="1"))
        symbols = self.ui.confirm("Include symbols?", default=True)
        ambiguous = not self.ui.confirm(
            "Leave out look-alike characters (such as l, 1, O, 0)?",
            default=False,
        )
        self.print_passwords(
            count, length=length, symbols=symbols, ambiguous=ambiguous
        )


    def print_passwords(self, count: int = 1, **options) -> None:
        """Print passwords, one per line. They are never logged."""
        if count < 1:
            raise ValueError("The count must be at least 1.")
        for _ in range(count):
            # Plain print: Rich would read [brackets] as markup
            print(generate_password(**options))
        logger.info(f"Generated {count} password(s).")
