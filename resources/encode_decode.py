#!/usr/bin/env python3

import base64
import binascii
import codecs
import re
import string
from typing import Dict, Tuple

from . import install
from config.log_config import get_logger
from config.results import Results
from utils import UIHandlerProtocol, RichUIHandler, get_time


logger = get_logger("time_converter")
install()


class EncodeDecode:
    """Data encoder/decoder with configuration-driven conversion."""

    INPUT_FORMATS = {
        "ascii": {
            "Base64": "ascii_to_base64",
            "Base32": "ascii_to_base32",
            "Binary": "ascii_to_binary",
            "Decimal": "ascii_to_decimal",
            "Hexadecimal": "ascii_to_hexadecimal",
            "Rot13": "ascii_to_rot13",
            "Morse": "encode_morse_code",
        },
        "base64": {
            "Ascii": "base64_to_ascii",
            "Base32": "base64_to_base32",
            "Binary": "base64_to_binary",
            "Decimal": "base64_to_decimal",
            "Hexadecimal": "base64_to_hexadecimal",
            "Morse": "encode_morse_code",
        },
        "binary": {
            "Ascii": "binary_to_ascii",
            "Base64": "binary_to_base64",
            "Base32": "binary_to_base32",
            "Decimal_int": "binary_to_decimal_int",
            "Decimal_char": "binary_to_decimal_char",
            "Hexadecimal": "binary_to_hexadecimal",
            "Octal": "binary_to_octal",
        },
        "decimal_int": {
            "Binary": "decimal_int_to_binary",
            "Hexadecimal": "decimal_int_to_hexadecimal",
            "Octal": "decimal_int_to_octal",
        },
        "decimal_str": {
            "Ascii": "decimal_str_to_ascii",
            "Base64": "decimal_str_to_base64",
        },
        "hexadecimal": {
            "Ascii": "hex_to_ascii",
            "Base64": "hex_to_base64",
            "Binary": "hex_to_binary",
            "Decimal": "hex_to_decimal",
            "Decimal (bytes)": "hex_to_decimal_bytes",
        },
        "morse_code": {
            "Ascii": "decode_morse_code",
        },
        "octal": {
            "Binary": "octal_to_binary",
            "Decimal": "octal_to_decimal",
            "Hexadecimal": "octal_to_hexadecimal",
        },
        "rotate_string": {
            "Ascii": "run_rotate_string"
        },
    }

    LABELS = {
        "ascii": "Ascii",
        "base64": "Base64",
        "binary": "Binary",
        "decimal_int": "Decimal (integer)",
        "decimal_str": "Decimal (String)",
        "hexadecimal": "Hexadecimal",
        "morse_code": "Morse Code",
        "octal": "Octal",
        "rotate_string": "Rotated String",
    }


    def __init__(self, ui: UIHandlerProtocol | None = None) -> None:
        """Use the given UI handler, or create a Rich one."""
        self.ui = ui or RichUIHandler(get_time=get_time)


    def _build_conversion_dict(
            self,
            input_type: str,
            user_input: str
    ) -> Dict[str, str]:
        """Build conversion results using configuration."""
        results = {}
        results["Input Type"] = self.LABELS[input_type]
        results["Input Value"] = user_input
        results["Validation OK"] = True

        # Get conversions for this input type
        conversions = self.INPUT_FORMATS.get(input_type, {})

        for output_key, method_name in conversions.items():
            try:
                method = getattr(self, method_name)
                value = method(user_input)

                # Special handling: hex_to_decimal returns dict with 2 keys
                if isinstance(value, dict):
                    for k, v in value.items():
                        results[k] = f"{v}"
                else:
                    results[output_key] = f"{value}"

                # results[output_key] = method(user_input)
            except (ValueError, AttributeError) as err:
                results["Validation OK"] = False
                results["error"] = str(err)
                break

        return results


    def run_encode_decode(self, input_type: str) -> None:
        """Prompt for a value of the given input type and convert it."""

        VALID_OPTIONS = list(self.INPUT_FORMATS.keys())
        VALID_OPTIONS.append("rotate_string")

        logger.info("The 'run_encode_decode()' method was called.")
        logger.info(f"The 'input_type' varaible was passed as '{input_type}'.")

        try:
            if input_type not in VALID_OPTIONS:
                self.ui.warning(
                    f"The input type value {input_type} is not supported."
                )
                return

            user_input = self.ui.prompt(f"Enter the data you want to convert")

            logger.info(
                f"Calling '_build_conversion_dict()' with user_input type: "
                f"'{type(user_input)}'."
            )

            # Single generic builder instead of 9 methods
            results = self._build_conversion_dict(input_type, user_input)
            Results.print_encode_decode_results_table(results_dict=results)

        except ValueError as err:
            self.ui.error(f"Validation Error => {err}.")
            self.ui.info(
                "[dim]Tip: Try simpler characters like letters and numbers."
            )


    PRINTABLE_ASCII = set(string.printable)
    CONTROL_CHARS = (
        set(chr(i) for i in range(32) if chr(i) not in '\t\n\r') | {chr(127)}
    )
    WHITESPACE = set(string.whitespace)


    def _validate_ascii_input(self, input_value: str) -> Tuple[bool, str]:
        r"""Check that a string is plain 7-bit ASCII text.

        Accepts letters, digits, punctuation, space, tab, newline and
        carriage return.  Rejects empty strings, non-string values,
        characters above code point 127, and control characters (code
        points 0-31 other than tab, newline and carriage return, plus
        DEL / 127).

        Args:
            input_value (str): The text to check.

        Returns:
            Tuple[bool, str]: '(True, "")' if the text is valid.  Otherwise
            '(False, message)', where the message describes the first three
            problems found (position and character) and ends with '...' if
            there are more.

        Example:
            >>> Ascii().validate_ascii_input("Hello")
            (True, '')
            >>> Ascii().validate_ascii_input("")
            (False, 'Input cannot be empty')
            >>> Ascii().validate_ascii_input("caf\xe9")[0]
            False
        """
        if not input_value:
            return False, "Input cannot be empty."

        if not isinstance(input_value, str):
            return False, "Input must be a string."

        issues = []
        for pos, char in enumerate(input_value):
            code = ord(char)

            if code > 127:
                issues.append(
                    f"Position {pos} => Non-ASCII '{char}' (U+{code:04X})."
                )
            elif char in self.CONTROL_CHARS:
                issues.append(
                    f"Position {pos} => Control character (ord={code})."
                )

        if issues:
            return False, "; ".join(issues[:3]) + ("..." if len(issues) > 3 else "")

        return True, ""


    def sanitize_input(self, input_value: str, mode: str = "strict") -> str:
        r"""Clean text so that it contains only ASCII, according to 'mode'.

        This method is not currently called by the program.  Tab, newline
        and carriage return are always kept.  Note that DEL (127) is treated
        as printable here.

        Args:
            input_value (str): The text to sanitise.
            mode (str): 'strict' (default) raises ValueError on the first
                control or non-ASCII character. 'replace' swaps each
                offending character for '?'. 'remove' deletes them.

        Returns:
            str: The sanitised text.

        Raises:
            ValueError: In strict mode, when a control or non-ASCII character
                is found.

        Example:
            >>> Ascii().sanitize_input('caf\xe9', mode='replace')
            'caf?'
            >>> Ascii().sanitize_input('caf\xe9', mode='remove')
            'caf'
        """
        sanitized = []

        for char in input_value:
            code = ord(char)

            # Valid ASCII
            if code <= 127:
                # Printable or safe whitespace
                if code >= 32 or char in '\t\n\r':
                    sanitized.append(char)
                elif mode == "remove":
                    # Skip control chars
                    continue
                elif mode == "replace":
                    # Replace control chars
                    sanitized.append('?')
                # Strict mode
                else:
                    raise ValueError(
                        f"Control character at position => ord({code})."
                    )
            # Non-ASCII characters
            else:
                if mode == "remove":
                    continue
                elif mode == "replace":
                    sanitized.append('?')
                else:
                    raise ValueError(f"Non-ASCII character => '{char}'.")
        return ''.join(sanitized)


    def ascii_to_base64(self, input_value: str) -> str:
        """Encode ASCII text as Base64.

        Args:
            input_value (str): ASCII text (checked with validate_ascii_input).

        Returns:
            str: The Base64 text, with '=' padding where needed.

        Raises:
            ValueError: If the input is empty or is not plain ASCII.

        Example:
            >>> Ascii().ascii_to_base64('Hello')
            'SGVsbG8='
        """
        is_valid, error_msg = self._validate_ascii_input(input_value)
        if not is_valid:
            raise ValueError(error_msg)
        return base64.b64encode(
            input_value.encode("ascii", errors="ignore")
        ).decode()


    def ascii_to_base32(self, input_value: str) -> str:
        """Encode ASCII text as Base32.

        Args:
            input_value (str): ASCII text (checked with validate_ascii_input).

        Returns:
            str: The Base32 text, with '=' padding where needed.

        Raises:
            ValueError: If the input is empty or is not plain ASCII.

        Example:
            >>> Ascii().ascii_to_base32('Hello')
            'JBSWY3DP'
        """
        is_valid, error_msg = self._validate_ascii_input(input_value)
        if not is_valid:
            raise ValueError(error_msg)
        return base64.b32encode(
            input_value.encode("ascii", errors="ignore")
        ).decode("ascii")


    def ascii_to_binary(self, input_value: str) -> str:
        """Convert ASCII text to binary, one 8-bit group per character.

        Args:
            input_value (str): ASCII text (checked with validate_ascii_input).

        Returns:
            str: Space-separated 8-bit binary groups.

        Raises:
            ValueError: If the input is empty or is not plain ASCII.

        Example:
            >>> Ascii().ascii_to_binary('Hi')
            '01001000 01101001'
        """
        is_valid, error_msg = self._validate_ascii_input(input_value)
        if not is_valid:
            raise ValueError(error_msg)
        return " ".join(bin(ord(c))[2:].zfill(8) for c in input_value)


    def ascii_to_decimal(self, input_value: str) -> str:
        """Convert ASCII text to the decimal code of each character.

        Args:
            input_value (str): ASCII text (checked with validate_ascii_input).

        Returns:
            str: Space-separated decimal character codes.

        Raises:
            ValueError: If the input is empty or is not plain ASCII.

        Example:
            >>> Ascii().ascii_to_decimal('Hi')
            '72 105'
        """
        is_valid, error_msg = self._validate_ascii_input(input_value)
        if not is_valid:
            raise ValueError(error_msg)
        return " ".join(str(ord(i)) for i in input_value)


    def ascii_to_hexadecimal(self, input_value: str) -> str:
        """Convert ASCII text to hexadecimal (two digits per character).

        Args:
            input_value (str): ASCII text (checked with validate_ascii_input).

        Returns:
            str: Space-separated upper-case hex bytes.

        Raises:
            ValueError: If the input is empty or is not plain ASCII.

        Example:
            >>> Ascii().ascii_to_hexadecimal('Hi')
            '48 69'
        """
        is_valid, error_msg = self._validate_ascii_input(input_value)
        if not is_valid:
            raise ValueError(error_msg)
        spaced = " ".join(f"{ord(c):02X}" for c in input_value)
        not_spaced =  "".join(f"{ord(c):02X}" for c in input_value)
        return spaced, not_spaced


    def ascii_to_rot13(self, input_value: str) -> str:
        """Apply the ROT13 substitution cipher to ASCII text.

        Letters are rotated 13 places and keep their case; digits,
        punctuation and whitespace are unchanged.  Applying the function
        twice returns the original text.

        Args:
            input_value (str): ASCII text (checked with validate_ascii_input).

        Returns:
            str: The ROT13 text.

        Raises:
            ValueError: If the input is empty or is not plain ASCII.

        Example:
            >>> Ascii().ascii_to_rot13('Hello')
            'Uryyb'
        """
        is_valid, error_msg = self._validate_ascii_input(input_value)
        if not is_valid:
            raise ValueError(error_msg)
        return codecs.encode(input_value, "rot_13")



    def _decode_b64(self, input_value: str) -> bytes:
        """Validate Base64 text and return the bytes it encodes.

        All whitespace is ignored and missing '=' padding is added.
        Characters outside the standard Base64 alphabet are rejected rather
        than silently discarded.  Every other method in this class decodes
        through this helper.

        Args:
            input_value (str): Base64 text.

        Returns:
            bytes: The decoded bytes.

        Raises:
            ValueError: If the input is empty or is not valid Base64.

        Example:
            >>> Base64()._decode('SGVsbG8')
            b'Hello'
        """
        cleaned = "".join(input_value.split())
        if not cleaned:
            raise ValueError("Input can not be empty.")
        cleaned += "=" * (-len(cleaned) % 4)
        try:
            return base64.b64decode(cleaned, validate=True)
        except binascii.Error as err:
            raise ValueError(f"Invalid Base64 input => ({err}).") from err


    def base64_to_ascii(self, input_value: str) -> str:
        """Decode Base64 text to a string (the bytes are read as UTF-8).

        Args:
            input_value (str): Base64 text.

        Returns:
            str: The decoded text.

        Raises:
            ValueError: If the input is not valid Base64, or if the decoded
                bytes are not valid UTF-8 text (for example binary data).

        Example:
            >>> Base64().base64_to_ascii('SGVsbG8=')
            'Hello'
        """
        try:
            return self._decode_b64(input_value).decode("utf-8")
        except UnicodeDecodeError as err:
            raise ValueError("Data is not valid UTF-8 text.") from err


    def base64_to_base32(self, input_value: str) -> str:
        """Convert Base64 text to Base32 text.

        Args:
            input_value (str): Base64 text.

        Returns:
            str: The Base32 encoding of the same bytes.

        Raises:
            ValueError: If the input is not valid Base64.

        Example:
            >>> Base64().base64_to_base32('SGVsbG8=')
            'JBSWY3DP'
        """
        return base64.b32encode(self._decode_b64(input_value)).decode("ascii")


    def base64_to_binary(self, input_value: str) -> str:
        """Convert Base64 text to binary, one 8-bit group per decoded byte.

        Args:
            input_value (str): Base64 text.

        Returns:
            str: Space-separated 8-bit binary groups.

        Raises:
            ValueError: If the input is not valid Base64.

        Example:
            >>> Base64().base64_to_binary('SGk=')
            '01001000 01101001'
        """
        return " ".join(f"{b:08b}" for b in self._decode_b64(input_value))


    def base64_to_decimal(self, input_value: str) -> str:
        """Convert Base64 text to the decimal value of each decoded byte.

        Args:
            input_value (str): Base64 text.

        Returns:
            str: Space-separated decimal byte values (0-255).

        Raises:
            ValueError: If the input is not valid Base64.

        Example:
            >>> Base64().base64_to_decimal('SGk=')
            '72 105'
        """
        return " ".join(str(b) for b in self._decode_b64(input_value))


    def base64_to_hexadecimal(self, input_value: str) -> str:
        """Convert Base64 text to hexadecimal, one two-digit value per
        decoded byte.

        Args:
            input_value (str): Base64 text.

        Returns:
            str: Space-separated upper-case hex bytes.

        Raises:
            ValueError: If the input is not valid Base64.

        Example:
            >>> Base64().base64_to_hexadecimal('SGk=')
            '48 69'
        """
        return " ".join(f"{b:02X}" for b in self._decode_b64(input_value)).upper()


    def base64_to_morse_code(self, input_value: str) -> str:
        """Convert the text that a Base64 string decodes to into Morse
        code.

        Args:
            input_value (str): Base64 text.

        Returns:
            str: Morse code (one space between characters, two between
                words).

        Raises:
            ValueError: If the input is not valid Base64, is not UTF-8
                text, or contains a character that has no Morse code.

        Example:
            >>> Base64().base64_to_morse_code("SGk=")
            '.... ..'
        """
        return self.encode_morse_code(
            input=self.base64_to_ascii(input_value)
        )


    def _validate_binary(self, input_value: str) -> str:
        """Validate a binary string and return it with all whitespace
        removed.

        Groups separated by spaces ('01001000 01101001') are accepted.
        After the whitespace is removed, the text must be non-empty,
        contain only '0' and '1', and have a length that is a multiple
        of 8.

        Args:
            input_value (str): The binary text entered by the user.

        Returns:
            str: The cleaned string of '0' and '1' characters.

        Raises:
            TypeError: If the input is not a string.
            ValueError: If the input is empty, contains characters other
                than '0' and '1', or its length is not a multiple of 8.

        Example:
            >>> Binary()._validate_binary('01001000 01101001')
            '0100100001101001'
        """
        if not isinstance(input_value, str):
            raise TypeError("Input must be a string.")
        # Remove all whitespace first, so grouped binary is accepted
        clean_binary = "".join(input_value.split())
        # Check for empty input value
        if not clean_binary:
            raise ValueError("Input can not be empty.")
        # Check to make sure the input consists of only 0 or 1
        if any (c not in "01" for c in clean_binary):
            raise ValueError("Binary input must be only '0' or '1'.")
        if len(clean_binary) % 8 != 0:
            raise ValueError(
                f"Invalid binary length ({len(clean_binary)} bits). The "
                "total number of bits must be evenly divisible by 8."
            )
        return clean_binary


    def _to_bytes(self, input_value: str) -> bytes:
        """Validate a binary string and return the bytes it represents.

        Args:
            input_value (str): Binary text (see _validate for the accepted format).

        Returns:
            bytes: One byte for each group of 8 bits.

        Raises:
            ValueError: If the input is not valid binary text.

        Example:
            >>> Binary()._to_bytes('01001000 01101001')
            b'Hi'
        """
        clean_binary = self._validate_binary(input_value=input_value)
        return bytes(
            int(clean_binary[i : i + 8], 2)
            for i in range(0, len(clean_binary), 8)
        )


    def binary_to_ascii(self, input_value: str) -> str:
        """Convert binary text to a string (the bytes are read as UTF-8).

        Because UTF-8 is used, multi-byte characters decode correctly.

        Args:
            input_value (str): Binary text.

        Returns:
            str: The decoded text.

        Raises:
            ValueError: If the input is not valid binary text, or the
                bytes are not valid UTF-8 text.

        Example:
            >>> Binary().binary_to_ascii('01001000 01101001')
            'Hi'
        """
        try:
            return self._to_bytes(input_value).decode("utf-8")
        except UnicodeDecodeError as err:
            raise ValueError("Data is not valid UTF-8 text.") from err


    def binary_to_base64(self, input_value: str) -> str:
        """Convert binary text to Base64.

        Args:
            input_value (str): Binary text.

        Returns:
            str: The Base64 encoding of the bytes.

        Raises:
            ValueError: If the input is not valid binary text.

        Example:
            >>> Binary().binary_to_base64('01001000 01101001')
            'SGk='
        """
        return base64.b64encode(self._to_bytes(input_value)).decode("utf-8")


    def binary_to_base32(self, input_value: str) -> str:
        """Convert binary text to Base32.

        Args:
            input_value (str): Binary text.

        Returns:
            str: The Base32 encoding of the bytes.

        Raises:
            ValueError: If the input is not valid binary text.

        Example:
            >>> Binary().binary_to_base32('01001000 01101001')
            'JBUQ===='
        """
        return base64.b32encode(self._to_bytes(input_value)).decode("ascii")


    def binary_to_decimal_int(self, input_value: str) -> str:
        """Convert binary text to one decimal integer, formatted with commas.

        The whole bit string is read as a single unsigned number, most
        significant bit first.

        Args:
            input_value (str): Binary text.

        Returns:
            str: The decimal value with thousands separators.

        Raises:
            ValueError: If the input is not valid binary text.

        Example:
            >>> Binary().binary_to_decimal_int('01001000 01101001')
            '18,537'
        """
        clean_binary = self._validate_binary(input_value=input_value)
        return f"{int(clean_binary, 2):,}"


    def binary_to_decimal_char(self, input_value: str) -> str:
        """Convert each 8-bit group to its own decimal value.

        Args:
            input_value (str): Binary text.

        Returns:
            str: Space-separated decimal byte values (0-255).

        Raises:
            ValueError: If the input is not valid binary text.

        Example:
            >>> Binary().binary_to_decimal_char('01001000 01101001')
            '72 105'
        """
        return " ".join(str(b) for b in self._to_bytes(input_value))


    def binary_to_hexadecimal(self, input_value: str) -> str:
        """Convert binary text to hexadecimal, one two-digit value per byte.

        Each byte is formatted separately, so leading zero bytes are kept.

        Args:
            input_value (str): Binary text.

        Returns:
            str: Space-separated upper-case hex bytes.

        Raises:
            ValueError: If the input is not valid binary text.

        Example:
            >>> Binary().binary_to_hexadecimal('0000000001000001')
            '00 41'
        """
        return " ".join(f"{b:02X}" for b in self._to_bytes(input_value))


    def binary_to_octal(self, input_value: str) -> str:
        """Convert binary text to one octal number (no prefix).

        The whole bit string is read as a single unsigned number, so leading
        zeros are not preserved.

        Args:
            input_value (str): Binary text.

        Returns:
            str: The octal digits.

        Raises:
            ValueError: If the input is not valid binary text.

        Example:
            >>> Binary().binary_to_octal('01001000 01101001')
            '44151'
        """
        clean_binary = self._validate_binary(input_value=input_value)
        return oct(int(clean_binary, 2))[2:]


    def format_decimal_int_input(self, input_value: str) -> str:
        """Turn the text typed by the user into an integer.

        Commas (thousands separators) and surrounding whitespace are removed
        first.  A leading '+' or '-' is accepted.

        Args:
            input_value (str): Text such as '1,234' or '-255'.

        Returns:
            str: The parsed value.

        Raises:
            ValueError: If the text is not a whole decimal number.

        Example:
            >>> DecimalInteger().format_input('1,234')
            1234
        """
        cleaned = input_value.replace(",", "").strip()
        try:
            return int(cleaned)
        except ValueError:
            raise ValueError(
                f"'{input_value}' is not a whole decimal number."
            ) from None


    def decimal_int_to_binary(self, input_value: int) -> str:
        """Convert an integer to a binary string.

        Negative numbers are shown as a minus sign followed by the binary
        magnitude (not as two's complement).

        Args:
            input_value (int): The number to convert.

        Returns:
            str: The binary digits, with no prefix.

        Example:
            >>> DecimalInteger().decimal_to_binary(5)
            '101'
            >>> DecimalInteger().decimal_to_binary(-5)
            '-101'
        """
        input_value = self.format_decimal_int_input(input_value=input_value)
        return "{0:b}".format(input_value)


    def decimal_int_to_hexadecimal(self, input_value: str) -> str:
        """Convert an integer to hexadecimal, grouped in byte pairs.

        The digits are padded to an even length and split into two-digit
        pairs.  The result starts with '0x' and a negative number is
        prefixed with '-'.

        Args:
            input_value (int): The number to convert.

        Returns:
            str: For example '0x 04 E7'.

        Example:
            >>> DecimalInteger().decimal_to_hexadecimal(255)
            '0x FF'
            >>> DecimalInteger().decimal_to_hexadecimal(1255)
            '0x 04 E7'
            >>> DecimalInteger().decimal_to_hexadecimal(-5)
            '-0x 05'
        """
        input_value = self.format_decimal_int_input(input_value=input_value)
        sign = "-" if input_value < 0 else ""
        hex_str = f"{abs(input_value):x}"
        if len(hex_str) % 2 != 0:
            hex_str = "0" + hex_str
        pairs = [hex_str[i : i + 2] for i in range(0, len(hex_str), 2)]
        return f"{sign}0x " + " ".join(pairs).upper()


    def decimal_int_to_octal(self, input_value: str) -> str:
        """Convert an integer to an octal string.

        Args:
            input_value (int): The number to convert.

        Returns:
            str: The octal digits with a '0o' prefix (and a leading '-'
                for negative numbers).

        Example:
            >>> DecimalInteger().decimal_to_octal(8)
            '0o10'
        """
        input_value = self.format_decimal_int_input(input_value=input_value)
        return oct(input_value)


    def _parse_decimal_str(self, input_value: str) -> list:
        """Split text into a list of integers.

        Numbers may be separated by spaces, commas or both.

        Args:
            input_value (str): Text such as '72 101, 108'.

        Returns:
            list: The values as ints.

        Raises:
            ValueError: If the text is empty or any item is not a whole
                number.

        Example:
            >>> DecimalString()._parse('72 101, 108')
            [72, 101, 108]
        """
        tokens = input_value.replace(",", " ").split()
        if not tokens:
            raise ValueError("Input can not be empty.")
        try:
            return [int(t) for t in tokens]
        except ValueError:
            raise ValueError(
                "Please ensure the input only contains whole numbers "
                "separated by spaces."
            ) from None


    def decimal_str_to_ascii(self, input_value: str) -> str:
        """Convert space-separated character codes to a string.

        Args:
            input_value (str): Decimal character codes, for example '72 105'.

        Returns:
            str: The characters, one per code.

        Raises:
            ValueError: If the input is empty, not numeric, or a code is
                outside 0-1114111 (the Unicode range).

        Example:
            >>> DecimalString().decimal_to_ascii('72 105')
            'Hi'
        """
        numbers = self._parse_decimal_str(input_value)
        for n in numbers:
            if not 0 <= n <= 0x10FFFF:
                raise ValueError(
                    f"{n} is not a valid character code (0 - 1114111)."
                )
        return "".join(chr(n) for n in numbers)


    def decimal_str_to_base64(self, input_value: str) -> str:
        """Convert space-separated byte values to Base64.

        Args:
            input_value (str): Decimal byte values, for example '72 105'.

        Returns:
            str: The Base64 encoding of those bytes.

        Raises:
            ValueError: If the input is empty, not numeric, or a value is
                outside 0-255.

        Example:
            >>> DecimalString().decimal_to_base64('72 105')
            'SGk='
        """
        numbers = self._parse_decimal_str(input_value)
        for n in numbers:
            if not 0 <= n <= 255:
                raise ValueError(
                    f"{n} is not a byte value (0 - 255), so it cannot be "
                    "Base64 encoded."
                )
        return base64.b64encode(bytes(numbers)).decode("utf-8")


    def hex_to_big_endian(self, input_value: str) -> str:
        """Reinterpret a little-endian hex value as big-endian.

        Reverses the byte order (pairs of hex digits).  An odd digit count
        is padded with a leading zero, which does not change the value,
        since it must represent whole bytes to have an endianness at all.

        Args:
            input_value (str): Value to convert to Big Endian value.

        Returns:
            str: Big endian version of the input_value.
        """
        hex_str = self._clean_hex_input(input_value)
        if len(hex_str) % 2 != 0:
            hex_str = "0" + hex_str
        raw = bytes.fromhex(hex_str)
        return raw[::-1].hex()


    def _clean_hex_input(self, input_value: str) -> str:
        """Normalise and validate hexadecimal text, returning just the
        digits.

        Accepted layouts include '48656c6c6f','48 65 6C', '0x48
        0x65' and '48:65:6c'.  Every '0x' prefix, all whitespace, commas
        and colons are removed, and the digits are lower-cased.

        Args:
            input_value (str): The hex text entered by the user.

        Returns:
            str: Lower-case hex digits only.

        Raises:
            ValueError: If nothing is left after cleaning, or a character
                is not a hex digit.

        Example:
            >>> Hexadecimal().clean_hex_input('0x48 0x65 6C')
            '48656c'
        """
        hex_str = input_value.strip().lower()
        # 'x' is not a hex digit, so every "0x" is a prefix (also per byte)
        hex_str = hex_str.replace("0x", "")
        hex_str = re.sub(r"[\s,:]+", "", hex_str)
        if not hex_str:
            raise ValueError("Input can not be empty.")
        bad = sorted({ch for ch in hex_str if ch not in string.hexdigits})
        if bad:
            raise ValueError(
                "Not valid hexadecimal.  Unexpected: "
                + " ".join(repr(ch) for ch in bad)
            )
        return hex_str


    def _hex_to_bytes(self, input_value: str) -> bytes:
        """Clean hex text and return the bytes it represents.

        Args:
            input_value (str): Hex text (see 'clean_hex_input' for
                accepted layouts).

        Returns:
            bytes: The decoded bytes.

        Raises:
            ValueError: If the text is invalid or has an odd number of digits
                (two digits are needed per byte).

        Example:
            >>> Hexadecimal()._to_bytes('48 69')
            b'Hi'
        """
        hex_str = self._clean_hex_input(input_value)
        if len(hex_str) % 2 != 0:
            raise ValueError(
                "Hex input needs an even number of digits (2 per byte)."
            )
        return bytes.fromhex(hex_str)




    def hex_to_ascii(self, input_value: str) -> str:
        """Convert hex text to a string (the bytes are read as UTF-8).

        Args:
            input_value (str): Hex text.

        Returns:
            str: The decoded text.

        Raises:
            ValueError: If the hex is invalid, or the bytes are not valid
                UTF-8 text.

        Example:
            >>> Hexadecimal().hex_to_ascii('48656c6c6f')
            'Hello'
        """
        try:
            return self._hex_to_bytes(input_value).decode("utf-8")
        except UnicodeDecodeError as err:
            raise ValueError("Data is not valid UTF-8 text.") from err


    def hex_to_base64(self, input_value: str) -> str:
        """Convert hex text to Base64.

        Args:
            input_value (str): Hex text.

        Returns:
            str: The Base64 encoding of the bytes.

        Raises:
            ValueError: If the hex is invalid.

        Example:
            >>> Hexadecimal().hex_to_base64('48656c6c6f')
            'SGVsbG8='
        """
        return base64.b64encode(self._hex_to_bytes(input_value)).decode("utf-8")


    def hex_to_base32(self, input_value: str) -> str:
        """Converts a hexadecimal string to its base32 representation."""
        return base64.b32encode(self._hex_to_bytes(input_value)).decode("utf-8")


    def hex_to_binary(self, input_value: str) -> str:
        """Convert hex text to binary, one 8-bit group per byte.

        Args:
            input_value (str): Hex text.

        Returns:
            str: Space-separated 8-bit binary groups.

        Raises:
            ValueError: If the hex is invalid.

        Example:
            >>> Hexadecimal().hex_to_binary('48')
            '01001000'
        """
        return " ".join(f"{b:08b}" for b in self._hex_to_bytes(input_value))


    def hex_to_decimal(self, input_value: str) -> str:
        """Convert hex text to signed and unsigned decimal numbers.

        The whole hex string is read as one number.  The signed value uses
        two's complement with a width of four bits per hex digit entered,
        so 'FF' is -1 but '00FF' is 255.  Odd-length hex is allowed here.

        Args:
            input_value (str): Hex text, for example 'FFFF' or '0xFF'.

        Returns:
            dict: '{"Decimal (signed)": str, "Decimal (unsigned)": str}',
                both formatted with thousands separators.

        Raises:
            ValueError: If the hex text is invalid.

        Example:
            >>> Hexadecimal().hex_to_decimal('FF')
            {'Decimal (signed)': '-1', 'Decimal (unsigned)': '255'}
        """
        hex_str = self._clean_hex_input(input_value)

        unsigned_value = int(hex_str, 16)
        bit_length = len(hex_str) * 4
        signed_value = unsigned_value

        if unsigned_value >= 2 ** (bit_length - 1):
            signed_value -= 2 ** bit_length

        decimal_results = {
            "Decimal (signed)": f"{signed_value:,}",
            "Decimal (unsigned)": f"{unsigned_value:,}"
        }

        return decimal_results


    def hex_to_decimal_bytes(self, input_value: str) -> str:
        """Converts each hex byte to its decimal value.

        Args:
            input_value: Hex string (e.g., '4D 69 6B', '4D696B', '0x4D696B').

        Returns:
            Space-separated decimal values (e.g., '77 105 107').

        Raises:
            ValueError: If input is not valid hexadecimal or has odd length.
        """
        hex_str = self._clean_hex_input(input_value)

        if not hex_str:
            raise ValueError("Hex input cannot be empty.")

        if any(c not in "0123456789abcdefABCDEF" for c in hex_str):
            raise ValueError("Hexadecimal input must contain only 0-9 and A-F.")

        # Must be even length (each byte = 2 hex chars)
        if len(hex_str) % 2 != 0:
            raise ValueError(
                f"Hex string length ({len(hex_str)}) must be even. "
                "Each byte requires 2 hex characters."
            )

        # Split into pairs and convert each byte
        decimal_bytes = [str(int(hex_str[i:i+2], 16)) for i in range(0, len(hex_str), 2)]

        return " ".join(decimal_bytes)


    def hex_to_morse_code(self, input_value: str) -> str:
        """Convert the text that a hex string decodes to into Morse code.

        Args:
            input_value (str): Hex text.

        Returns:
            str: Morse code (one space between characters, two between
                words).

        Raises:
            ValueError: If the hex is invalid, is not UTF-8 text, or
                contains a character that has no Morse code.

        Example:
            >>> Hexadecimal().hex_to_morse_code('4869')
            '.... ..'
        """
        return self.encode_morse_code(
            input_value=self.hex_to_ascii(input_value)
        )


    """Python program to implement Morse Code Translator

        VARIABLE KEY
        "cipher"     => "stores the morse translated form of the english string"
        "decipher"   => "stores the english translated form of the morse string"
        "ciphertext" => "stores morse code of a single character"
        "i"          => "keeps count of the spaces between morse characters"
        "message"    => "stores the string to be encoded or decoded"
    """

    # Dictionary representing the morse code chart
    MORSE_CODE_DICT = {
        # Letters
        'A': '.-', 'B': '-...', 'C': '-.-.', 'D': '-..', 'E': '.',
        'F': '..-.', 'G': '--.', 'H': '....', 'I': '..', 'J': '.---',
        'K': '-.-', 'L': '.-..', 'M': '--', 'N': '-.', 'O': '---',
        'P': '.--.', 'Q': '--.-', 'R': '.-.', 'S': '...', 'T': '-',
        'U': '..-', 'V': '...-', 'W': '.--', 'X': '-..-', 'Y': '-.--',
        'Z': '--..',

        # Numbers
        '0': '-----', '1': '.----', '2': '..---', '3': '...--',
        '4': '....-', '5': '.....', '6': '-....', '7': '--...',
        '8': '---..', '9': '----.',

        # Punctuation - INCLUDING COMMA!
        ',': '--..--',
        '.': '.-.-.-',
        '?': '..--..',
        "'": '.----.',
        '!': '-.-.--',
        '/': '-..-.',
        '(': '-.--.',
        ')': '-.--.-',
        '&': '.-...',
        ':': '---...',
        ';': '-.-.-.',
        '=': '-...-',
        '+': '.-.-.',
        '-': '-....-',
        '_': '..--.-',
        '"': '.-..-.',
        '$': '...-..-',
        '@': '.--.-.',

        # Whitespace
        ' ': '/'
    }

    # Reverse lookup table (morse -> character), built once. The ' ' -> '/'
    # entry is left out: "/" is handled as a word separator when decoding.
    REVERSE_MORSE_DICT = {
        code: char for char, code in MORSE_CODE_DICT.items() if char != ' '
    }


    def is_valid_morse(self, input_value: str) -> str:
        """Check that text contains only characters allowed in Morse input.

        The allowed characters are '.', '-', '/' (word separator) and
        space.  Empty or whitespace-only text is not valid.  The dots and
        dashes themselves are not checked against the Morse table.

        Args:
            input_value (str): The text to check.

        Returns:
            bool: True if the text is non-empty and uses only allowed
                characters.

        Example:
            >>> MorseCode().is_valid_morse('.... ..')
            True
            >>> MorseCode().is_valid_morse('abc')
            False
        """
        if not input_value or input_value.isspace():
            return False
        allowed_characters = {".", "-", " "}
        if set(input_value).issubset(allowed_characters):
            return True
        else:
            return False


    def encode_morse_code(self, input_value: str) -> str:
        """Convert text to Morse code.

        Lower-case input is accepted.  Supported characters are A-Z, 0-9
        and the punctuation in MORSE_CODE_DICT.  Any run of whitespace
        (spaces, tabs, newlines) is treated as one word break.

        Args:
            input_value (str): The text to encode.

        Returns:
            str: Morse code with one space between characters and two
                spaces between words.

        Raises:
            ValueError: If the text contains a character that has no Morse
                code.  The message lists the unsupported characters.

        Example:
            >>> MorseCode().encode_morse_code('SOS')
            '... --- ...'
            >>> MorseCode().encode_morse_code('HI THERE')
            '.... ..  - .... . .-. .'
        """
        unsupported = sorted(
            {ch for ch in input_value.upper() if not ch.isspace()
            and ch not in self.MORSE_CODE_DICT}
        )
        if unsupported:
            raise ValueError(
                "No Morse code for: " + " ".join(repr(ch) for ch in unsupported)
            )

        # str.split() with no argument also absorbs tabs/newlines/multiple
        # spaces, so every word boundary is encoded the same way.
        words = input_value.upper().split()
        return "  ".join(
            " ".join(self.MORSE_CODE_DICT[ch] for ch in word)
            for word in words
        )


    def decode_morse_code(self, input_value: str) -> str:
        """Convert Morse code to text.

        One space separates characters.  Two or more spaces, or a '/',
        separate words. Leading and trailing spaces are ignored.

        Args:
            input_value (str): Morse code using '.', '-', '/' and spaces.

        Returns:
            str: The decoded text (upper-case letters).

        Raises:
            ValueError: If the input is empty, contains other characters,
                or contains a dot-dash sequence that is not in the Morse
                table (the message names it).

        Example:
            >>> MorseCode().decode_morse_code('.... ..  .-')
            'HI A'
            >>> MorseCode().decode_morse_code('.... .. / .-')
            'HI A'
        """
        # Extra space added at the end to access the last morse code
        if not self.is_valid_morse(input_value):
            raise ValueError(
                "Morse code input must be non-empty and contain only "
                "'.', '-', '/' and spaces."
            )

        # Treat "/" as a word separator by turning it into a double space
        text = input_value.strip().replace("/", "  ")

        words = []
        for word in re.split(r" {2,}", text):
            letters = []
            for code in word.split():
                if code not in self.REVERSE_MORSE_DICT:
                    raise ValueError(f"Unrecognised Morse sequence: '{code}'")
                letters.append(self.REVERSE_MORSE_DICT[code])
            words.append("".join(letters))
        return " ".join(w for w in words if w)


    def _parse_octal(self, input_value: str) -> list:
        """Split octal text into a list of integers.

        Numbers may be separated by spaces, commas or both, and may start
        with '0o'.

        Args:
            input_value (str): Text such as '155 151'.

        Returns:
            list: The values as ints.

        Raises:
            ValueError: If the text is empty or any item contains a digit
                other than 0-7.

        Example:
            >>> Octal()._parse("155 0o151")
            [109, 105]
        """
        tokens = input_value.replace(",", " ").split()
        if not tokens:
            raise ValueError("Input can not be empty.")
        values = []
        for token in tokens:
            digits = token[2:] if token.lower().startswith("0o") else token
            if not digits or any(ch not in "01234567" for ch in digits):
                raise ValueError(
                    f"'{token}' is not a valid octal number (digits 0-7 only)."
                )
            values.append(int(digits, 8))
        return values


    def octal_to_binary(self, input_value: str) -> str:
        """Convert space-separated octal numbers to binary.

        Each number becomes its own binary group, padded to at least 8 bits.

        Args:
            input_value (str): Octal numbers, for example '155 151'.

        Returns:
            str: Space-separated binary groups (groups of eight).

        Raises:
            ValueError: If the input is empty or not valid octal.

        Example:
            >>> Octal().octal_to_binary('155 151')
            '01101101 01101001'
        """
        return " ".join(bin(n)[2:].zfill(8) for n in self._parse_octal(input_value))


    def octal_to_decimal(self, input_value: str) -> str:
        """Convert space-separated octal numbers to decimal.

        Args:
            input_value (str): Octal numbers, for example '155 151'.

        Returns:
            str: Space-separated decimal values.

        Raises:
            ValueError: If the input is empty or not valid octal.

        Example:
            >>> Octal().octal_to_decimal('155 151')
            '109 105'
        """
        return " ".join(str(n) for n in self._parse_octal(input_value))


    def octal_to_hexadecimal(self, input_value: str) -> str:
        """Convert space-separated octal numbers to hexadecimal.

        Each value is shown as upper-case hex, padded to at least two digits.

        Args:
            input_value (str): Octal numbers, for example '155 151'.

        Returns:
            str: Space-separated hex values.  The output is padded to two
                digits (e.g., '08', not just '8').

        Raises:
            ValueError: If the input is empty or not valid octal.

        Example:
            >>> Octal().octal_to_hexadecimal('155 151')
            '6D 69'
            >>> Octal().octal_to_hexadecimal('10')
            '08'
        """
        return " ".join(f"{n:02X}" for n in self._parse_octal(input_value))


    def get_cipher_shift_value(self) -> int:
        """Prompt the user for the number of places to shift.

        IntPrompt keeps asking until a whole number is entered.  Negative
        numbers and numbers larger than 26 are allowed.

        Args:
            None

        Returns:
            int: The shift value.
        """
        n: int = self.ui.prompt(
            "Enter a numeric value for the shift you want to use"
        )
        return int(n)


    def run_rotate_string(
            self,
            input_value: str,
            shift: int | None = None
    ) -> str | Dict[str, str]:
        """Apply a Caesar shift and return the shifted text. The user is
        asked for the shift if none is given.
        """
        results = {}
        results["Input Type"] = "Rotate String"
        results["Input Value"] = input_value
        results["Validation OK"] = True

        try:
            n = self.get_cipher_shift_value() if shift is None else shift
            n %= 26
            lc = string.ascii_lowercase
            uc = string.ascii_uppercase
            trans = str.maketrans(
                lc + uc, lc[n:] + lc[:n] + uc[n:] + uc[:n]
            )
            rotated_string = str.translate(input_value, trans)
            # self.ui.info(
            #     f"String Rotation Results -> [bright_blue][b]{rotated_string}[/b]\n"
            # )
            return rotated_string
        except ValueError as err:
            results["Validation OK"] = False
            results["error"] = str(err)

        return results
