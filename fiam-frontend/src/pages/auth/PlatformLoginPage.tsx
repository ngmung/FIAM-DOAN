import { useState, useEffect } from "react"
import { useNavigate } from "react-router-dom"
import { Shield } from "lucide-react"
import apiClient from "@/lib/axios"
import { useQueryClient } from "@tanstack/react-query"
import { useAuthStore } from "@/stores/authStore"
import type { UserRole } from "@/stores/authStore"
import { takeSuperAdminLoginHandoff } from "@/lib/superadminHandoff"
import "./PlatformLoginPage.css"

const GOOGLE_CLIENT_ID = "767609839048-2mn85jb9ojb74u7i7ppo39qhp2kmqp5d.apps.googleusercontent.com"

function platformRedirectUri() {
  return `${window.location.origin}/platform/login`
}

export default function PlatformLoginPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const setAuth = useAuthStore((s) => s.setAuth)
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)
  const sessionUser = useAuthStore((s) => s.user)

  const [username, setUsername] = useState("")
  const [password, setPassword] = useState("")
  const [showPass, setShowPass] = useState(false)
  const [error, setError] = useState("")
  const [loading, setLoading] = useState(false)

  /** Sau khi đăng nhập đúng ở /login (SuperAdmin): tự hoàn tất phiên tại cổng Platform. */
  useEffect(() => {
    const handoff = takeSuperAdminLoginHandoff()
    if (!handoff) return
    setAuth(handoff.user, handoff.token)
    queryClient.clear()
    navigate("/platform/overview", { replace: true })
  }, [navigate, queryClient, setAuth])

  useEffect(() => {
    if (!isAuthenticated || !sessionUser) return
    if (sessionUser.role === "SuperAdmin") {
      navigate("/platform/overview", { replace: true })
    } else {
      navigate("/login", { replace: true })
    }
  }, [isAuthenticated, sessionUser, navigate])

  useEffect(() => {
    const handleGoogleCallback = async () => {
      const hash = window.location.hash.substring(1)
      if (!hash) return

      const params = new URLSearchParams(hash)
      const token = params.get("access_token")
      if (!token) return

      try {
        const res = await fetch("https://www.googleapis.com/oauth2/v3/userinfo", {
          headers: { Authorization: "Bearer " + token },
        })
        const userInfo = await res.json()

        const response = await apiClient.post("/google-login", {
          email: userInfo.email,
          name: userInfo.name,
          picture: userInfo.picture,
        })

        if (response.data.ok && response.data.token && response.data.user) {
          const role = response.data.user?.role as UserRole
          if (role !== "SuperAdmin") {
            setError("Tài khoản này không có quyền Super Admin. Dùng đăng nhập khách hàng.")
            window.history.replaceState(null, "", window.location.pathname)
            return
          }
          setAuth(response.data.user, response.data.token)
          queryClient.clear()
          window.history.replaceState(null, "", window.location.pathname)
          navigate("/platform/overview", { replace: true })
        } else {
          setError("Đăng nhập thất bại — server không trả về hợp lệ.")
        }
      } catch (e) {
        console.error(e)
        setError("Đăng nhập Google thất bại.")
      }
    }

    void handleGoogleCallback()
  }, [navigate, queryClient, setAuth])

  const handleGoogleLogin = () => {
    const params = new URLSearchParams({
      client_id: GOOGLE_CLIENT_ID,
      redirect_uri: platformRedirectUri(),
      response_type: "token",
      scope: "openid email profile",
      prompt: "select_account",
    })
    window.location.href = "https://accounts.google.com/o/oauth2/v2/auth?" + params.toString()
  }

  const handleLogin = async () => {
    setError("")
    if (!username.trim() || !password) {
      setError("Vui lòng nhập tài khoản và mật khẩu.")
      return
    }

    setLoading(true)
    try {
      const response = await apiClient.post("/login", { username, password })

      if (response.data.ok && response.data.token && response.data.user) {
        const role = response.data.user?.role as UserRole
        if (role !== "SuperAdmin") {
          setError("Chỉ tài khoản Super Admin được phép vào cổng này. Dùng đăng nhập FIAM cho doanh nghiệp.")
          return
        }
        setAuth(response.data.user, response.data.token)
        queryClient.clear()
        navigate("/platform/overview", { replace: true })
      } else {
        setError(response.data.message || "Đăng nhập thất bại.")
      }
    } catch (err: unknown) {
      const ax = err as { response?: { data?: { message?: string } } }
      setError(ax.response?.data?.message || "Sai tài khoản hoặc mật khẩu.")
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fiam-platform-login" onKeyDown={(e) => e.key === "Enter" && handleLogin()}>
      <header className="pl-top">
        <span style={{ fontSize: 12, fontWeight: 700, letterSpacing: "0.18em", color: "#a5b4fc" }}>
          FIAM PLATFORM
        </span>
        <a href="/">← Về trang chủ</a>
      </header>

      <div className="pl-main">
        <div className="pl-card">
          <div className="pl-badge">Vận hành hệ thống</div>
          <div className="pl-logo">
            <Shield className="size-7 text-white" strokeWidth={2.2} />
          </div>
          <h1 className="pl-title">Đăng nhập quản trị nền tảng</h1>
          <p className="pl-sub">
            Cổng dành cho Super Admin — quản lý tenant, pipeline và cấu hình nền tảng. Không dùng cho kế toán
            / vận hành doanh nghiệp.
          </p>

          {error ? <div className="pl-err">{error}</div> : null}

          <div className="pl-field">
            <label htmlFor="pl-user">Tài khoản</label>
            <input
              id="pl-user"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="superadmin"
            />
          </div>
          <div className="pl-field">
            <div className="pl-row-pass">
              <label htmlFor="pl-pass">Mật khẩu</label>
              <button type="button" className="pl-toggle" onClick={() => setShowPass((s) => !s)}>
                {showPass ? "Ẩn" : "Hiện"}
              </button>
            </div>
            <input
              id="pl-pass"
              type={showPass ? "text" : "password"}
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          <button type="button" className="pl-btn" disabled={loading} onClick={() => void handleLogin()}>
            {loading ? "Đang đăng nhập…" : "Đăng nhập Platform"}
          </button>

          <button
            type="button"
            className="pl-btn"
            style={{
              marginTop: 10,
              background: "rgba(15,23,42,0.8)",
              boxShadow: "none",
              border: "1px solid rgba(148,163,184,0.25)",
            }}
            onClick={handleGoogleLogin}
          >
            Google (Super Admin)
          </button>

          <div className="pl-foot">
            Khách hàng / kế toán?{" "}
            <button type="button" onClick={() => navigate("/login")}>
              Đăng nhập FIAM doanh nghiệp
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
