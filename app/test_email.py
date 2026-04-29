"""
test_email.py — Script test gửi email qua Gmail SMTP
Chạy: python test_email.py
"""
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path

# ── Đọc file .env thủ công (không cần cài thư viện) ──
def load_env():
    env_path = Path(__file__).parent / ".env"
    if not env_path.exists():
        print("❌ Không tìm thấy file .env!")
        print(f"   Hãy tạo file: {env_path}")
        return {}
    
    env = {}
    with open(env_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if '=' in line:
                key, value = line.split('=', 1)
                env[key.strip()] = value.strip()
    return env


def test_send():
    env = load_env()
    if not env:
        return

    SMTP_HOST = env.get('SMTP_HOST', 'smtp.gmail.com')
    SMTP_PORT = int(env.get('SMTP_PORT', 587))
    SMTP_USER = env.get('SMTP_USER', '')
    SMTP_PASS = env.get('SMTP_PASSWORD', '')
    FROM_NAME = env.get('SMTP_FROM_NAME', 'FIAM System')

    # ── Kiểm tra config ──
    print("═" * 60)
    print("📧 TEST GỬI EMAIL QUA GMAIL SMTP")
    print("═" * 60)
    print(f"SMTP Host    : {SMTP_HOST}")
    print(f"SMTP Port    : {SMTP_PORT}")
    print(f"SMTP User    : {SMTP_USER}")
    print(f"SMTP Pass    : {'*' * len(SMTP_PASS) if SMTP_PASS else '(trống)'}")
    print(f"From Name    : {FROM_NAME}")
    print("═" * 60)

    if not SMTP_USER or not SMTP_PASS:
        print("❌ Thiếu SMTP_USER hoặc SMTP_PASSWORD trong file .env!")
        return

    # ── Nhập email người nhận ──
    to_email = input("\n📨 Nhập email người nhận (để test): ").strip()
    if not to_email:
        print("❌ Bỏ trống email nhận!")
        return

    # ── Tạo email ──
    msg = MIMEMultipart('alternative')
    msg['Subject'] = '🎉 FIAM Test Email - Gửi thành công!'
    msg['From'] = f"{FROM_NAME} <{SMTP_USER}>"
    msg['To'] = to_email

    html = f"""
    <!DOCTYPE html>
    <html>
    <body style="font-family: 'Be Vietnam Pro', Arial, sans-serif; background: #f2fbf7; padding: 40px 20px;">
        <div style="max-width: 600px; margin: 0 auto; background: white; border-radius: 16px; overflow: hidden; box-shadow: 0 4px 20px rgba(11,191,138,.15);">
            <div style="background: linear-gradient(135deg, #078a63, #0bbf8a); padding: 32px; text-align: center;">
                <div style="font-size: 32px; font-weight: 800; color: white; letter-spacing: 2px;">FIAM</div>
                <div style="font-size: 13px; color: rgba(255,255,255,.9); margin-top: 4px; letter-spacing: 1px;">RISK INTELLIGENCE PLATFORM</div>
            </div>
            <div style="padding: 40px 32px;">
                <h2 style="color: #0a1f14; margin: 0 0 16px; font-size: 22px;">
                    ✅ Email thử nghiệm thành công!
                </h2>
                <p style="color: #4d6b5e; font-size: 14px; line-height: 1.6;">
                    Xin chào,<br><br>
                    Đây là email thử nghiệm từ hệ thống FIAM. 
                    Nếu bạn nhận được email này, nghĩa là cấu hình SMTP đã hoạt động chính xác!
                </p>
                <div style="background: #e6f9f3; border-left: 4px solid #0bbf8a; border-radius: 8px; padding: 16px 20px; margin: 20px 0; font-size: 13px; color: #078a63;">
                    🎯 <b>Tiếp theo:</b> Bạn có thể dùng chức năng "Mời nhân viên" để gửi lời mời tham gia hệ thống.
                </div>
                <div style="text-align: center; margin-top: 30px;">
                    <a href="http://localhost:8501" style="display: inline-block; background: linear-gradient(135deg, #078a63, #0bbf8a); color: white; text-decoration: none; padding: 12px 32px; border-radius: 8px; font-weight: 700; font-size: 14px;">
                        Truy cập FIAM
                    </a>
                </div>
            </div>
            <div style="background: #f2fbf7; padding: 20px 32px; border-top: 1px solid #d4ece4; text-align: center; font-size: 11px; color: #8bbfaa;">
                © 2026 FIAM — Financial Analytics Platform<br>
                Email này được gửi tự động, vui lòng không trả lời.
            </div>
        </div>
    </body>
    </html>
    """

    msg.attach(MIMEText(html, 'html', 'utf-8'))

    # ── Gửi ──
    try:
        print(f"\n🔄 Đang kết nối đến {SMTP_HOST}:{SMTP_PORT}...")
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            print("🔐 Đang đăng nhập SMTP...")
            server.login(SMTP_USER, SMTP_PASS)
            print(f"📤 Đang gửi email đến {to_email}...")
            server.send_message(msg)
            print("\n" + "═" * 60)
            print(f"✅ THÀNH CÔNG! Email đã gửi đến: {to_email}")
            print("═" * 60)
            print("\n💡 Kiểm tra Inbox (hoặc Spam) của email nhận.")
    except smtplib.SMTPAuthenticationError as e:
        print("\n❌ LỖI XÁC THỰC!")
        print(f"   {e}")
        print("\n🔧 Cách sửa:")
        print("   1. Kiểm tra lại SMTP_USER (đúng Gmail không?)")
        print("   2. Kiểm tra lại SMTP_PASSWORD (là App Password 16 ký tự, không phải mật khẩu Gmail)")
        print("   3. Đảm bảo đã bật Xác minh 2 bước trên tài khoản Gmail")
    except Exception as e:
        print(f"\n❌ LỖI: {type(e).__name__}: {e}")


if __name__ == "__main__":
    test_send()