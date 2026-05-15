"""
SMTP email service — reads config at call time (never frozen at import),
supports Gmail App Password, STARTTLS (port 587) and SSL (port 465),
15-second timeout, and detailed diagnostic logging.
"""
import smtplib
import secrets
import ssl
import traceback
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from services.db_service import get_env


# ── Config helpers (read fresh on every call) ──────────────────────────────────

def _smtp_cfg() -> dict:
    """
    Read SMTP settings from env at call time so hot-reloading .env works and
    module-level import-time freezing is never an issue.
    """
    host      = str(get_env("SMTP_HOST", "")).strip()
    port_raw  = str(get_env("SMTP_PORT", "587")).strip()
    port      = int(port_raw) if port_raw.isdigit() else 587
    user      = str(get_env("SMTP_USER", "")).strip()
    password  = str(get_env("SMTP_PASSWORD", "")).strip()
    ssl_raw   = str(get_env("SMTP_SSL", "false")).strip().lower()
    # Force SSL when port is 465 even if SMTP_SSL not explicitly set
    use_ssl   = ssl_raw in ("1", "true", "yes") or port == 465
    from_name = str(get_env("SMTP_FROM_NAME", "FIAM")).strip()
    # MAIL_FROM lets you set a display From address separate from the login user
    mail_from = str(get_env("MAIL_FROM", "")).strip() or user
    return {
        "host":      host,
        "port":      port,
        "user":      user,
        "password":  password,
        "use_ssl":   use_ssl,
        "from_name": from_name,
        "mail_from": mail_from,
    }


def _frontend_url() -> str:
    """Support FRONTEND_URL (preferred) with FRONTEND_PUBLIC_URL as legacy alias."""
    v = (
        str(get_env("FRONTEND_URL", "")).strip()
        or str(get_env("FRONTEND_PUBLIC_URL", "")).strip()
    )
    return v.rstrip("/") if v else "http://localhost:5173"


def _app_login_url() -> str:
    return str(get_env("APP_URL", "http://localhost:5173/login")).strip()


# ── Public token / URL helpers ─────────────────────────────────────────────────

def generate_invite_token() -> str:
    return secrets.token_urlsafe(32)


def build_invite_activation_url(token: str) -> str:
    """Build the /accept-invite?token= link embedded in the invitation email."""
    base = _frontend_url()
    return f"{base}/accept-invite?token={token}"


# ── Diagnostic ─────────────────────────────────────────────────────────────────

ROLE_LABEL_VI = {
    "SuperAdmin":   "Quản trị hệ thống",
    "CompanyAdmin": "Admin công ty",
    "Accountant":   "Kế toán",
    "Manager":      "Quản lý",
}


def smtp_config_status() -> dict:
    """
    Return a status dict describing current SMTP configuration.
    Call from a /api/debug/smtp endpoint or a startup diagnostic.
    Does NOT send any email.
    """
    cfg = _smtp_cfg()
    issues = []
    if not cfg["host"]:
        issues.append("SMTP_HOST chưa được đặt trong .env")
    if not cfg["user"]:
        issues.append("SMTP_USER chưa được đặt trong .env")
    if not cfg["password"]:
        issues.append("SMTP_PASSWORD chưa được đặt trong .env")
    fe = _frontend_url()
    if "localhost" in fe:
        issues.append(
            f"FRONTEND_URL={fe!r} — link kích hoạt trong email sẽ không mở được "
            "khi gửi ra ngoài mạng nội bộ. Đặt IP máy chủ hoặc domain thực."
        )
    return {
        "host":         cfg["host"] or "(chưa set)",
        "port":         cfg["port"],
        "user":         cfg["user"] or "(chưa set)",
        "use_ssl":      cfg["use_ssl"],
        "mail_from":    cfg["mail_from"] or "(chưa set)",
        "frontend_url": fe,
        "ready":        len(issues) == 0,
        "issues":       issues,
    }


# ── Error classifier ───────────────────────────────────────────────────────────

def _classify_smtp_error(exc: Exception) -> str:
    msg      = str(exc).lower()
    exc_type = type(exc).__name__

    if any(k in msg for k in ("535", "534", "530", "authentication", "invalid credentials", "username and password")):
        return (
            "Xác thực SMTP thất bại (sai user/password). "
            "Với Gmail: phải dùng App Password (16 ký tự), không dùng mật khẩu thông thường. "
            "Bật 2FA → Google Account → Security → App passwords → Other → đặt tên → Copy."
        )
    if any(k in msg for k in ("connection refused", "connect", "timed out", "network", "nodename", "getaddrinfo")):
        return (
            f"Không kết nối được SMTP server [{exc_type}]. "
            "Kiểm tra: SMTP_HOST đúng chưa? Docker có block outbound port không? "
            "Thử ping smtp.gmail.com từ container: docker exec fiam_api ping smtp.gmail.com"
        )
    if any(k in msg for k in ("ssl", "tls", "certificate", "handshake", "wrong version")):
        return (
            f"Lỗi SSL/TLS [{exc_type}]. "
            "Port 465 → đặt SMTP_SSL=true. Port 587 → đặt SMTP_SSL=false (STARTTLS). "
            "Không trộn lẫn hai chế độ."
        )
    if any(k in msg for k in ("recipient", "550", "551", "552", "553")):
        return f"Email người nhận bị từ chối bởi server [{exc_type}: {exc}]."
    if "relay" in msg:
        return f"Server từ chối relay — kiểm tra quyền gửi mail [{exc_type}: {exc}]."

    return f"{exc_type}: {exc}"


# ── Core send function ─────────────────────────────────────────────────────────

def send_html_email(
    to_email: str,
    subject: str,
    html_body: str,
    email_type: str = "general",
) -> bool:
    """
    Send an HTML email via SMTP.
    Returns True on success, False on any failure (never raises).
    All errors are printed to stdout for Docker log capture.
    """
    cfg = _smtp_cfg()

    # ── Pre-flight validation ────────────────────────────────────────────────
    missing = [k for k in ("host", "user", "password") if not cfg[k]]
    if missing:
        print(
            f"[SMTP] SKIP | type={email_type} | to={to_email} "
            f"| reason=chưa cấu hình: {', '.join(missing).upper()}",
            flush=True,
        )
        return False

    from_header = (
        f"{cfg['from_name']} <{cfg['mail_from']}>"
        if cfg["from_name"]
        else cfg["mail_from"]
    )

    msg             = MIMEMultipart("alternative")
    msg["Subject"]  = subject
    msg["From"]     = from_header
    msg["To"]       = to_email
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    print(
        f"[SMTP] SENDING | type={email_type} | to={to_email} "
        f"| {cfg['host']}:{cfg['port']} ssl={cfg['use_ssl']} from={cfg['mail_from']}",
        flush=True,
    )

    timeout = 15  # seconds — prevent hanging forever
    ctx     = ssl.create_default_context()

    try:
        if cfg["use_ssl"]:
            # Direct SSL (port 465)
            with smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=timeout, context=ctx) as server:
                server.login(cfg["user"], cfg["password"])
                server.send_message(msg)
        else:
            # STARTTLS (port 587 — Gmail recommended)
            with smtplib.SMTP(cfg["host"], cfg["port"], timeout=timeout) as server:
                server.ehlo()
                server.starttls(context=ctx)
                server.ehlo()
                server.login(cfg["user"], cfg["password"])
                server.send_message(msg)

        print(f"[SMTP] OK | type={email_type} | to={to_email}", flush=True)
        return True

    except Exception as exc:
        friendly = _classify_smtp_error(exc)
        print(
            f"[SMTP] FAIL | type={email_type} | to={to_email} "
            f"| {type(exc).__name__}: {exc}",
            flush=True,
        )
        print(f"[SMTP] HINT | {friendly}", flush=True)
        # Full traceback goes to logs — visible via: docker logs fiam_api
        print(f"[SMTP] TRACEBACK |\n{traceback.format_exc()}", flush=True)
        return False


# ── Email templates ────────────────────────────────────────────────────────────

def _base_template(title: str, content: str, button_text: str = "", button_url: str = "") -> str:
    button_html = ""
    if button_text and button_url:
        button_html = f"""
        <p style="text-align:center;margin:28px 0;">
          <a href="{button_url}"
             style="background:#0bbf8a;color:white;text-decoration:none;
                    padding:12px 28px;border-radius:8px;font-weight:bold;
                    display:inline-block;">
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


# Keep old name as alias so any code that imports base_template still works
base_template = _base_template


# ── Public email functions ─────────────────────────────────────────────────────

def send_invite_email(
    to_email: str,
    invite_token: str,
    full_name: str = "",
    company_name: str = "FIAM",
    role: str | None = None,
    inviter_name: str | None = None,
    expire_days: int = 7,
) -> bool:
    """
    Send an invitation email with activation link, role, company name,
    employee name, and expiry info.
    inviter_name kept for backwards-compat but not displayed.
    """
    _ = inviter_name
    invite_link  = build_invite_activation_url(invite_token)
    role_key     = (role or "").strip() or None
    role_display = ROLE_LABEL_VI.get(role_key, role_key or "—")
    display_name = full_name.strip() or to_email

    subject = f"FIAM — Lời mời tham gia {company_name}"

    content = f"""
    <p>Xin chào <b>{display_name}</b>,</p>
    <p>
      Bạn được mời tham gia <b>{company_name}</b> trên hệ thống FIAM
      với vai trò <b>{role_display}</b>.
    </p>
    <p>Vui lòng bấm nút bên dưới để kích hoạt tài khoản và đặt mật khẩu của bạn.</p>

    <table style="margin:20px 0;border-collapse:collapse;width:100%;font-size:13px;">
      <tr>
        <td style="padding:8px 12px;background:#f8fafc;border:1px solid #e2e8f0;
                   font-weight:bold;width:160px;color:#475569;">Họ tên</td>
        <td style="padding:8px 12px;border:1px solid #e2e8f0;">{display_name}</td>
      </tr>
      <tr>
        <td style="padding:8px 12px;background:#f8fafc;border:1px solid #e2e8f0;
                   font-weight:bold;color:#475569;">Công ty</td>
        <td style="padding:8px 12px;border:1px solid #e2e8f0;">{company_name}</td>
      </tr>
      <tr>
        <td style="padding:8px 12px;background:#f8fafc;border:1px solid #e2e8f0;
                   font-weight:bold;color:#475569;">Vai trò</td>
        <td style="padding:8px 12px;border:1px solid #e2e8f0;">{role_display}</td>
      </tr>
      <tr>
        <td style="padding:8px 12px;background:#f8fafc;border:1px solid #e2e8f0;
                   font-weight:bold;color:#475569;">Hạn kích hoạt</td>
        <td style="padding:8px 12px;border:1px solid #e2e8f0;color:#dc2626;">
          {expire_days} ngày kể từ khi nhận email này
        </td>
      </tr>
    </table>

    <p style="font-size:12px;color:#64748b;margin-top:20px;word-break:break-all;">
      Nếu nút bên dưới không mở được, copy và dán liên kết này vào trình duyệt:<br/>
      <a href="{invite_link}" style="color:#0bbf8a;">{invite_link}</a>
    </p>
    """

    print(f"[FIAM invite] to={to_email} | link={invite_link}", flush=True)

    html_body = _base_template(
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


def send_company_approved_email(
    to_email: str,
    full_name: str = "",
    company_name: str = "FIAM",
) -> bool:
    login_url = _app_login_url()
    content = f"""
    <p>Xin chào <b>{full_name or to_email}</b>,</p>
    <p>Yêu cầu đăng ký doanh nghiệp <b>{company_name}</b> đã được phê duyệt.</p>
    <p>Bạn có thể đăng nhập bằng username/email và mật khẩu đã đăng ký.</p>
    """
    return send_html_email(
        to_email=to_email,
        subject="FIAM — Tài khoản doanh nghiệp đã được kích hoạt",
        html_body=_base_template(
            title="✅ Tài khoản FIAM đã được kích hoạt",
            content=content,
            button_text="Đăng nhập FIAM",
            button_url=login_url,
        ),
        email_type="company_approved",
    )


def send_company_rejected_email(
    to_email: str,
    full_name: str = "",
    company_name: str = "FIAM",
    reason: str = "",
) -> bool:
    login_url = _app_login_url()
    content = f"""
    <p>Xin chào <b>{full_name or to_email}</b>,</p>
    <p>Yêu cầu đăng ký doanh nghiệp <b>{company_name}</b> chưa được phê duyệt.</p>
    <p><b>Lý do:</b> {reason or "Thông tin đăng ký chưa hợp lệ."}</p>
    <p>Bạn có thể kiểm tra lại thông tin và đăng ký lại.</p>
    """
    return send_html_email(
        to_email=to_email,
        subject="FIAM — Yêu cầu đăng ký doanh nghiệp bị từ chối",
        html_body=_base_template(
            title="❌ Yêu cầu đăng ký chưa được phê duyệt",
            content=content,
            button_text="Quay lại FIAM",
            button_url=login_url,
        ),
        email_type="company_rejected",
    )
