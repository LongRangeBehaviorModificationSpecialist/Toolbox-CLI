#!/usr/bin/env python3

from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from datetime import datetime
import os
from pathlib import Path
from rich.progress import Progress, BarColumn, TextColumn, TimeRemainingColumn
from typing import List, Optional, Tuple

from . import install
from config.log_config import get_logger
from resources.signatures import FILE_SIGNATURES, HEIF_BRANDS
import utils
from utils import UIHandlerProtocol, RichUIHandler, get_time


logger = get_logger()
install()


class FileTypeValidator:
    """Validates file types by comparing magic bytes against extensions."""

    # Changed from 8 to handle longer signatures
    DEFAULT_HEADER_SIZE = 16

    def __init__(
            self,
            max_workers: Optional[int] = None,
            ui: UIHandlerProtocol | None = None
    ) -> None:
        """Initialise the validator.

        Args:
            max_workers: Thread pool size for parallel scanning. Defaults
                to min(32, os.cpu_count() * 4).
            ui: Handler for messages shown to the user.

        Returns:
            None.
        """
        self.ui = ui or RichUIHandler(get_time=get_time)
        self.max_workers = max_workers or min(32, (os.cpu_count() or 4) * 4)


    # --- Signature checking
    def get_file_signature(
            self,
            filepath: Path | str,
            num_bytes: int = DEFAULT_HEADER_SIZE
    ) -> bytes:
        """Read the first n bytes of a file to get the file signature.

        Args:
            filepath: path to the file to be read.
            num_bytes: number of bytes to be read from the beginning of the
                file.

        Returns:
            bytes: first n bytes of the file.
        """
        with open(filepath, 'rb') as f:
            return f.read(num_bytes)


    def get_extension(self, filepath: Path | str) -> str:
        """Get file extension including the dot, lowercase.

        Args:
            filepath: path to the file being read.

        Returns:
            the file extension (in lower case), including the '.'
        """
        _, ext = os.path.splitext(filepath)
        return ext.lower()


    def find_matching_signature(self, header_bytes: bytes) -> List[str]:
        """Find which file signature(s) match the provided bytes.

        Each extension may have multiple valid magic byte sequences,
        so we check every entry in the list.

        Args:
            header_bytes: the known header signature of a file.

        Returns:
            list of file types with a matching file signature.
        """
        # Checked first, because some of the MP4 signatures match these too
        if header_bytes[4:8] == b"ftyp" and header_bytes[8:12] in HEIF_BRANDS:
            return [".heic", ".heif"]

        matches = []

        for ext, sig_list in FILE_SIGNATURES.items():
            for sig in sig_list:
                if not isinstance(sig, bytes) or not sig:
                    continue
                if header_bytes.startswith(sig):
                    matches.append(ext)
                    break
        return matches


    def validate_file_type(
            self,
            filepath: Path | str,
            strict: bool = False
    ) -> Tuple[bool, List[str], str]:
        """Validate if file extension matches its actual type based on
        signature.
        """
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"File not found => '{filepath}'.")

        claimed_ext = self.get_extension(filepath)

        try:
            header_bytes = self.get_file_signature(filepath)
        except IOError as err:
            raise IOError(f"Cannot read file: '{filepath}' => {str(err)}.")

        if not header_bytes:
            return (False, [], claimed_ext)

        matching_sigs = self.find_matching_signature(header_bytes)

        if not matching_sigs:
            return (False, [], claimed_ext)

        # Direct match — claimed extension is in the detected list
        if claimed_ext in matching_sigs:
            return (True, matching_sigs, claimed_ext)

        if strict:
            return (False, matching_sigs, claimed_ext)
        else:
            # Check compatibility groups (e.g., .jpg <-> .jpeg)
            compatible_groups = {
                (".jpg", ".jpeg"),
                (".docx", ".xlsx", ".pptx"),
                (".tiff", ".tif"),
                (".html", ".htm"),
            }

            for group in compatible_groups:
                if claimed_ext in group:
                    # If ANY detected ext is in the same compatible
                    # group, it's valid
                    if any(sig_ext in group for sig_ext in matching_sigs):
                        return (True, matching_sigs, claimed_ext)

            return (False, matching_sigs, claimed_ext)


class FileCheckRunner:
    """Interactive runner with parallel scanning and config support."""

    def __init__(
            self,
            validator: Optional[FileTypeValidator] = None,
            ui: UIHandlerProtocol | None = None
    ) -> None:
        """Use the given validator and UI handler, or create defaults."""
        self.ui = ui or RichUIHandler(get_time=get_time)
        self.validator = validator or FileTypeValidator()


    # --- Interactive prompts
    @staticmethod
    def _prompt_yes_no(prompt: str, default: Optional[bool] = None) -> bool:
        """Ask a yes/no question until the answer is valid."""
        hint = "[Y/n]" if default is True else "[y/N]" if default is False else "[y/n]"
        while True:
            raw = input(f"{prompt} {hint}: ").strip().lower()
            if not raw and default is not None:
                return default
            if raw in ("y", "yes"):
                return True
            if raw in ("n", "no"):
                return False
            print("Please enter 'y' or 'n'")


    def scan_single_file(self, file_path: Path | str) -> dict:
        """Scan one file and return a result dictionary."""
        target_path = Path(file_path).resolve()

        result = {
            "path": target_path,
            "valid": False,
            "detected_exts": [],
            "claimed_ext": "",
            "error": None,
        }
        try:
            is_valid, detected_exts, claimed_ext = (
                self.validator.validate_file_type(
                    target_path,
                    strict=False,
                )
            )
            # Normalize to list
            if isinstance(detected_exts, str):
                detected_exts = [detected_exts]
            elif not isinstance(detected_exts, list):
                detected_exts = list(detected_exts)

            result["valid"] = is_valid
            result["detected_exts"] = detected_exts  # now is a list
            result["claimed_ext"] = claimed_ext
        except Exception as err:
            result["error"] = str(err)

        return result


    def scan_files_parallel(
            self,
            file_paths: List[Path | str],
            progress: bool,
    ) -> List[dict]:
        """Scan multiple files concurrently using a thread pool.

        Threads are chosen over processes because the workload is
        I/O-bound (reading a few header bytes per file), not CPU-bound.
        ThreadPoolExecutor avoids pickling overhead and IPC costs.

        Args:
            file_paths: List of file paths to scan.
            progress: If True, print progress dots during scanning.

        Returns:
            List of result dicts in the same order as input paths.
        """
        self.ui.info(f"Stating scan_files_parallel() method...")
        logger.info("Method started...")
        results: List[Optional[dict]] = [None] * len(file_paths)
        total = len(file_paths)
        logger.info(f"There are {total} files to be scanned...")


        def _scan():
            """Scan files in a thread pool, storing results in input order and
            yielding after each.
            """
            with ThreadPoolExecutor(max_workers=self.validator.max_workers) as executor:
                # Submit all tasks, mapping future -> index for ordered results
                future_to_idx = {
                    executor.submit(self.scan_single_file, fp): idx
                    for idx, fp in enumerate(file_paths)
                }

                for future in as_completed(future_to_idx):
                    idx = future_to_idx[future]
                    try:
                        results[idx] = future.result()
                    except Exception as err:
                        results[idx] = {
                            "path": file_paths[idx],
                            "valid": False,
                            "detected_exts": [],
                            "claimed_ext": "",
                            "error": str(err),
                        }
                    yield

        if not progress:
            # Run without the progress bar
            for _ in _scan():
                pass
            return [r for r in results if r is not None]

        # Run with Rich progress bar
        progress_columns = [
            TextColumn("[bold blue]Scanning"),
            BarColumn(bar_width=40),
            TextColumn("{task.completed}/{task.total}"),
            TextColumn("({task.percentage:>3.0f}%)"),
            TimeRemainingColumn(),
        ]

        with Progress(*progress_columns, console=self.ui.console) as prog:
            task_id = prog.add_task("scan", total=total)
            for _ in _scan():
                prog.advance(task_id)

        return [r for r in results if r is not None]


    def scan_directory(
            self,
            dir_path: Path | str,
            progress: bool,
            recursive: bool = False,
    ) -> List[dict]:
        """Collect all file paths in a directory and scan them in parallel.

        Collecting paths first (then batching the reads) is more efficient
        than spawning threads while still walking the tree, because
        os.walk itself is sequential and fast relative to file I/O.
        """
        file_paths: List[str] = []

        target_dir = Path(dir_path).resolve()

        if recursive:
            walker = os.walk(target_dir)
        else:
            try:
                entries = os.listdir(target_dir)
            except PermissionError as err:
                self.ui.error(
                    f"Cannot access directory '{target_dir}' => {err}."
                )
                return []

            walker = [(target_dir, [], entries)]

        for root, _dirs, files in walker:
            for file in files:
                file_path = os.path.join(root, file)
                if os.path.isfile(file_path):
                    file_paths.append(file_path)

        if not file_paths:
            self.ui.warning(f"No files found to scan in '{target_dir}'.")
            return []

        self.ui.info(
            f"Found {len(file_paths)} file(s). Starting parallel scan..."
        )

        return self.scan_files_parallel(file_paths, progress=progress)


    def run_file_checker(
            self,
            type: str,
            progress: bool = True
    ) -> List[dict]:
        """Main entry point: prompt user, scan, report."""
        # mode, path, recursive = self.prompt_user()

        logger.info(f"Method started ['type' = {type}]...")

        if type == "file":
            target_file = utils.get_file_path(self.ui)
            results = [self.scan_single_file(file_path=target_file)]
        else:
            target_dir = utils.get_directory_path(self.ui)
            recursive = utils.select_recursive_option(self.ui)
            logger.info(
                f"Calling the 'scan_directory()' method (dir_path = "
                f"'{target_dir}', recursive = '{recursive}', "
                f"progress = '{progress}')."
                )
            results = self.scan_directory(
                dir_path=target_dir,
                recursive=recursive,
                progress=progress,
            )

        if len(results) > 1:
            self.ui.prompt("Press [ENTER] to view the results...")

        self.print_report(results)

        return results


    # --- Reporting
    def print_report(self, results: List[dict], export: bool = True) -> None:
        """Print a readable summary of all checked files."""
        total = len(results)
        matched = sum(1 for r in results if r["valid"])
        mismatched = sum(
            1 for r in results if not r["valid"] and r["error"] is None
        )
        errors = sum(1 for r in results if r["error"] is not None)

        self.ui.success("===> RESULTS <===")

        for r in results:
            rel_path = r["path"]

            if r["error"]:
                self.ui.error(
                    f"ERROR => ({r['error']})\n"
                    f"{' ' * 39}{rel_path}"
                )
                continue

            # Format the detected extensions as a grouped list
            detected_list = r.get("detected_exts", [])
            if isinstance(detected_list, str):
                detected_list = [detected_list]
            elif not isinstance(detected_list, list):
                detected_list = list(detected_list)

            claimed_display = r["claimed_ext"] or "none"

            if len(detected_list) == 0:
                detected_display = "[dim]unknown[/dim]"
            elif len(detected_list) == 1:
                detected_display = detected_list[0]
            else:
                detected_display = f"[{', '.join(detected_list)}]"

            if r["valid"]:
                self.ui.success(f"MATCH    => \"{rel_path}\"")
            else:
                self.ui.warning(
                    f"MISMATCH => \"{rel_path}\"\n"
                    f"{' ' * 38}Actual/detected file type => "
                    f"[b]{detected_display}[/b]\n"
                    f"{' ' * 38}Current file extension => "
                    f"[b]{claimed_display}[/b]"
                )

            # self.ui.info(f"  {status}")

        self.ui.info("[dim]=[/dim]" * 60)
        self.ui.info(f"Total checked : {total}")
        self.ui.info(
            f"Matches       : [bright_green]{matched}[/bright_green]"
        )
        self.ui.info(
            f"Mismatches    : [bright_yellow]{mismatched}[/bright_yellow]"
        )
        self.ui.info(
            f"Errors        : [bright_red]{errors}[/bright_red]"
        )
        self.ui.info("[dim]=[/dim]" * 60)

        if total > 0:
            pct = (matched / total) * 100
            self.ui.info(
                f"Match rate      : [bright_blue]{pct:.1f}%[/bright_blue]"
            )

        export = export and self.ui.confirm(
            "Do you want to export the results to a CSV?",
            default="y",
        )

        if export:
            file_ext = "CSV"
            output_path = self.ui.prompt(
                "Enter the folder where the CSV file will be saved"
            ).strip("\"'")
            output_path = Path(output_path)
            csv_file_name = self.ui.prompt(
                "Enter the name of the output file (w/o file extension)"
            )
            timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            full_file_name = f"{timestamp}_{csv_file_name}.{file_ext}"
            csv_file = output_path / full_file_name
            if output_path:
                self.export_csv(
                    results=results,
                    output_path=csv_file,
                )


    def export_csv(
            self,
            results: List[dict],
            output_path: Path | str
    ) -> None:
        """Export results to CSV for further analysis."""
        with open(output_path, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow([
                "filepath",
                "valid",
                "detected_ext",
                "claimed_ext",
                "error",
            ])
            for r in results:
                # Join multiple extensions with semicolons for CSV safety
                detected = (
                    "; ".join(r["detected_exts"])
                    if r["detected_exts"]
                    else "unknown"
                )
                writer.writerow([
                    r["path"],
                    r["valid"],
                    detected,
                    r["claimed_ext"],
                    r["error"] or "",
                ])
        self.ui.success(f"Results exported to => '{output_path}'.")
