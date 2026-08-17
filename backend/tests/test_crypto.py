from app.crypto import encrypt_field, decrypt_field

def test_encrypt_decrypt_roundtrip():
    plaintext = "Acme Foundation, EIN 12-3456789"
    ciphertext = encrypt_field(plaintext)
    assert ciphertext != plaintext.encode()
    assert decrypt_field(ciphertext) == plaintext
