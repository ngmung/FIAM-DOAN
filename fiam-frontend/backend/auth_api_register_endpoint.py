# ===============================================
# AUTH API - REGISTER ENDPOINT (THÊM VÀO auth_api.py)
# ===============================================
# 
# HƯỚNG DẪN: Copy 3 đoạn code sau vào file `app/api/auth_api.py` của bạn
#
# ===============================================

# === ĐOẠN 1: THÊM IMPORT (đặt ở ĐẦU FILE, cùng chỗ với các import khác) ===

import bcrypt  # pip install bcrypt
import re

# === ĐOẠN 2: THÊM ENDPOINT /register (đặt CÙNG CHỖ với endpoint /login) ===

@app.route('/register', methods=['POST'])
def register():
    """
    Endpoint đăng ký user mới.
    
    Body JSON: {
        "ho_dem": "Nguyễn Văn",
        "ten": "An",
        "email": "an@example.com",
        "username": "anvn",
        "password": "Test1234"
    }
    
    Response: {
        "ok": true,
        "user": { ... },
        "token": "..."
    }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"ok": False, "message": "Dữ liệu không hợp lệ"}), 400
        
        # Lấy & strip các field
        ho_dem = (data.get('ho_dem') or '').strip()
        ten = (data.get('ten') or '').strip()
        email = (data.get('email') or '').strip().lower()
        username = (data.get('username') or '').strip()
        password = data.get('password') or ''
        
        # === VALIDATE ===
        if not all([ho_dem, ten, email, username, password]):
            return jsonify({"ok": False, "message": "Vui lòng điền đầy đủ thông tin"}), 400
        
        # Validate email format
        if not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email):
            return jsonify({"ok": False, "message": "Email không hợp lệ"}), 400
        
        # Validate username
        if len(username) < 4:
            return jsonify({"ok": False, "message": "Tên đăng nhập phải có ít nhất 4 ký tự"}), 400
        if not re.match(r'^[a-zA-Z0-9_]+$', username):
            return jsonify({"ok": False, "message": "Tên đăng nhập chỉ được chứa chữ, số, dấu _"}), 400
        
        # Validate password strength
        if len(password) < 8:
            return jsonify({"ok": False, "message": "Mật khẩu phải có ít nhất 8 ký tự"}), 400
        if not re.search(r'[A-Z]', password):
            return jsonify({"ok": False, "message": "Mật khẩu phải có chữ in hoa"}), 400
        if not re.search(r'[a-z]', password):
            return jsonify({"ok": False, "message": "Mật khẩu phải có chữ thường"}), 400
        if not re.search(r'[0-9]', password):
            return jsonify({"ok": False, "message": "Mật khẩu phải có số"}), 400
        
        # === KIỂM TRA TRÙNG ===
        from services.db_service import get_connection
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        
        # Check email tồn tại
        cursor.execute("SELECT id FROM users WHERE email = %s", (email,))
        if cursor.fetchone():
            cursor.close()
            conn.close()
            return jsonify({"ok": False, "message": "Email đã được đăng ký"}), 409
        
        # Check username tồn tại
        cursor.execute("SELECT id FROM users WHERE username = %s", (username,))
        if cursor.fetchone():
            cursor.close()
            conn.close()
            return jsonify({"ok": False, "message": "Tên đăng nhập đã tồn tại"}), 409
        
        # === HASH PASSWORD ===
        password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
        
        # === INSERT vào DB ===
        full_name = f"{ho_dem} {ten}"
        # Tạo initials từ tên (vd: "An" → "A", "Nguyễn Văn An" → "NA")
        name_parts = full_name.split()
        if len(name_parts) >= 2:
            initials = (name_parts[0][0] + name_parts[-1][0]).upper()
        else:
            initials = name_parts[0][0].upper() if name_parts else 'U'
        
        # ⚠️ CHỈNH SQL CHO KHỚP VỚI SCHEMA THẬT CỦA BẠN
        # Nếu bảng users của bạn có cột khác, sửa lại các tên cột bên dưới
        cursor.execute("""
            INSERT INTO users (ho_dem, ten, email, username, password_hash, role, status, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
        """, (ho_dem, ten, email, username, password_hash, 'admin', 'active'))
        
        conn.commit()
        new_user_id = cursor.lastrowid
        
        # === TẠO TOKEN & SESSION (giống logic /login) ===
        import uuid
        token = str(uuid.uuid4())
        login_sessions[token] = {
            "user_id": new_user_id,
            "username": username,
            "role": "admin",
            "created_at": str(datetime.now())  # cần import datetime ở đầu file
        }
        
        cursor.close()
        conn.close()
        
        return jsonify({
            "ok": True,
            "message": "Đăng ký thành công",
            "token": token,
            "user": {
                "id": new_user_id,
                "username": username,
                "name": full_name,
                "initials": initials,
                "email": email,
                "role": "admin",
                "roleLabel": "Admin công ty",
                "company": None,
            }
        })
        
    except Exception as e:
        # Log error để debug
        print(f"[REGISTER ERROR] {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"ok": False, "message": f"Lỗi server: {str(e)}"}), 500


# === ĐOẠN 3: THÊM ENDPOINT /google-login (cho Google OAuth) ===

@app.route('/google-login', methods=['POST'])
def google_login():
    """
    Endpoint đăng nhập/đăng ký bằng Google OAuth.
    
    Body JSON: {
        "email": "an@gmail.com",
        "name": "Nguyễn Văn An",
        "picture": "https://..."
    }
    """
    try:
        data = request.get_json()
        email = (data.get('email') or '').strip().lower()
        name = (data.get('name') or '').strip()
        picture = data.get('picture', '')
        
        if not email or not name:
            return jsonify({"ok": False, "message": "Thiếu thông tin Google"}), 400
        
        from services.db_service import get_connection
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        
        # Check user đã tồn tại chưa (theo email)
        cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()
        
        if not user:
            # Tự động tạo user mới với Google
            name_parts = name.split()
            if len(name_parts) >= 2:
                ten = name_parts[-1]
                ho_dem = ' '.join(name_parts[:-1])
                initials = (name_parts[0][0] + name_parts[-1][0]).upper()
            else:
                ten = name
                ho_dem = ''
                initials = name[0].upper()
            
            # Generate username từ email
            username = email.split('@')[0]
            # Đảm bảo username unique
            base_username = username
            counter = 1
            while True:
                cursor.execute("SELECT id FROM users WHERE username = %s", (username,))
                if not cursor.fetchone():
                    break
                username = f"{base_username}{counter}"
                counter += 1
            
            # Random password (user không cần biết, sẽ luôn login bằng Google)
            import secrets
            random_pass = secrets.token_urlsafe(16)
            password_hash = bcrypt.hashpw(random_pass.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            
            cursor.execute("""
                INSERT INTO users (ho_dem, ten, email, username, password_hash, role, status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
            """, (ho_dem, ten, email, username, password_hash, 'admin', 'active'))
            
            conn.commit()
            user_id = cursor.lastrowid
            user = {
                'id': user_id,
                'username': username,
                'email': email,
                'role': 'admin',
                'ho_dem': ho_dem,
                'ten': ten,
            }
        
        # Tạo token
        import uuid
        token = str(uuid.uuid4())
        login_sessions[token] = {
            "user_id": user['id'],
            "username": user['username'],
            "role": user.get('role', 'admin'),
            "created_at": str(datetime.now())
        }
        
        full_name = f"{user.get('ho_dem','')} {user.get('ten','')}".strip() or name
        name_parts = full_name.split()
        if len(name_parts) >= 2:
            initials = (name_parts[0][0] + name_parts[-1][0]).upper()
        else:
            initials = full_name[0].upper() if full_name else 'U'
        
        cursor.close()
        conn.close()
        
        return jsonify({
            "ok": True,
            "token": token,
            "user": {
                "id": user['id'],
                "username": user['username'],
                "name": full_name,
                "initials": initials,
                "email": user['email'],
                "role": user.get('role', 'admin'),
                "roleLabel": "Admin công ty",
                "picture": picture,
            }
        })
        
    except Exception as e:
        print(f"[GOOGLE LOGIN ERROR] {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"ok": False, "message": f"Lỗi server: {str(e)}"}), 500