# DEPRECATED — config bị đóng băng lúc import, không nhận được thay đổi .env khi runtime.
# Dùng app/email_service.py (đọc config mỗi lần gọi) cho code mới.
# File này chỉ còn để tương thích ngược cho Streamlit pages (app/pages/).
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from services.db_service import get_env


SMTP_HOST = str(get_env("SMTP_HOST", "")).strip()
SMTP_PORT = int(get_env("SMTP_PORT", "587"))
SMTP_USER = str(get_env("SMTP_USER", "")).strip()
SMTP_PASSWORD = str(get_env("SMTP_PASSWORD", "")).strip()
SMTP_FROM_NAME = str(get_env("SMTP_FROM_NAME", "FIAM")).strip()
APP_URL = str(get_env("APP_URL", "http://localhost:5173/login")).strip()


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


def send_company_rejected_email(
    to_email,
    full_name="",
    company_name="FIAM",
    rejected_reason="",
):
    subject = "Yêu cầu đăng ký doanh nghiệp FIAM chưa được duyệt"
    reason_html = (
        f"<p><b>Lý do:</b> {rejected_reason}</p>" if str(rejected_reason or "").strip() else ""
    )
    html_body = f"""
    <h2>Xin chào {full_name or to_email},</h2>
    <p>Yêu cầu đăng ký doanh nghiệp <b>{company_name}</b> hiện chưa được duyệt.</p>
    {reason_html}
    <p>Bạn có thể cập nhật hồ sơ và đăng ký lại trên FIAM.</p>
    """
    return send_html_email(to_email, subject, html_body)