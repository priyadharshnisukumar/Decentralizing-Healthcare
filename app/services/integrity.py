"""SHA-256 integrity checking.

SHA-256 is a hash (a fingerprint), NOT encryption. It lets us detect that a file
changed after upload. Encryption (see file_storage.py) is a separate protection.
"""
import hashlib
import hmac

from . import file_storage


class IntegrityFailure(Exception):
    """The stored file no longer matches what was uploaded."""


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def hashes_match(expected, actual):
    return hmac.compare_digest(expected.lower(), actual.lower())


def load_verified_document(record):
    """Decrypt a record's file and verify its SHA-256. Returns the plaintext bytes.

    Raises file_storage.DocumentMissing if the file is gone, and IntegrityFailure if
    the encrypted file was altered or the decrypted bytes do not match the stored hash.
    """
    try:
        data = file_storage.read_decrypted(record.stored_filename)
    except file_storage.DocumentCorrupt:
        raise IntegrityFailure("encrypted file failed authentication")
    if not hashes_match(record.sha256_hash, sha256_hex(data)):
        raise IntegrityFailure("sha-256 hash mismatch")
    return data
