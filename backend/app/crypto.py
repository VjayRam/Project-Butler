import base64
import hashlib
import hmac
from cryptography.fernet import Fernet
from app.config import get_settings

def _fernet() -> Fernet:
    key = get_settings().encryption_key.encode()
    key32 = base64.urlsafe_b64encode(key.ljust(32, b"0")[:32])
    return Fernet(key32)

def encrypt_field(plaintext: str) -> bytes:
    return _fernet().encrypt(plaintext.encode())

def decrypt_field(ciphertext: bytes) -> str:
    return _fernet().decrypt(ciphertext).decode()

def hash_field(plaintext: str) -> bytes:
    """One-way HMAC-SHA256 digest, keyed with the app's encryption key.

    Unlike encrypt_field/decrypt_field, this has no inverse: the plaintext
    can never be recovered from the stored value. Keyed (not plain SHA256)
    so the digest can't be brute-forced against small identifier spaces
    (e.g. an EIN is only ~9 digits) without also knowing the key.
    """
    key = get_settings().encryption_key.encode()
    return hmac.new(key, plaintext.encode(), hashlib.sha256).digest()
