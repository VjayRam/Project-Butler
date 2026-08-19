from app.crypto import encrypt_field, decrypt_field, hash_field

def test_encrypt_decrypt_roundtrip():
    plaintext = "Acme Foundation, EIN 12-3456789"
    ciphertext = encrypt_field(plaintext)
    assert ciphertext != plaintext.encode()
    assert decrypt_field(ciphertext) == plaintext

def test_hash_field_is_deterministic_and_one_way():
    digest_a = hash_field("12-3456789")
    digest_b = hash_field("12-3456789")
    digest_other = hash_field("98-7654321")
    assert digest_a == digest_b  # deterministic: same input, same digest
    assert digest_a != digest_other
    assert digest_a != b"12-3456789"
    assert len(digest_a) == 32  # SHA-256 digest length; no way to recover the plaintext
