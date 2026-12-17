# AES-256-GCM File Encryption Tool

A file encryption tool built in Python, with a graphical interface and a command-line interface. It encrypts and decrypts any file using **AES-256-GCM** with a key derived from your password by **Argon2id**. Built as a practical cybersecurity project at the end of the Python fundamentals module of the Technology Innovation Program (TIP).

```
file.pdf      +  password          →  file.pdf.enc  (original deleted)
file.pdf.enc  +  correct password  →  file.pdf      (restored)
```

![The app choosing a file, entering a password and showing the encrypted file](docs/screenshot.png)

> **There is no password recovery.** If you forget the password, the file cannot be decrypted.

---

## Features

- **Any file type and size**: files are processed in 1 MiB chunks, so large files do not fill up memory
- **Tamper detection**: a modified, truncated or reordered file is rejected
- **Argon2id key derivation**: memory-hard, which slows down password guessing on GPUs
- **Safe writes**: output appears only once it is complete, and the source file is deleted only after that
- **No accidental overwriting**: both interfaces ask before replacing an existing file
- **No accidental double encryption**: both interfaces ask before encrypting a `.enc` file again
- **Password confirmation** when encrypting, so a typo cannot lock you out
- **Compatible with older files**: files made by the first version of this tool still decrypt

---

## Download

Get the app from the [latest release](https://github.com/raoulkhaleb/aesgcm/releases/latest). You do not need Python.

| System | File | First start |
|--------|------|-------------|
| Windows | `AESGCM-Windows.exe` | Double-click it. If Windows shows a blue warning, choose **More info**, then **Run anyway** |
| macOS (Apple silicon) | `AESGCM-macOS.zip` | Unzip and open it. If macOS blocks it, allow it in **System Settings → Privacy & Security** |
| Linux (x86-64) | `AESGCM-Linux` | Run `chmod +x AESGCM-Linux`, then `./AESGCM-Linux` |

The warnings appear because the app is not signed with a paid developer certificate.

---

## Run from source

Requires Python 3.10 or newer.

```bash
git clone https://github.com/raoulkhaleb/aesgcm.git
cd aesgcm
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

For the command line only, `pip install "cryptography>=44"` is enough. The GUI also needs PySide6.

---

## Usage

### Graphical interface

```bash
python gui.py
```

1. Drop a file on the window, or click the padlock to choose one. Files ending in `.enc` are decrypted, anything else is encrypted. To switch yourself, click the circle that peeks in from the side of the coloured panel.
2. Enter the password, twice when encrypting. A bar gives a rough idea of its strength.
3. Turn off the delete switch if you want to keep the source file.
4. Click **Encrypt file** or **Decrypt file**. You can cancel while it runs.
5. The last screen shows the new file and the folder it was saved in.

Green means encrypting and blue means decrypting. The padlock shuts when a file is locked, opens when it is unlocked, and closes its eyes while you type a hidden password. The window follows your system's light or dark mode. `Ctrl+O` chooses a file and `Esc` goes back or cancels.

### Command line

```bash
python index.py
```

Encrypting:

```
Encrypt or Decrypt? (e/d): e
File (.ext): secret.pdf
Password:
Confirm password:

File encrypted successfully!
File saved as 'secret.pdf.enc'
```

Decrypting:

```
Encrypt or Decrypt? (e/d): d
File (.ext): secret.pdf.enc
Password:

File decrypted successfully!
File saved as 'secret.pdf'
```

The command line always deletes the source file after a successful run. If the password is wrong, nothing is changed:

```
Decryption failed: Wrong password, or the file has been modified.
```

---

## Security Design

```
Password + random salt (16 bytes)
        ↓
   Argon2id (3 passes, 64 MiB, 4 lanes)
        ↓
   32-byte AES-256 key
        ↓
   AES-GCM, one 1 MiB chunk at a time
        ↓
   [header | chunk + tag | chunk + tag | ...]  →  file.enc
```

### `.enc` file structure

| Bytes | Content | Purpose |
|-------|---------|---------|
| `[0:8]` | `AESGCM`, a zero byte, version `2` | Identifies the format |
| `[8:24]` | Salt | Re-derives the key on decryption |
| `[24:31]` | Nonce prefix | Random part of every chunk's nonce |
| `[31:]` | Chunks | Up to 1 MiB of ciphertext, each followed by a 16-byte tag |

Each chunk's 12-byte nonce is the prefix (7 bytes), the chunk number (4 bytes) and a last-chunk flag (1 byte). The header is authenticated with every chunk. Together these make decryption fail if chunks are moved, removed or added, or if the header is edited.

The first version of this tool wrote `salt (16) | nonce (12) | ciphertext + tag` with a PBKDF2-HMAC-SHA256 key (100,000 iterations). Those files are recognised by the missing header. To upgrade one, decrypt it and encrypt it again.

### Why AES-GCM?

| Mode | Encrypts | Detects tampering |
|------|----------|-------------------|
| ECB  | ✓ | ✗ (patterns leak) |
| CBC  | ✓ | ✗ (silent corruption) |
| **GCM** | ✓ | ✓ (authentication tag) |

### Limitations

- **Deleting is not wiping.** The source file is removed normally, so its contents may be recoverable from the disk, backups or snapshots. Use full-disk encryption if that matters to you.
- **The password is the weak point.** Argon2id slows guessing down, but a short or common password can still be guessed. Use a long passphrase.
- **Names and sizes are visible.** The `.enc` file reveals the original file name and its approximate size.
- **One file at a time.** To encrypt a folder, put it in an archive first.
- This is a learning project and has not been independently audited.

---

## Code Structure

| File | Contents |
|------|----------|
| `crypto.py` | Key derivation, file format, encryption and decryption |
| `gui.py` | Graphical interface (PySide6) |
| `padlock.py` | The animated padlock used by the GUI |
| `index.py` | Command-line interface |
| `test_crypto.py`, `test_gui.py` | Tests |

Run the tests with:

```bash
python -m unittest
```

---

## Author

KANOBAYIRE Raoul Khaleb, Technology Innovation Program (TIP)

## License

[MIT License](LICENSE): free to use, modify, and distribute.
