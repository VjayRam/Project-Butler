import base64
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
