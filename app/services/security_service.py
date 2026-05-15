import bcrypt


def is_password_hashed(value: str | None) -> bool:
    s = str(value or "").strip()
    return s.startswith("$2a$") or s.startswith("$2b$") or s.startswith("$2y$")


def hash_password(plain_password: str) -> str:
    pwd = str(plain_password or "")
    if len(pwd) < 8:
        raise ValueError("Password must be at least 8 characters")
    return bcrypt.hashpw(pwd.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, stored_password: str | None) -> bool:
    pwd = str(plain_password or "")
    stored = str(stored_password or "").strip()
    if not stored:
        return False

    # Backward compatibility: legacy rows may still be plaintext.
    if not is_password_hashed(stored):
        return stored == pwd

    try:
        return bcrypt.checkpw(pwd.encode("utf-8"), stored.encode("utf-8"))
    except Exception:
        return False

