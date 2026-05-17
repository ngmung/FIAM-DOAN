"""
Tự động bcrypt hóa các password plaintext còn sót trong bảng users.
Gọi một lần lúc app startup — idempotent, an toàn khi chạy nhiều lần.

Lý do tồn tại: fiam_schema_FULL.sql seed data có thể chứa plaintext passwords.
security_service.verify_password() có backward-compat cho plaintext (H3 known issue),
nhưng các user đó vẫn yếu hơn bcrypt cho đến khi được migrate.
"""
from services.db_service import get_db_connection
from services.security_service import hash_password, is_password_hashed


def migrate_all() -> int:
    """Bcrypt hóa tất cả password plaintext trong bảng users.

    Returns:
        Số user đã được migrate. 0 nếu tất cả đã là bcrypt hoặc không có gì làm.
    """
    conn = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT id, password FROM users WHERE password IS NOT NULL")
        rows = cur.fetchall() or []
        migrated = 0
        for row in rows:
            uid = int(row["id"])
            stored = str(row.get("password") or "").strip()
            if not stored or is_password_hashed(stored):
                continue
            try:
                new_hash = hash_password(stored)
                cur.execute(
                    "UPDATE users SET password = %s WHERE id = %s",
                    (new_hash, uid),
                )
                migrated += 1
            except Exception as e:
                # Nếu password quá ngắn (< 8 ký tự) hash_password raises ValueError.
                # Log và bỏ qua — không chặn startup.
                print(f"[password_migration] Skip uid={uid}: {e}", flush=True)
        if migrated:
            conn.commit()
        return migrated
    except Exception as e:
        print(f"[password_migration] DB error: {e}", flush=True)
        return 0
    finally:
        if conn:
            conn.close()
