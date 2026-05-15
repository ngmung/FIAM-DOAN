import { useEffect, useMemo, useState } from "react"
import { useNavigate } from "react-router-dom"
import apiClient from "@/lib/axios"
import './RegisterPage.css';

type FieldStatus = "neutral" | "ok" | "err"

export default function RegisterPage() {
  const navigate = useNavigate()

  const [companyName, setCompanyName] = useState("")
  const [tax, setTax] = useState("")
  const [businessType, setBusinessType] = useState("")
  const [industry, setIndustry] = useState("")
  const [city, setCity] = useState("")
  const [phone, setPhone] = useState("")

  const [hoDem, setHoDem] = useState("")
  const [ten, setTen] = useState("")
  const [email, setEmail] = useState("")
  const [regUser, setRegUser] = useState("")
  const [regPass, setRegPass] = useState("")
  const [confirmPass, setConfirmPass] = useState("")
  const [agree, setAgree] = useState(false)

  const [showPass, setShowPass] = useState(false)
  const [showRules, setShowRules] = useState(false)
  const [submitError, setSubmitError] = useState("")
  const [loading, setLoading] = useState(false)
  const [successData, setSuccessData] = useState<null | { email: string; company_name: string }>(null)

  const [msg, setMsg] = useState<Record<string, { text: string; status: FieldStatus }>>({
    companyName: { text: "", status: "neutral" },
    tax: { text: "", status: "neutral" },
    hoDem: { text: "", status: "neutral" },
    ten: { text: "", status: "neutral" },
    email: { text: "", status: "neutral" },
    user: { text: "", status: "neutral" },
    pass: { text: "", status: "neutral" },
    pass2: { text: "", status: "neutral" },
  })

  const passRules = useMemo(
    () => ({
      len: regPass.length >= 8,
      upper: /[A-Z]/.test(regPass),
      lower: /[a-z]/.test(regPass),
      num: /[0-9]/.test(regPass),
    }),
    [regPass]
  )

  const validate = () => {
    const next: typeof msg = {
      companyName: companyName.trim()
        ? { text: "✓ Hợp lệ", status: "ok" }
        : { text: "✗ Vui lòng nhập tên công ty", status: "err" },
      tax: tax.trim()
        ? { text: "✓ Hợp lệ", status: "ok" }
        : { text: "✗ Vui lòng nhập mã số thuế", status: "err" },
      hoDem: hoDem.trim().length >= 2
        ? { text: "✓ Hợp lệ", status: "ok" }
        : { text: "✗ Vui lòng nhập họ đệm", status: "err" },
      ten: ten.trim()
        ? { text: "✓ Hợp lệ", status: "ok" }
        : { text: "✗ Vui lòng nhập tên", status: "err" },
      email: /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())
        ? { text: "✓ Email hợp lệ", status: "ok" }
        : { text: "✗ Email không hợp lệ", status: "err" },
      user: /^[a-zA-Z0-9_]{4,}$/.test(regUser.trim())
        ? { text: "✓ Tên đăng nhập hợp lệ", status: "ok" }
        : { text: "✗ Tên đăng nhập tối thiểu 4 ký tự (a-z, 0-9, _)", status: "err" },
      pass:
        passRules.len && passRules.upper && passRules.lower && passRules.num
          ? { text: "✓ Mật khẩu mạnh", status: "ok" }
          : { text: "✗ Mật khẩu chưa đạt yêu cầu", status: "err" },
      pass2:
        confirmPass === regPass && confirmPass.length > 0
          ? { text: "✓ Khớp mật khẩu", status: "ok" }
          : { text: "✗ Mật khẩu xác nhận chưa khớp", status: "err" },
    }
    setMsg(next)
    return Object.values(next).every((x) => x.status === "ok")
  }

  useEffect(() => {
    if (regPass || confirmPass) {
      validate()
    }
  }, [regPass, confirmPass]) // eslint-disable-line react-hooks/exhaustive-deps

  // Tránh giữ lỗi cũ khi dev hot-reload hoặc quay lại trang register
  useEffect(() => {
    setSubmitError("")
  }, [])

  // Sau khi đã có trạng thái validate, tự cập nhật lại realtime khi người dùng sửa input
  useEffect(() => {
    const hasValidatedBefore = Object.values(msg).some((x) => x.status !== "neutral")
    if (hasValidatedBefore) {
      validate()
    }
  }, [companyName, tax, hoDem, ten, email, regUser]) // eslint-disable-line react-hooks/exhaustive-deps

  // Xóa lỗi submit cũ ngay khi user tiếp tục chỉnh form
  useEffect(() => {
    if (submitError) {
      setSubmitError("")
    }
  }, [
    companyName,
    tax,
    businessType,
    industry,
    city,
    phone,
    hoDem,
    ten,
    email,
    regUser,
    regPass,
    confirmPass,
    agree,
  ]) // eslint-disable-line react-hooks/exhaustive-deps

  const allValid =
    Object.values(msg).every((x) => x.status === "ok") && agree

  const handleRegister = async () => {
    setSubmitError("")
    if (!validate()) return
    if (!agree) {
      setSubmitError("Bạn cần đồng ý chính sách trước khi gửi đăng ký.")
      return
    }

    setLoading(true)
    try {
      const response = await apiClient.post("/register-company", {
        company_name: companyName.trim(),
        tax: tax.trim(),
        business_type: businessType.trim(),
        industry: industry.trim(),
        city: city.trim(),
        ho_dem: hoDem.trim(),
        ten: ten.trim(),
        email: email.trim(),
        phone: phone.trim(),
        username: regUser.trim(),
        password: regPass,
      })
      if (response.data?.ok) {
        setSuccessData({
          email: response.data?.data?.email || email.trim(),
          company_name: response.data?.data?.company_name || companyName.trim(),
        })
      } else {
        setSubmitError(response.data?.message || "Đăng ký thất bại.")
      }
    } catch (err: any) {
      setSubmitError(err?.response?.data?.message || "Đăng ký thất bại.")
    } finally {
      setLoading(false)
    }
  }

  const inputClass = (field: keyof typeof msg) => {
    const status = msg[field].status
    if (status === "ok") return "is-success"
    if (status === "err") return "is-error"
    return ""
  }

  if (successData) {
    return (
      <div className="fiam-register-page">
        <div className="reg-card">
          <div className="logo-wrap">
            <div className="logo-box">
              <div className="logo-icon">
                <svg viewBox="0 0 24 24" width="28" height="28" fill="none">
                  <path d="M12 2L2 7l10 5 10-5-10-5z" fill="white" />
                  <path d="M2 12l10 5 10-5" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
                  <path d="M2 17l10 5 10-5" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </div>
              <span className="logo-name">FIAM</span>
            </div>
            <div className="logo-sub">Đăng ký doanh nghiệp</div>
          </div>

          <div className="form-title">Đăng ký thành công!</div>
          <div className="form-sub">
            Yêu cầu của bạn đã được gửi đến SuperAdmin.<br />
            FIAM sẽ gửi email khi tài khoản được duyệt.
          </div>

          <div className="pass-rules show" style={{ opacity: 1, maxHeight: 260 }}>
            <div className="pass-rules-inner">
              <div className="pass-rule pass"><span className="r-icon">✓</span> Email xác nhận đã gửi tới <b>{successData.email}</b></div>
              <div className="pass-rule pass"><span className="r-icon">✓</span> Workspace: <b>{successData.company_name}</b></div>
              <div className="pass-rule pass"><span className="r-icon">✓</span> Thời gian duyệt thường 1-2 ngày làm việc</div>
            </div>
          </div>

          <button className="btn-submit-reg ready" onClick={() => navigate("/login")}>
            ← Về trang đăng nhập
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className="fiam-register-page">
      <div className="reg-card">
        <div className="logo-wrap">
          <div className="logo-box">
            <div className="logo-icon">
              <svg viewBox="0 0 24 24" width="28" height="28" fill="none">
                <path d="M12 2L2 7l10 5 10-5-10-5z" fill="white" />
                <path d="M2 12l10 5 10-5" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
                <path d="M2 17l10 5 10-5" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </div>
            <span className="logo-name">FIAM</span>
          </div>
          <div className="logo-sub">Financial Analytics Platform</div>
        </div>

        <div className="form-title">Đăng ký doanh nghiệp dùng thử FIAM</div>
        <div className="form-sub">Tạo workspace công ty và tài khoản quản trị</div>

        {submitError && <div className="err-box-submit">{submitError}</div>}

        <div className="field">
          <label>Tên công ty <span style={{ color: '#ef4444' }}>*</span></label>
          <div className="input-wrap">
            <input value={companyName} onChange={(e) => setCompanyName(e.target.value)} placeholder="CÔNG TY TNHH VẬT LIỆU..." className={inputClass("companyName")} />
          </div>
          <div className={`field-msg ${msg.companyName.status === 'ok' ? 'ok' : msg.companyName.status === 'err' ? 'err' : ''}`}>{msg.companyName.text}</div>
        </div>

        <div className="field-row">
          <div className="field">
            <label>Mã số thuế <span style={{ color: '#ef4444' }}>*</span></label>
            <div className="input-wrap">
              <input value={tax} onChange={(e) => setTax(e.target.value)} placeholder="2301165009" className={inputClass("tax")} />
            </div>
            <div className={`field-msg ${msg.tax.status === 'ok' ? 'ok' : msg.tax.status === 'err' ? 'err' : ''}`}>{msg.tax.text}</div>
          </div>
          <div className="field">
            <label>Số điện thoại</label>
            <div className="input-wrap">
              <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="03..." />
            </div>
          </div>
        </div>

        <div className="field-row">
          <div className="field">
            <label>Loại hình kinh doanh</label>
            <div className="input-wrap">
              <input value={businessType} onChange={(e) => setBusinessType(e.target.value)} placeholder="Công ty TNHH" />
            </div>
          </div>
          <div className="field">
            <label>Ngành nghề</label>
            <div className="input-wrap">
              <input value={industry} onChange={(e) => setIndustry(e.target.value)} placeholder="Thương mại - bán lẻ" />
            </div>
          </div>
        </div>

        <div className="field">
          <label>Thành phố / Tỉnh thành</label>
          <div className="input-wrap">
            <input value={city} onChange={(e) => setCity(e.target.value)} placeholder="Bắc Ninh" />
          </div>
        </div>

        <div className="field-row">
          <div className="field">
            <label>Họ và đệm <span style={{ color: '#ef4444' }}>*</span></label>
            <div className="input-wrap">
              <input
                type="text"
                value={hoDem}
                onChange={(e) => setHoDem(e.target.value)}
                placeholder="Nguyễn Văn"
                className={inputClass('hoDem')}
              />
            </div>
            <div className={`field-msg ${msg.hoDem.status === 'ok' ? 'ok' : msg.hoDem.status === 'err' ? 'err' : ''}`}>
              {msg.hoDem.text}
            </div>
          </div>
          <div className="field">
            <label>Tên <span style={{ color: '#ef4444' }}>*</span></label>
            <div className="input-wrap">
              <input
                type="text"
                value={ten}
                onChange={(e) => setTen(e.target.value)}
                placeholder="An"
                className={inputClass('ten')}
              />
            </div>
            <div className={`field-msg ${msg.ten.status === 'ok' ? 'ok' : msg.ten.status === 'err' ? 'err' : ''}`}>
              {msg.ten.text}
            </div>
          </div>
        </div>

        <div className="field">
          <label>Email <span style={{ color: '#ef4444' }}>*</span></label>
          <div className="input-wrap">
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="example@gmail.com"
              className={inputClass('email')}
            />
          </div>
          <div className={`field-msg ${msg.email.status === 'ok' ? 'ok' : msg.email.status === 'err' ? 'err' : ''}`}>
            {msg.email.text}
          </div>
        </div>

        <div className="field">
          <label>Tên đăng nhập <span style={{ color: '#ef4444' }}>*</span></label>
          <div className="input-wrap">
            <input
              type="text"
              value={regUser}
              onChange={(e) => setRegUser(e.target.value)}
              placeholder="Ít nhất 4 ký tự, không dấu"
              className={inputClass('user')}
            />
          </div>
          <div className={`field-msg ${msg.user.status === 'ok' ? 'ok' : msg.user.status === 'err' ? 'err' : ''}`}>
            {msg.user.text}
          </div>
        </div>

        <div className="field">
          <label>Mật khẩu <span style={{ color: '#ef4444' }}>*</span></label>
          <div className="input-wrap">
            <input
              type={showPass ? 'text' : 'password'}
              value={regPass}
              onChange={(e) => setRegPass(e.target.value)}
              onFocus={() => setShowRules(true)}
              placeholder="Nhập mật khẩu"
              className={inputClass('pass')}
            />
            <span className="pass-eye" onClick={() => setShowPass(!showPass)}>
              {showPass ? '🙈' : '👁'}
            </span>
          </div>
          <div className={`pass-rules ${showRules ? 'show' : ''}`}>
            <div className="pass-rules-inner">
              <div className="pass-rules-title">Yêu cầu mật khẩu</div>
              <div className={`pass-rule ${regPass ? (passRules.len ? 'pass' : 'fail') : ''}`}>
                <span className="r-icon">{regPass ? (passRules.len ? '✓' : '✗') : '○'}</span>
                Ít nhất 8 ký tự
              </div>
              <div className={`pass-rule ${regPass ? (passRules.upper ? 'pass' : 'fail') : ''}`}>
                <span className="r-icon">{regPass ? (passRules.upper ? '✓' : '✗') : '○'}</span>
                Có chữ in hoa (A-Z)
              </div>
              <div className={`pass-rule ${regPass ? (passRules.lower ? 'pass' : 'fail') : ''}`}>
                <span className="r-icon">{regPass ? (passRules.lower ? '✓' : '✗') : '○'}</span>
                Có chữ thường (a-z)
              </div>
              <div className={`pass-rule ${regPass ? (passRules.num ? 'pass' : 'fail') : ''}`}>
                <span className="r-icon">{regPass ? (passRules.num ? '✓' : '✗') : '○'}</span>
                Có ít nhất một số (0-9)
              </div>
            </div>
          </div>
          <div className={`field-msg ${msg.pass.status === 'ok' ? 'ok' : msg.pass.status === 'err' ? 'err' : ''}`}>
            {msg.pass.text}
          </div>
        </div>

        <div className="field">
          <label>Xác nhận mật khẩu <span style={{ color: '#ef4444' }}>*</span></label>
          <div className="input-wrap">
            <input
              type={showPass ? 'text' : 'password'}
              value={confirmPass}
              onChange={(e) => setConfirmPass(e.target.value)}
              placeholder="Nhập lại mật khẩu"
              className={inputClass('pass2')}
            />
          </div>
          <div className={`field-msg ${msg.pass2.status === 'ok' ? 'ok' : msg.pass2.status === 'err' ? 'err' : ''}`}>{msg.pass2.text}</div>
        </div>

        <div className="policy">
          <label style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
            <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
            Tôi đồng ý với điều khoản và chính sách bảo vệ dữ liệu cá nhân của FIAM
          </label>
        </div>

        <button
          className={`btn-submit-reg ${allValid ? 'ready' : ''}`}
          onClick={() => void handleRegister()}
          disabled={!allValid || loading}
        >
          {loading ? 'Đang gửi yêu cầu...' : 'Gửi yêu cầu đăng ký'}
        </button>

        <div className="login-link">
          Đã có tài khoản? <a onClick={(e) => { e.preventDefault(); navigate('/login'); }} style={{ cursor: 'pointer' }}>Đăng nhập</a>
        </div>
      </div>

      <div className="footer-links-reg">
        <a href="#">Trợ giúp</a> | <a href="#">Tiếng Việt</a>
      </div>
    </div>
  )
}