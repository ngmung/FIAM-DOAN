from services.db_service import get_db_connection
from services.security_service import hash_password, is_password_hashed


def main() -> None:
    conn = get_db_connection()
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT id, password FROM users")
        rows = cursor.fetchall() or []
        migrated = 0
        skipped = 0
        for row in rows:
            uid = int(row["id"])
            old = str(row.get("password") or "")
            if not old or is_password_hashed(old):
                skipped += 1
                continue
            new_hash = hash_password(old)
            cursor.execute("UPDATE users SET password = %s WHERE id = %s", (new_hash, uid))
            migrated += 1
        conn.commit()
        print(f"Legacy password migration done. migrated={migrated}, skipped={skipped}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
