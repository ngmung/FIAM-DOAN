from app.services.security_service import hash_password, is_password_hashed, verify_password


def test_password_hash_and_verify_roundtrip():
    hashed = hash_password("VeryStrongPass123!")
    assert is_password_hashed(hashed)
    assert verify_password("VeryStrongPass123!", hashed)
    assert not verify_password("wrong", hashed)


def test_legacy_plaintext_still_verifies():
    assert verify_password("legacy123", "legacy123")
