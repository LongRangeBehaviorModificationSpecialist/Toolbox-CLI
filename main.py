#!/usr/bin/env python3

# TODO - Make this an "all in one tool"? Options to add:

# TODO - (a) QR code generator (with options to pick custom colors)
# TODO - (b) image-to-base64 / base64-to-image converter
# TODO - (c) password generator (w/ various requirements)
# TODO - (d) key word searcher (file names and contents)
# TODO - (e) file hash searcher (read from txt file or input)

import argparse
import importlib
import logging
from getpass import getpass
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.traceback import install
import sys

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
        "hexadecimal", "morse_code", "octal",
    ])
    convert.add_argument("value")

    for name, text in (
        ("check", "compare file extensions with file headers"),
        ("detect", "look for encrypted files"),
    ):
        cmd = commands.add_parser(name, help=text)
        cmd.add_argument("target", type=Path)
        cmd.add_argument("-r", "--recursive", action="store_true")

    return parser


def run_command(app: Main, args: argparse.Namespace) -> None:
    """Run one command-line subcommand without the menu."""
    target = getattr(args, "target", None)
    is_text = getattr(args, "text", False)
    if target is not None and not is_text and not Path(target).exists():
        raise FileNotFoundError(f"Path not found => {target}")


    def files() -> list:
        """Return the target file, or the files inside the target folder."""
        if Path(target).is_file():
            return [Path(target)]
        found = Path(target).rglob("*") if args.recursive else Path(target).iterdir()
        return [f for f in found if f.is_file()]

    if args.command == "hash":
        from config.results import Results
        hashing = app.module("hashing")
        if is_text:
            result = hashing.compute_string_hash(target, args.algorithms)
        elif Path(target).is_file():
            result = hashing.compute_file_hash(target, args.algorithms)
        else:
            result = hashing.compute_directory_hash(
                target, args.algorithms, recursive=args.recursive
            )
        Results.print_hasher_results(hashing, results_dict=result)
        if result.get("Validation OK") != "True":
            sys.exit(1)

    elif args.command in ("encrypt", "decrypt"):
        aes = app.module("aes")
        password = (
            utils.get_confirmed_password(app.ui)
            if args.command == "encrypt" else getpass("Password: ")
        )
        if target.is_file():
            aes.aes_process_file(target, args.output_dir, password, args.command)
        else:
            aes.aes_process_folder(
                target, args.output_dir, password, args.command, args.recursive
            )
            if aes.failed:
                sys.exit(1)

    elif args.command == "convert":
        from config.results import Results
        converter = app.module("encode_decode")
        result = converter._build_conversion_dict(args.input_type, args.value)
        Results.print_encode_decode_results_table(results_dict=result)
        if not result["Validation OK"]:
            sys.exit(1)

    elif args.command == "check":
        checker = app.module("file_checker")
        results = [checker.scan_single_file(f) for f in files()]
        checker.print_report(results, export=False)

    else:
        detector = app.module("detect")
        results = [detector.inspect_file(f) for f in files()]
        detector.print_detect_results_table(results, export=False)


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
