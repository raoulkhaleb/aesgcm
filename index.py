"""Command-line interface. For the graphical one, run gui.py."""

import getpass
import sys

from crypto import CryptoError, OutputExistsError, decrypt_file, encrypt_file, looks_encrypted


def main():
    action = input("Encrypt or Decrypt? (e/d): ").strip().lower()
    if action not in ("e", "d"):
        print("Invalid action")
        return 1

    filename = input("File (.ext): ").strip()
    if action == "e" and looks_encrypted(filename):
        answer = input("This file is already encrypted. Encrypt it again? (y/N): ")
        if answer.strip().lower() != "y":
            print("Nothing was changed.")
            return 1

    password = getpass.getpass("Password: ")
    if action == "e" and getpass.getpass("Confirm password: ") != password:
        print("\nThe passwords do not match. Nothing was changed.")
        return 1

    process = encrypt_file if action == "e" else decrypt_file
    try:
        try:
            output = process(filename, password)
        except OutputExistsError as error:
            if input(f"\n{error} Replace it? (y/N): ").strip().lower() != "y":
                print("Nothing was changed.")
                return 1
            output = process(filename, password, overwrite=True)
    except CryptoError as error:
        print(f"\n{'Encryption' if action == 'e' else 'Decryption'} failed: {error}")
        return 1

    print(f"\nFile {'encrypted' if action == 'e' else 'decrypted'} successfully!")
    print(f"File saved as '{output}'")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nCancelled.")
        sys.exit(1)
