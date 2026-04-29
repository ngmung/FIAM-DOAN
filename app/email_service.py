import os
import smtplib
import secrets
from pathlib import Path
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart


def load_env():
    env_path = Path(__file__).resolve().parent.parent / ".env"
    env = {}

    if not env_path.exists():
        print(f"Không tìm thấy file .env tại: {env_path}")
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


def generate_invite_token():
    return secrets.token_urlsafe(32)


def send_html_email(to_email, subject, html_body, email_type="general"):
    if not SMTP_USER or not SMTP_PASSWORD:
        print("SMTP_USER hoặc SMTP_PASSWORD chưa được cấu hình")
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

        print(f"EMAIL SENT | type={email_type} | to={to_email}")
        return True

    except Exception as e:
        print(f"EMAIL FAILED | type={email_type} | to={to_email} | error={type(e).__name__}: {e}")
        return False


def base_template(title, content, button_text=None, button_url=None):
    button_html = ""
    if button_text and button_url:
        button_html = f"""
        <p style="text-align:center;margin:28px 0;">
          <a href="{button_url}"
             style="background:#0bbf8a;color:white;text-decoration:none;
                    padding:12px 28px;border-radius:8px;font-weight:bold;">
            {button_text}
          </a>
        </p>
        """

    return f"""
    <div style="font-family:Arial,sans-serif;background:#f2fbf7;padding:32px;">
      <div style="max-width:640px;margin:auto;background:white;border-radius:14px;
                  overflow:hidden;border:1px solid #d4ece4;">
        <div style="background:linear-gradient(135deg,#078a63,#0bbf8a);
                    padding:28px;text-align:center;color:white;">
          <h1 style="margin:0;">FIAM</h1>
          <p style="margin:6px 0 0;">Financial Risk Intelligence Platform</p>
        </div>

        <div style="padding:32px;">
          <h2 style="color:#0a1f14;">{title}</h2>
          <div style="font-size:14px;color:#334155;line-height:1.7;">
            {content}
          </div>
          {button_html}
        </div>

        <div style="background:#f8fafc;padding:18px 32px;
                    font-size:12px;color:#64748b;text-align:center;">
          Email này được gửi tự động từ FIAM. Vui lòng không trả lời email này.
        </div>
      </div>
    </div>
    """


def send_company_approved_email(to_email, full_name="", company_name="FIAM"):
    subject = "FIAM — Tài khoản doanh nghiệp đã được kích hoạt"

    content = f"""
    <p>Xin chào <b>{full_name or to_email}</b>,</p>
    <p>Yêu cầu đăng ký doanh nghiệp <b>{company_name}</b> đã được phê duyệt.</p>
    <p>Bạn có thể đăng nhập bằng username/email và mật khẩu đã đăng ký.</p>
    """

    html_body = base_template(
        title="✅ Tài khoản FIAM đã được kích hoạt",
        content=content,
        button_text="Đăng nhập FIAM",
        button_url=APP_URL,
    )

    return send_html_email(
        to_email=to_email,
        subject=subject,
        html_body=html_body,
        email_type="company_approved",
    )


def send_company_rejected_email(to_email, full_name="", company_name="FIAM", reason=""):
    subject = "FIAM — Yêu cầu đăng ký doanh nghiệp bị từ chối"

    content = f"""
    <p>Xin chào <b>{full_name or to_email}</b>,</p>
    <p>Yêu cầu đăng ký doanh nghiệp <b>{company_name}</b> chưa được phê duyệt.</p>
    <p><b>Lý do:</b> {reason or "Thông tin đăng ký chưa hợp lệ."}</p>
    <p>Bạn có thể kiểm tra lại thông tin và đăng ký lại.</p>
    """

    html_body = base_template(
        title="❌ Yêu cầu đăng ký chưa được phê duyệt",
        content=content,
        button_text="Quay lại FIAM",
        button_url=APP_URL,
    )

    return send_html_email(
        to_email=to_email,
        subject=subject,
        html_body=html_body,
        email_type="company_rejected",
    )


def send_invite_email(to_email, invite_token, full_name="", company_name="FIAM"):
    invite_link = f"{APP_URL}?invite_token={invite_token}"

    subject = f"FIAM — Lời mời tham gia {company_name}"

    content = f"""
    <p>Xin chào <b>{full_name or to_email}</b>,</p>
    <p>Bạn được mời tham gia <b>{company_name}</b> trên hệ thống FIAM.</p>
    <p>Vui lòng bấm nút bên dưới để kích hoạt tài khoản và đặt mật khẩu.</p>
    """

    html_body = base_template(
        title="📩 Lời mời tham gia FIAM",
        content=content,
        button_text="Kích hoạt tài khoản",
        button_url=invite_link,
    )

    return send_html_email(
        to_email=to_email,
        subject=subject,
        html_body=html_body,
        email_type="invite_user",
    )