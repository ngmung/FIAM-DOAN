import os
import smtplib
import secrets
from pathlib import Path
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart


def load_env():
    # FIX: load từ app/.env
    env_path = Path(__file__).resolve().parent.parent / ".env"
    env = {}

    if not env_path.exists():
        print("Không tìm thấy file .env")
        return env

    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()

    return env


ENV = load_env()

SMTP_HOST = ENV.get("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(ENV.get("SMTP_PORT", 587))
SMTP_USER = ENV.get("SMTP_USER", "")
SMTP_PASSWORD = ENV.get("SMTP_PASSWORD", "")
SMTP_FROM_NAME = ENV.get("SMTP_FROM_NAME", "FIAM")
APP_URL = ENV.get("APP_URL", "http://localhost:8501")


def send_html_email(to_email, subject, html_body):
    if not SMTP_USER or not SMTP_PASSWORD:
        print("SMTP chưa cấu hình")
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{SMTP_FROM_NAME} <{SMTP_USER}>"
    msg["To"] = to_email

    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
        print("Gửi email thành công:", to_email)
        return True
    except Exception as e:
        print("Lỗi gửi email:", e)
        return False


def send_company_approved_email(to_email, full_name="", company_name="FIAM"):
    login_link = APP_URL

    subject = "Tài khoản FIAM của bạn đã được kích hoạt"

    html_body = f"""
    <h2>Xin chào {full_name or to_email},</h2>
    <p>Yêu cầu đăng ký doanh nghiệp <b>{company_name}</b> đã được duyệt.</p>
    <p>Bạn có thể đăng nhập ngay tại:</p>
    <a href="{login_link}">Đăng nhập FIAM</a>
    """

    return send_html_email(to_email, subject, html_body)