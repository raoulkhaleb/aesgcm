"""File encryption with AES-256-GCM. Shared by the command line and the GUI.

Version 2 file layout (everything written by this module):

    magic (8) | salt (16) | nonce prefix (7) | chunk | chunk | ... | last chunk

Each chunk is up to 1 MiB of plaintext plus a 16-byte GCM tag. Its nonce is
prefix (7) | chunk number (4) | last-chunk flag (1), and the whole header is
authenticated with every chunk. Reordering, removing or truncating chunks, or
editing the header, therefore makes decryption fail.

Version 1 files (salt | nonce | ciphertext, PBKDF2) can still be decrypted.
"""

import hashlib
import os
import stat
import tempfile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

EXTENSION = ".enc"

MAGIC_PREFIX = b"AESGCM\x00"
MAGIC = MAGIC_PREFIX + b"\x02"
SALT_SIZE = 16
PREFIX_SIZE = 7
HEADER_SIZE = len(MAGIC) + SALT_SIZE + PREFIX_SIZE
TAG_SIZE = 16
CHUNK_SIZE = 1024 * 1024
MAX_CHUNKS = 2**32

V1_NONCE_SIZE = 12
V1_ITERATIONS = 100_000


class CryptoError(Exception):
    """A failure whose message can be shown to the user as it is."""


class OutputExistsError(CryptoError):
    def __init__(self, path):
        super().__init__(f"'{path}' already exists.")
        self.path = path


class Cancelled(Exception):
    """Raise this from a progress callback to stop. No output is left behind."""


def encrypted_name(filename):
    return filename + EXTENSION


def decrypted_name(filename):
    if filename.lower().endswith(EXTENSION) and os.path.basename(filename).lower() != EXTENSION:
        return filename[: -len(EXTENSION)]
    return filename + ".decrypted"


def looks_encrypted(filename):
    """Whether this tool seems to have made the file. Version 1 files have only their name."""
    if filename.lower().endswith(EXTENSION):
        return True
    try:
        with open(filename, "rb") as f:
            return f.read(len(MAGIC_PREFIX)) == MAGIC_PREFIX
    except OSError:
        return False


def encrypt_file(filename, password, *, overwrite=False, delete_original=True, progress=None):
    """Encrypt filename to filename.enc and return the new path."""
    if not password:
        raise CryptoError("The password cannot be empty.")

    def write(source, target, total):
        header = MAGIC + os.urandom(SALT_SIZE + PREFIX_SIZE)
        target.write(header)
        _encrypt_chunks(source, target, header, password, total, progress)

    return _process(filename, encrypted_name(filename), write, overwrite, delete_original)


def decrypt_file(filename, password, *, overwrite=False, delete_original=True, progress=None):
    """Decrypt filename and return the path of the restored file."""

    def write(source, target, total):
        header = source.read(HEADER_SIZE)
        if header.startswith(MAGIC) and len(header) == HEADER_SIZE:
            _decrypt_chunks(source, target, header, password, total, progress)
        elif header.startswith(MAGIC_PREFIX):
            raise CryptoError("This file is damaged or was made by a newer version of this tool.")
        else:
            target.write(_decrypt_v1(header + source.read(), password))

    return _process(filename, decrypted_name(filename), write, overwrite, delete_original)


def _derive_key(password, salt):
    # Second recommended option of RFC 9106: 3 passes over 64 MiB, 4 lanes.
    kdf = Argon2id(salt=salt, length=32, iterations=3, lanes=4, memory_cost=64 * 1024)
    return kdf.derive(password.encode())


def _nonce(header, number, last):
    if number >= MAX_CHUNKS:
        raise CryptoError("The file is too large.")
    return header[-PREFIX_SIZE:] + number.to_bytes(4, "big") + bytes([last])


def _chunks(source, size):
    """Yield (number, chunk, is_last). An empty source gives one empty chunk."""
    number = 0
    chunk = source.read(size)
    while True:
        following = source.read(size)
        yield number, chunk, not following
        if not following:
            return
        number, chunk = number + 1, following


def _encrypt_chunks(source, target, header, password, total, progress):
    aes = AESGCM(_derive_key(password, header[len(MAGIC) : len(MAGIC) + SALT_SIZE]))
    done = 0
    for number, chunk, last in _chunks(source, CHUNK_SIZE):
        target.write(aes.encrypt(_nonce(header, number, last), chunk, header))
        done += len(chunk)
        if progress:
            progress(done, total)


def _decrypt_chunks(source, target, header, password, total, progress):
    aes = AESGCM(_derive_key(password, header[len(MAGIC) : len(MAGIC) + SALT_SIZE]))
    done = len(header)
    for number, chunk, last in _chunks(source, CHUNK_SIZE + TAG_SIZE):
        try:
            target.write(aes.decrypt(_nonce(header, number, last), chunk, header))
        except InvalidTag:
            if number:  # The first chunk opened, so the password is right.
                raise CryptoError("The file is damaged or has been modified.") from None
            raise CryptoError("Wrong password, or the file has been modified.") from None
        done += len(chunk)
        if progress:
            progress(done, total)


def _decrypt_v1(data, password):
    body = SALT_SIZE + V1_NONCE_SIZE
    if len(data) < body + TAG_SIZE:
        raise CryptoError("This is not a file encrypted by this tool.")
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), data[:SALT_SIZE], V1_ITERATIONS)
    try:
        return AESGCM(key).decrypt(data[SALT_SIZE:body], data[body:], None)
    except InvalidTag:
        raise CryptoError(
            "Wrong password, or this is not an intact file encrypted by this tool."
        ) from None


def _process(filename, output, write, overwrite, delete_original):
    """Run write() into a temporary file and move it into place once complete."""
    if os.path.isdir(filename):
        raise CryptoError("That is a folder. Choose a single file.")
    if not os.path.exists(filename):
        raise CryptoError(f"'{filename}' was not found.")
    if not os.path.isfile(filename):
        raise CryptoError("Only regular files are supported.")
    if delete_original and os.path.islink(filename):
        # Deleting the link would leave the real file behind.
        raise CryptoError("That is a symbolic link. Choose the file it points to.")
    if os.path.isdir(output):
        raise CryptoError(f"A folder named '{output}' is in the way.")
    if os.path.lexists(output) and not overwrite:
        raise OutputExistsError(output)

    temporary = None
    try:
        with open(filename, "rb") as source:
            info = os.fstat(source.fileno())
            # mkstemp makes the file readable by its owner only.
            handle, temporary = tempfile.mkstemp(
                prefix=".aesgcm-", suffix=".tmp", dir=os.path.dirname(os.path.abspath(output))
            )
            with os.fdopen(handle, "wb") as target:
                write(source, target, info.st_size)
                target.flush()
                os.fsync(target.fileno())
        os.chmod(temporary, stat.S_IMODE(info.st_mode) & 0o777)
        os.replace(temporary, output)
        temporary = None
    except OSError as error:
        raise CryptoError(f"Could not process the file: {error.strerror or error}") from error
    finally:
        if temporary:
            os.unlink(temporary)

    if delete_original:
        try:
            os.remove(filename)
        except OSError as error:
            raise CryptoError(
                f"Saved '{output}', but could not delete '{filename}': {error.strerror or error}"
            ) from error
    return output
