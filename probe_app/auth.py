"""PBKDF2 password hashing for panel user accounts (stdlib only, Python 3.8+)."""

import hashlib
import hmac
import os

PBKDF2_ITERATIONS = 120000


def hash_password(password, iterations=PBKDF2_ITERATIONS):
    text = str(password or "")
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", text.encode("utf-8"), salt, int(iterations)).hex()
    return "pbkdf2_sha256$%d$%s$%s" % (int(iterations), salt.hex(), digest)


def verify_password(password, encoded):
    try:
        algorithm, rounds, salt_hex, expected = str(encoded).split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", str(password or "").encode("utf-8"), bytes.fromhex(salt_hex), int(rounds)).hex()
        return hmac.compare_digest(digest, expected)
    except (ValueError, TypeError):
        return False
