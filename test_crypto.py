import hashlib
import os
import stat
import tempfile
import unittest
from unittest import mock

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import crypto
from crypto import CHUNK_SIZE, HEADER_SIZE, TAG_SIZE, CryptoError, decrypt_file, encrypt_file


class CryptoTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.plain = os.path.join(self.folder, "report.pdf")
        self.enc = self.plain + ".enc"

    def write(self, path, data):
        with open(path, "wb") as f:
            f.write(data)

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def files(self):
        return sorted(os.listdir(self.folder))

    def test_round_trip_around_chunk_boundaries(self):
        for size in (0, 1, CHUNK_SIZE - 1, CHUNK_SIZE, CHUNK_SIZE + 1, 2 * CHUNK_SIZE):
            with self.subTest(size=size):
                data = os.urandom(size)
                self.write(self.plain, data)
                self.assertEqual(encrypt_file(self.plain, "pässword"), self.enc)
                self.assertEqual(self.files(), ["report.pdf.enc"])
                self.assertEqual(decrypt_file(self.enc, "pässword"), self.plain)
                self.assertEqual(self.files(), ["report.pdf"])
                self.assertEqual(self.read(self.plain), data)

    def test_same_input_encrypts_differently(self):
        self.write(self.plain, b"data")
        encrypt_file(self.plain, "pw", delete_original=False)
        first = self.read(self.enc)
        encrypt_file(self.plain, "pw", overwrite=True)
        self.assertNotEqual(first, self.read(self.enc))

    def test_decrypts_version_1_files(self):
        salt, nonce = os.urandom(16), os.urandom(12)
        key = hashlib.pbkdf2_hmac("sha256", b"pw", salt, 100000)
        self.write(self.enc, salt + nonce + AESGCM(key).encrypt(nonce, b"old data", None))
        with self.assertRaises(CryptoError):
            decrypt_file(self.enc, "wrong")
        self.assertEqual(self.files(), ["report.pdf.enc"])
        decrypt_file(self.enc, "pw")
        self.assertEqual(self.read(self.plain), b"old data")

    def test_wrong_password_changes_nothing(self):
        self.write(self.plain, b"data")
        encrypt_file(self.plain, "pw")
        before = self.read(self.enc)
        with self.assertRaisesRegex(CryptoError, "Wrong password"):
            decrypt_file(self.enc, "nope")
        self.assertEqual(self.files(), ["report.pdf.enc"])
        self.assertEqual(self.read(self.enc), before)

    def test_tampering_is_detected(self):
        self.write(self.plain, os.urandom(2 * CHUNK_SIZE + 10))
        encrypt_file(self.plain, "pw")
        good = self.read(self.enc)
        size = CHUNK_SIZE + TAG_SIZE
        header, body = good[:HEADER_SIZE], good[HEADER_SIZE:]
        a, b, c = body[:size], body[size : 2 * size], body[2 * size :]

        def flip(position):
            return good[:position] + bytes([good[position] ^ 1]) + good[position + 1 :]

        cases = {
            "version": flip(7),
            "salt": flip(8),
            "nonce prefix": flip(HEADER_SIZE - 1),
            "later chunk": flip(HEADER_SIZE + size + 5),
            "final tag": flip(len(good) - 1),
            "last chunk removed": header + a + b,
            "chunks swapped": header + b + a + c,
            "chunk removed": header + a + c,
            "data appended": good + b"x",
            "header only": header,
            "cut header": good[:20],
            "empty": b"",
        }
        for name, data in cases.items():
            with self.subTest(name):
                self.write(self.enc, data)
                with self.assertRaises(CryptoError):
                    decrypt_file(self.enc, "pw")
                self.assertEqual(self.files(), ["report.pdf.enc"])

    def test_existing_output_is_kept_unless_overwrite(self):
        self.write(self.plain, b"new")
        self.write(self.enc, b"precious")
        with self.assertRaises(crypto.OutputExistsError):
            encrypt_file(self.plain, "pw")
        self.assertEqual(self.read(self.enc), b"precious")
        self.assertEqual(self.read(self.plain), b"new")

    def test_name_without_enc_extension_is_not_cut(self):
        self.write(self.plain, b"data")
        encrypt_file(self.plain, "pw")
        renamed = os.path.join(self.folder, "renamed.bin")
        os.rename(self.enc, renamed)
        self.assertEqual(decrypt_file(renamed, "pw"), renamed + ".decrypted")

    def test_failed_or_cancelled_write_leaves_original_only(self):
        self.write(self.plain, b"data")

        def cancel(done, total):
            raise crypto.Cancelled

        with self.assertRaises(crypto.Cancelled):
            encrypt_file(self.plain, "pw", progress=cancel)
        with mock.patch("crypto.os.fsync", side_effect=OSError(28, "No space left on device")):
            with self.assertRaisesRegex(CryptoError, "No space left"):
                encrypt_file(self.plain, "pw")
        self.assertEqual(self.files(), ["report.pdf"])
        self.assertEqual(self.read(self.plain), b"data")

    def test_recognises_encrypted_files(self):
        self.write(self.plain, b"data")
        self.assertFalse(crypto.looks_encrypted(self.plain))
        encrypt_file(self.plain, "pw")
        self.assertTrue(crypto.looks_encrypted(self.enc))
        os.rename(self.enc, self.plain)
        self.assertTrue(crypto.looks_encrypted(self.plain))

    def test_encrypting_twice_needs_decrypting_twice(self):
        self.write(self.plain, b"data")
        twice = encrypt_file(encrypt_file(self.plain, "one"), "two")
        self.assertEqual(decrypt_file(decrypt_file(twice, "two"), "one"), self.plain)
        self.assertEqual(self.read(self.plain), b"data")

    def test_bad_inputs(self):
        self.write(self.plain, b"data")
        for path, password in (
            (self.plain, ""),
            (self.folder, "pw"),
            (os.path.join(self.folder, "missing"), "pw"),
        ):
            with self.subTest(path=path), self.assertRaises(CryptoError):
                encrypt_file(path, password)
        self.assertEqual(self.files(), ["report.pdf"])

    @unittest.skipIf(os.name == "nt", "POSIX only")
    def test_permissions_survive_and_links_are_refused(self):
        self.write(self.plain, b"data")
        os.chmod(self.plain, 0o600)
        encrypt_file(self.plain, "pw")
        decrypt_file(self.enc, "pw")
        self.assertEqual(stat.S_IMODE(os.stat(self.plain).st_mode), 0o600)

        link = os.path.join(self.folder, "link")
        os.symlink(self.plain, link)
        with self.assertRaisesRegex(CryptoError, "symbolic link"):
            encrypt_file(link, "pw")


if __name__ == "__main__":
    unittest.main()
