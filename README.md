# Toolbox-CLI

A Python command-line toolbox for encryption, data conversion, file type checking, timestamp conversion and hashing. Use it through an interactive menu or through subcommands.

## Features

| Area | What it does |
| --- | --- |
| Encryption | Fernet `.key` files, password-based AES-256-GCM, PGP (keys or password, signing and verification), XOR for text strings |
| Encryption detection | Estimates whether files are encrypted, using file headers and entropy |
| Data conversion | ASCII, Base64, binary, decimal, hexadecimal, octal, Morse code and string rotation |
| File type checker | Compares a file's extension with its header |
| Time converter | Decodes and encodes timestamps such as Unix, Windows FILETIME, Apple, HFS+, MS-DOS and .NET ticks |
| Hashing | Hashes text, files and folders, with MD5, SHA-1, SHA-256, SHA-512, BLAKE2b and others |

## Requirements

- Windows. The project is developed there, and `python-magic-bin` and some default paths assume it.
- Python 3.11
- [GnuPG](https://gnupg.org/download/), for the PGP features only

## Installation

From the repository folder:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Usage

### Interactive menu

```bash
python main.py
```

Choose options by number. `R` returns to the previous menu and `Q` quits.

### Command line

| Command | Purpose |
| --- | --- |
| `hash TARGET` | Hash a file or folder, or verify it |
| `password` | Generate random passwords |
| `image encode\|decode FILE` | Convert an image to Base64 text and back (`-o FILE`, `--data-uri`) |
| `image convert FILE_OR_FOLDER` | Convert HEIC photos to JPG or PNG (`--to`, `-o DIR`, `-r`, `--quality`) |
| `encrypt TARGET` | Encrypt a file or folder with a password (AES-GCM) |
| `decrypt TARGET` | Decrypt a file or folder with a password |
| `convert INPUT_TYPE VALUE` | Convert encoded text, or `rotate` it with `--shift N` |
| `check TARGET` | Compare file extensions with file headers |
| `detect TARGET` | Look for encrypted files |
| `time decode\|encode\|analyze VALUE` | Convert timestamps, or list every possible reading |
| `key create\|encrypt\|decrypt` | Work with `.key` files |
| `pgp generate\|import\|encrypt\|decrypt\|sign\|verify` | PGP keys, encryption and signatures |

Options:

- `-r`, `--recursive`: include subfolders (`hash`, `encrypt`, `decrypt`, `check`, `detect`, `key`, `pgp`)
- `-o DIR`, `--output-dir DIR`: where to write output (`encrypt`, `decrypt`)
- `--text`: hash the argument itself instead of a path (`hash`)
- `--md5`, `--sha1`, `--sha256`, `--sha512`, `--blake2b`: choose algorithms (`hash`)
- `--verify HASH`: compare a file or `--text` with a known hash (`hash`)
- `--save FILE`, `--check FILE`: record a folder's hashes, then list changed, missing and new files (`hash`)
- `--length N`, `--count N`, `--no-symbols`, `--no-digits`, `--no-upper`, `--no-lower`, `--no-ambiguous` (`password`)
- `--export FILE`: save a CSV report (`check`, `detect`)
- `--json`: print the results as JSON (`check`, `detect`)
- `--tz ZONE`: also show a zone such as `Europe/Paris` (`time decode`, `time analyze`)

Examples:

```bash
python main.py hash report.pdf --sha256
python main.py hash "some text" --text
python main.py hash setup.exe --verify <published hash>
python main.py hash my_folder -r --save hashes.json
python main.py hash my_folder --check hashes.json
python main.py password --length 24 --count 3
python main.py image encode photo.png -o photo.png.b64.txt
python main.py image decode photo.png.b64.txt -o copy.png
python main.py image convert iphone_photos -r -o converted
python main.py encrypt secrets.txt
python main.py decrypt secrets.txt.encrypted
python main.py encrypt my_folder -r -o encrypted_output
python main.py convert hexadecimal 6869
python main.py detect my_folder -r
python main.py check my_folder -r --export report.csv
python main.py time analyze 3800000000 --tz Europe/Paris
python main.py key create backup -o keys
python main.py key encrypt secrets.txt --key-file keys/<name>.key
python main.py pgp encrypt secrets.txt -R alice@example.com
python main.py pgp verify report.pdf.sig report.pdf
```

Passwords are prompted for, never passed as arguments. When setting one, press Enter to have a strong password generated. Run `python main.py <command> -h` for help on one command.

Exit codes: `0` for success, `1` for a failure and `130` if cancelled. `check` and `detect` report their findings in the output, not through the exit code.

## Encryption notes

- Password encryption derives the key with Argon2id and encrypts with AES-256-GCM. The output file has the suffix `.encrypted` and contains the salt, the IV and the ciphertext.
- A forgotten password or a lost key file cannot be recovered.
- You are asked before an existing file is overwritten.
- XOR is for obfuscation and learning only. Do not use it to protect real data.
- Keep private keys and `.key` files out of version control. `.gitignore` covers `*.asc` but not `*.key` or `*.salt`.

## File signatures

The file type checker's headers are listed in `resources/signatures.py`. Add an entry there to teach it another file type. Only the first 16 bytes of a file are compared.

## Logs

The app writes to `logs/app.log` in the folder you run it from, rotating at 10 MB.

## Tests

```bash
python -m unittest discover tests
```

The PGP tests use a temporary keyring and are skipped if `gpg` is not on your `PATH`.

## Project layout

```text
main.py             Entry point: menu and command line
utils.py            Prompts, UI handler and key derivation
versions.py         Version information
config/             Menu definition, logging and result tables
resources/          The tools: conversion, hashing, file checking, time conversion
resources/encrypt_decrypt/
                    Key file, AES, PGP, XOR and encryption detection
tests/              Unit tests
```

## License

`versions.py` declares the MIT license. The repository has no `LICENSE` file yet.
