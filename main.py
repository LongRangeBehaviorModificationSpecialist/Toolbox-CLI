#!/usr/bin/env python3

# TODO - Make this an "all in one tool"? Options to add:

# TODO - (a) QR code generator (with options to pick custom colors)
# TODO - (d) key word searcher (file names and contents)
# TODO - (e) file hash searcher (read from txt file or input)

import argparse
import importlib
import json
import logging
from getpass import getpass
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.traceback import install
import sys
from zoneinfo import ZoneInfo

from config.config import GLOBAL_CONFIG
from config.log_config import setup_logging, get_logger
import utils
from utils import UIHandlerProtocol, RichUIHandler, get_time
from versions import __version__, __author__, __last_updated__


console = Console()
install(console=console)


# Set up logging FIRST (before anything else)
setup_logging(log_dir="logs", log_level=logging.DEBUG)
logger = get_logger("main")


# Menu handler name => "module:class", imported only when first used
MODULES = {
    "key": "resources.encrypt_decrypt._key:KEY",
    "aes": "resources.encrypt_decrypt._aes:AES",
    "pgp": "resources.encrypt_decrypt._pgp:PGP",
    "xor": "resources.encrypt_decrypt._xor:XOR",
    "detect": "resources.encrypt_decrypt.detect:EncryptionDetector",
    "encode_decode": "resources.encode_decode:EncodeDecode",
    "file_checker": "resources.file_checker:FileCheckRunner",
    "hashing": "resources.hashing:Hashing",
    "time_converter": "resources.time_converter:TimestampConverter",
    "password": "resources.password:PasswordGenerator",
    "image": "resources.image_base64:ImageConverter",
    "heic": "resources.heic:HeicConverter",
}


def children(node) -> dict:
    """Menu entries below a node; empty for an action."""
    return (
        getattr(node, "submenu_categories", None)
        or getattr(node, "submenu_items", None)
        or {}
    )


class Main:
    """Main application class."""

    def __init__(self, ui: UIHandlerProtocol | None = None) -> None:
        """Set up the UI handler, the menu configuration and the
        module cache."""
        self.ui = ui or RichUIHandler(get_time=get_time)
        self.config = GLOBAL_CONFIG
        self._modules = {}


    def module(self, name: str):
        """Return the named handler object, creating it on first use."""
        if name not in self._modules:
            path, class_name = MODULES[name].split(":")
            cls = getattr(importlib.import_module(path), class_name)
            self._modules[name] = cls(ui=self.ui)
        return self._modules[name]


    def run_action(self, node) -> None:
        """Run one menu action. Errors and Ctrl+C come back to the menu."""
        logger.info(f"Running => {node.label}")
        try:
            handler = getattr(self.module(node.handler_module), node.handler_method)
            handler(**node.handler_kwargs)
        except KeyboardInterrupt:
            self.ui.warning("Operation cancelled.")
        except Exception as err:
            logger.exception(f"{node.label} failed")
            self.ui.error(f"{node.label} failed => {err}")


    def show_menu(self, title: str, entries: dict, is_root: bool) -> None:
        """Clear the screen and draw one menu level."""
        table = Table(box=None, show_header=False, padding=(0, 5, 0, 1))
        table.add_row("\n[light_goldenrod1]What do you want to do?\n")
        for key, node in sorted(entries.items()):
            table.add_row(
                f"[white][{key}] [b][orange1]{node.label}[/][/b] "
                f"[grey58][{node.description}]"
            )
        table.add_row()
        if not is_root:
            table.add_row("[R] Return to the previous menu")
        table.add_row("[Q] Quit the application")
        table.add_row()

        subtitle = (
            f"[grey74][dim][i]Written by: {__author__} | Last Updated: "
            f"{__last_updated__}"
        )
        console.print(Panel.fit(
            table,
            title=f"[bright_blue]\n{title}",
            subtitle=subtitle if is_root else None,
        ))


    def run_menu(
            self,
            title: str,
            entries: dict,
            is_root: bool = False
    ) -> None:
        """Show one menu level until the user goes back or quits."""
        utils.clear_screen()
        while True:
            self.show_menu(title, entries, is_root)
            try:
                choice = self.ui.prompt(
                    "ENTER CHOICE", menu_prompt=True
                ).strip().lower()
            except (KeyboardInterrupt, EOFError):
                choice = "q"

            if choice == "q":
                utils.exit_application(self.ui)
            if choice == "r" and not is_root:
                return

            node = entries.get(choice)
            if node is None:
                utils.clear_screen()
                self.ui.warning("Invalid choice. Please try again.")
                continue

            if children(node):
                self.run_menu(node.label, children(node))
            else:
                self.run_action(node)
                # Keep the results on screen until the user has read them
                try:
                    console.input("\nPress [ENTER] to continue...")
                except (KeyboardInterrupt, EOFError):
                    pass
            utils.clear_screen()


    def main(self) -> None:
        """Run the interactive menu, starting at the top level."""
        self.run_menu(
            f"{self.config.app_name} (v.{__version__})",
            self.config.main_categories,
            is_root=True,
        )


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the command-line subcommands."""
    parser = argparse.ArgumentParser(
        prog="toolbox",
        description="Run without arguments for the interactive menu.",
    )
    commands = parser.add_subparsers(dest="command")

    hash_ = commands.add_parser("hash", help="hash a file, folder or text")
    hash_.add_argument("target")
    hash_.add_argument("--text", action="store_true", help="hash TARGET itself")
    hash_.add_argument("-r", "--recursive", action="store_true")
    for name in ("md5", "sha1", "sha256", "sha512", "blake2b"):
        hash_.add_argument(
            f"--{name}", dest="algorithms", action="append_const", const=name
        )

    compare = hash_.add_mutually_exclusive_group()
    compare.add_argument(
        "--verify", metavar="HASH", help="compare TARGET with a known hash"
    )
    compare.add_argument(
        "--save", type=Path, metavar="FILE",
        help="save a folder's hashes (SHA-256 by default)",
    )
    compare.add_argument(
        "--check", type=Path, metavar="FILE",
        help="compare a folder with saved hashes",
    )

    for action in ("encrypt", "decrypt"):
        cmd = commands.add_parser(
            action, help=f"{action} a file or folder with a password (AES-GCM)"
        )
        cmd.add_argument("target", type=Path)
        cmd.add_argument("-o", "--output-dir", type=Path)
        cmd.add_argument("-r", "--recursive", action="store_true")

    convert = commands.add_parser("convert", help="convert encoded text")
    convert.add_argument("input_type", choices=[
        "ascii", "base64", "binary", "decimal_int", "decimal_str",
        "hexadecimal", "morse_code", "octal", "rotate",
    ])
    convert.add_argument("value")
    convert.add_argument("--shift", type=int, help="places to shift (rotate)")

    for name, text in (
        ("check", "compare file extensions with file headers"),
        ("detect", "look for encrypted files"),
    ):
        cmd = commands.add_parser(name, help=text)
        cmd.add_argument("target", type=Path)
        cmd.add_argument("-r", "--recursive", action="store_true")
        cmd.add_argument(
            "--export", type=Path, metavar="FILE", help="save a CSV report"
        )
        cmd.add_argument(
            "--json", action="store_true", help="print the results as JSON"
        )

    add_time_parser(commands)
    add_key_parser(commands)
    add_pgp_parser(commands)
    add_password_parser(commands)
    add_image_parser(commands)

    return parser


def add_image_parser(commands) -> None:
    """Add the 'image' subcommands."""
    image = commands.add_parser("image", help="Base64 and HEIC conversion")
    actions = image.add_subparsers(dest="action", required=True)

    cmd = actions.add_parser("encode", help="image to Base64")
    cmd.add_argument("target", type=Path)
    cmd.add_argument("-o", "--output", type=Path, help="default: print it")
    cmd.add_argument(
        "--data-uri", action="store_true", help="add the 'data:' prefix"
    )

    cmd = actions.add_parser("decode", help="Base64 text file to image")
    cmd.add_argument("target", type=Path)
    cmd.add_argument(
        "-o", "--output", type=Path,
        help="default: the input name without .txt and .b64",
    )

    cmd = actions.add_parser("convert", help="HEIC to JPG or PNG")
    cmd.add_argument("target", type=Path, help="a photo or a folder")
    cmd.add_argument("--to", choices=["jpg", "png"], default="jpg")
    cmd.add_argument(
        "-o", "--output-dir", type=Path, help="default: next to the photo"
    )
    cmd.add_argument("-r", "--recursive", action="store_true")
    cmd.add_argument(
        "--quality", type=int, default=95, choices=range(1, 101),
        metavar="1-100", help="JPG quality (default: 95)",
    )


def add_password_parser(commands) -> None:
    """Add the 'password' command."""
    cmd = commands.add_parser("password", help="generate random passwords")
    cmd.add_argument("--length", type=int, default=20)
    cmd.add_argument("--count", type=int, default=1)
    for name in ("lower", "upper", "digits", "symbols"):
        cmd.add_argument(f"--no-{name}", dest=name, action="store_false")
    cmd.add_argument(
        "--no-ambiguous", dest="ambiguous", action="store_false",
        help="leave out look-alike characters",
    )


def add_time_parser(commands) -> None:
    """Add the 'time' subcommands."""
    time_ = commands.add_parser("time", help="decode or encode timestamps")
    actions = time_.add_subparsers(dest="action", required=True)
    for name, text in (
        ("decode", "decode a timestamp"),
        ("analyze", "show every possible reading of a value"),
    ):
        cmd = actions.add_parser(name, help=text)
        cmd.add_argument("value")
        cmd.add_argument("--tz", help="also show this zone, e.g. Europe/Paris")

    cmd = actions.add_parser("encode", help="encode a UTC datetime")
    cmd.add_argument("value", help="'YYYY-MM-DD HH:MM:SS[.fff]' in UTC")
    cmd.add_argument("--format", default="all", choices=[
        "unix", "unix_ms", "windows", "apple", "hfs_plus", "ms_dos",
        "ticks", "all",
    ])


def add_key_parser(commands) -> None:
    """Add the 'key' subcommands."""
    key = commands.add_parser("key", help="encrypt with a .key file")
    actions = key.add_subparsers(dest="action", required=True)

    create = actions.add_parser("create", help="create a new .key file")
    create.add_argument("name", help="file name without the extension")
    create.add_argument("-o", "--output-dir", type=Path, default=Path("."))
    create.add_argument(
        "--password", action="store_true",
        help="derive the key from a password",
    )
    create.add_argument(
        "--verify-file", action="store_true",
        help="also save the key's SHA-256 hash",
    )

    for action in ("encrypt", "decrypt"):
        cmd = actions.add_parser(action, help=f"{action} a file or folder")
        cmd.add_argument("target", type=Path)
        cmd.add_argument("--key-file", type=Path, required=True)
        cmd.add_argument("-r", "--recursive", action="store_true")


def add_pgp_parser(commands) -> None:
    """Add the 'pgp' subcommands."""
    pgp = commands.add_parser("pgp", help="PGP keys, encryption and signing")
    actions = pgp.add_subparsers(dest="action", required=True)

    actions.add_parser("generate", help="create a key pair (asks questions)")
    cmd = actions.add_parser("import", help="import a key")
    cmd.add_argument("target", type=Path)

    for action in ("encrypt", "decrypt"):
        cmd = actions.add_parser(action, help=f"{action} a file or folder")
        cmd.add_argument("target", type=Path)
        cmd.add_argument("-r", "--recursive", action="store_true")
        cmd.add_argument("--output", type=Path, help="output file (one file)")
        cmd.add_argument(
            "--armor", action="store_true",
            help="use .asc files (for a folder decrypt, include them)",
        )
        if action == "encrypt":
            method = cmd.add_mutually_exclusive_group(required=True)
            method.add_argument("--password", action="store_true")
            method.add_argument(
                "-R", "--recipient", action="append",
                help="email or key ID; repeat for more than one",
            )

    cmd = actions.add_parser("sign", help="sign a file")
    cmd.add_argument("target", type=Path)
    cmd.add_argument("--signer", required=True, help="email or key ID")
    cmd.add_argument(
        "--type", default="detached",
        choices=["clearsign", "detached", "inline"],
    )
    cmd.add_argument("--armor", action="store_true")

    cmd = actions.add_parser("verify", help="verify a signature")
    cmd.add_argument("target", type=Path, help="signature or signed file")
    cmd.add_argument(
        "original", type=Path, nargs="?",
        help="the signed file, for a detached signature",
    )
    cmd.add_argument("--signer", help="expected email or key ID")


def list_files(target: Path, recursive: bool) -> list:
    """Return the target file, or the files inside the target folder."""
    if target.is_file():
        return [target]
    found = target.rglob("*") if recursive else target.iterdir()
    return [f for f in found if f.is_file()]


def run_hash(app: Main, args: argparse.Namespace) -> None:
    """Hash text, a file or a folder."""
    from config.results import Results
    hashing = app.module("hashing")
    if args.verify is not None:
        if not hashing.verify_hash(
            args.target, args.verify, args.algorithms, args.text
        ):
            sys.exit(1)
        return
    if args.save or args.check:
        if args.text:
            raise ValueError("--save and --check work on folders, not text")
        if args.check:
            ok = hashing.check_manifest(args.target, args.check)
        else:
            algorithms = args.algorithms or ["sha256"]
            if len(algorithms) > 1:
                raise ValueError("--save takes one algorithm")
            ok = hashing.save_manifest(
                args.target, args.save, algorithms[0], args.recursive
            )
        if not ok:
            sys.exit(1)
        return
    if args.text:
        result = hashing.compute_string_hash(args.target, args.algorithms)
    elif Path(args.target).is_file():
        result = hashing.compute_file_hash(args.target, args.algorithms)
    else:
        result = hashing.compute_directory_hash(
            args.target, args.algorithms, recursive=args.recursive
        )
    Results.print_hasher_results(hashing, results_dict=result)
    if result.get("Validation OK") != "True":
        sys.exit(1)


def run_aes(app: Main, args: argparse.Namespace) -> None:
    """Encrypt or decrypt with a password (AES-GCM)."""
    aes = app.module("aes")
    password = (
        utils.get_confirmed_password(app.ui)
        if args.command == "encrypt" else getpass("Password: ")
    )
    if args.target.is_file():
        aes.aes_process_file(
            args.target, args.output_dir, password, args.command
        )
    else:
        aes.aes_process_folder(
            args.target, args.output_dir, password, args.command,
            args.recursive,
        )
        if aes.failed:
            sys.exit(1)


def run_password(app: Main, args: argparse.Namespace) -> None:
    """Print random passwords."""
    app.module("password").print_passwords(
        args.count, length=args.length, lower=args.lower, upper=args.upper,
        digits=args.digits, symbols=args.symbols, ambiguous=args.ambiguous,
    )


def run_image(app: Main, args: argparse.Namespace) -> None:
    """Convert between images and Base64, or convert HEIC photos."""
    if args.action == "convert":
        heic = app.module("heic")
        if args.target.is_file():
            heic.convert_file(
                args.target, args.output_dir, args.to, args.quality
            )
        else:
            heic.convert_folder(
                args.target, args.output_dir, args.to, args.quality,
                args.recursive,
            )
            if heic.failed:
                sys.exit(1)
        return

    images = app.module("image")
    if args.action == "decode":
        images.save_image(args.target, args.output)
    elif args.output:
        images.save_base64(args.target, args.output, args.data_uri)
    else:
        from resources.image_base64 import encode_image
        # Plain print, so the output can be piped
        print(encode_image(args.target, args.data_uri))


def run_convert(app: Main, args: argparse.Namespace) -> None:
    """Convert encoded text, or rotate it."""
    from config.results import Results
    converter = app.module("encode_decode")
    if args.input_type == "rotate":
        if args.shift is None:
            raise ValueError("'rotate' needs --shift")
        result = {
            "Input Type": "Rotate String",
            "Input Value": args.value,
            "Validation OK": True,
            "Ascii": converter.run_rotate_string(args.value, args.shift),
        }
    else:
        result = converter._build_conversion_dict(args.input_type, args.value)
    Results.print_encode_decode_results_table(results_dict=result)
    if not result["Validation OK"]:
        sys.exit(1)


def run_scan(app: Main, args: argparse.Namespace) -> None:
    """Run 'check' or 'detect', then print and export the results."""
    if args.json:
        # Messages go to stderr so that stdout holds only the JSON
        app.ui = RichUIHandler(console=Console(stderr=True), get_time=get_time)

    files = list_files(args.target, args.recursive)
    if args.command == "check":
        tool = app.module("file_checker")
        results = [tool.scan_single_file(f) for f in files]
        report, export = tool.print_report, tool.export_csv
    else:
        tool = app.module("detect")
        results = [tool.inspect_file(f) for f in files]
        report = tool.print_detect_results_table
        export = tool.export_results_csv

    if args.json:
        print(json.dumps(results, indent=2, default=str))
    else:
        report(results, export=False)

    if args.export:
        utils.check_overwrite(app.ui, args.export)
        export(results, args.export)
        app.ui.success(f"Report saved => '{args.export}'.")


def run_time(app: Main, args: argparse.Namespace) -> None:
    """Decode, encode or analyze a timestamp."""
    converter = app.module("time_converter")
    if args.action == "encode":
        converter.show_encoded(converter.encode(args.value, args.format))
        return

    if args.tz:
        try:
            ZoneInfo(args.tz)
        except (KeyError, ValueError) as err:
            raise ValueError(f"Unknown timezone => '{args.tz}'") from err

    if args.action == "decode":
        converter.show_decoded(converter.decode(args.value, target_tz=args.tz))
    elif not converter.show_ambiguity_report(args.value, args.tz):
        sys.exit(1)


def run_key(app: Main, args: argparse.Namespace) -> None:
    """Create a .key file, or encrypt or decrypt with one."""
    key = app.module("key")
    if args.action == "create":
        password = (
            utils.get_confirmed_password(app.ui) if args.password else None
        )
        key.create_key_file(
            args.output_dir, args.name, password, args.verify_file
        )
    elif args.target.is_file():
        key.key_process_file(args.key_file, args.target, args.action)
    else:
        if not args.key_file.is_file():
            raise FileNotFoundError(f"Key file not found => {args.key_file}")
        key.key_process_folder(
            args.key_file, args.target, args.action, args.recursive
        )
        if key.failed:
            sys.exit(1)


def run_pgp(app: Main, args: argparse.Namespace) -> None:
    """Run one PGP action."""
    pgp = app.module("pgp")
    if args.action == "generate":
        pgp.generate_pgp_key_pair()
    elif args.action == "import":
        if not pgp.import_key(args.target):
            sys.exit(1)
    elif args.action == "sign":
        pgp.pgp_sign_file(
            target_file=args.target,
            signer_email=args.signer,
            password=getpass("Private key passphrase: "),
            sig_type={"clearsign": "1", "detached": "2", "inline": "3"}
            [args.type],
            armored=args.armor,
        )
    elif args.action == "verify":
        if not pgp.pgp_verify_signature(
            args.target, args.original, args.signer
        ):
            sys.exit(1)
    else:
        run_pgp_crypt(app, pgp, args)


def run_pgp_crypt(app: Main, pgp, args: argparse.Namespace) -> None:
    """Encrypt or decrypt a file or folder with PGP."""
    recipients = getattr(args, "recipient", None)
    password = None
    if args.action == "decrypt":
        password = getpass("Passphrase: ") or None
    elif args.password:
        password = utils.get_confirmed_password(app.ui)
    symmetric = args.action == "encrypt" and args.password

    if args.target.is_file():
        pgp.pgp_process_file(
            action=args.action,
            target_file=args.target,
            recipients=recipients,
            output_path=args.output,
            armored=args.armor,
            symmetric=symmetric,
            password=password,
        )
        return

    if args.output:
        raise ValueError("--output can only be used with a single file")
    pgp.pgp_process_folder(
        target_dir=args.target,
        action=args.action,
        email_address=recipients,
        password=password,
        recursive=args.recursive,
        armored=args.armor,
        symmetric=symmetric,
    )
    if pgp.failed:
        sys.exit(1)


COMMANDS = {
    "hash": run_hash,
    "encrypt": run_aes,
    "decrypt": run_aes,
    "convert": run_convert,
    "check": run_scan,
    "detect": run_scan,
    "time": run_time,
    "key": run_key,
    "pgp": run_pgp,
    "password": run_password,
    "image": run_image,
}


def run_command(app: Main, args: argparse.Namespace) -> None:
    """Run one command-line subcommand without the menu."""
    target = getattr(args, "target", None)
    is_text = getattr(args, "text", False)
    if target is not None and not is_text and not Path(target).exists():
        raise FileNotFoundError(f"Path not found => {target}")
    COMMANDS[args.command](app, args)


def cli(argv: list[str] | None = None) -> None:
    """Run a subcommand if one was given, otherwise open the menu."""
    args = build_parser().parse_args(argv)
    app = Main()
    logger.info(f"Version: {__version__}")
    if not args.command:
        app.main()
        return
    try:
        run_command(app, args)
    except KeyboardInterrupt:
        app.ui.warning("Operation cancelled.")
        sys.exit(130)
    except Exception as err:
        logger.exception(f"{args.command} failed => {err}.")
        app.ui.error(f"{args.command} failed => {err}.")
        sys.exit(1)


if __name__ == "__main__":
    cli()
