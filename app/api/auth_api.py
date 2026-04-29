import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from flask import Flask, request, jsonify
from flask_cors import CORS
import uuid
from datetime import datetime, timedelta

from services.db_service import get_db_connection, get_env


app = Flask(__name__)
CORS(app)

STREAMLIT_URL = get_env("STREAMLIT_URL", "http://localhost:8502")


@app.route("/login", methods=["POST"])
def login():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "").strip()

    if not username or not password:
        return jsonify({
            "ok": False,
            "message": "Vui lòng nhập đầy đủ tài khoản và mật khẩu."
        }), 400

    conn = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT 
                u.id,
                u.username,
                u.password,
                u.full_name,
                u.email,
                u.initials,
                u.role,
                u.status,
                uc.company_id
            FROM users u
            LEFT JOIN user_companies uc ON u.id = uc.user_id
            WHERE u.username = %s OR u.email = %s
            LIMIT 1
        """, (username, username))

        user = cursor.fetchone()

        if not user:
            return jsonify({
                "ok": False,
                "message": "Tài khoản không tồn tại."
            }), 401

        if user["status"] != "active":
            return jsonify({
                "ok": False,
                "message": "Tài khoản chưa được kích hoạt hoặc đã bị khóa."
            }), 403

        # DEV VERSION: so sánh plain text
        # Sau này sẽ nâng cấp bcrypt
        if user["password"] != password:
            return jsonify({
                "ok": False,
                "message": "Mật khẩu không đúng."
            }), 401

        token = str(uuid.uuid4())
        expires_at = datetime.now() + timedelta(hours=8)

        cursor.execute("""
            INSERT INTO login_sessions
            (token, user_id, username, role, company_id, expires_at)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            token,
            user["id"],
            user["username"],
            user["role"],
            user["company_id"],
            expires_at,
        ))

        conn.commit()

        return jsonify({
            "ok": True,
            "redirect_url": f"{STREAMLIT_URL}?token={token}"
        })

    except Exception as e:
        return jsonify({
            "ok": False,
            "message": f"Lỗi server login: {type(e).__name__}: {e}"
        }), 500

    finally:
        if conn:
            conn.close()


@app.route("/logout", methods=["POST"])
def logout():
    token = request.form.get("token", "").strip()

    if not token:
        return jsonify({"ok": False, "message": "Thiếu token"}), 400

    conn = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM login_sessions WHERE token = %s", (token,))
        conn.commit()

        return jsonify({"ok": True})

    except Exception as e:
        return jsonify({
            "ok": False,
            "message": str(e)
        }), 500

    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    app.run(port=5000, debug=True)