import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { isAxiosError } from 'axios';
import apiClient from '@/lib/axios';
import { useQueryClient } from '@tanstack/react-query';
import { useAuthStore } from '@/stores/authStore';
import { getPostLoginPath } from '@/lib/postLoginRedirect';
import { storeSuperAdminLoginHandoff } from '@/lib/superadminHandoff';
import type { UserRole } from '@/stores/authStore';
import './LoginPage.css';

const GOOGLE_CLIENT_ID = '767609839048-2mn85jb9ojb74u7i7ppo39qhp2kmqp5d.apps.googleusercontent.com';
const REDIRECT_URI = 'http://localhost:5173/login';

export default function LoginPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const setAuth = useAuthStore((s) => s.setAuth);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const sessionUser = useAuthStore((s) => s.user);

  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPass, setShowPass] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (isAuthenticated && sessionUser) {
      navigate(getPostLoginPath(sessionUser.role), { replace: true });
    }
  }, [isAuthenticated, sessionUser, navigate]);

  // Handle Google OAuth callback
  useEffect(() => {
    const handleGoogleCallback = async () => {
      const hash = window.location.hash.substring(1);
      if (!hash) return;

      const params = new URLSearchParams(hash);
      const token = params.get('access_token');
      if (!token) return;

      try {
        const res = await fetch('https://www.googleapis.com/oauth2/v3/userinfo', {
          headers: { Authorization: 'Bearer ' + token },
        });
        const userInfo = await res.json();

        const response = await apiClient.post('/google-login', {
          email: userInfo.email,
          name: userInfo.name,
          picture: userInfo.picture,
        });

        if (
          response.data.ok &&
          response.data.token &&
          response.data.user
        ) {
          const role = response.data.user?.role as UserRole
          if (role === "SuperAdmin") {
            window.history.replaceState(null, "", window.location.pathname)
            storeSuperAdminLoginHandoff(
              response.data.token,
              response.data.user
            )
            navigate("/platform/login", { replace: true })
            return
          }
          setAuth(response.data.user, response.data.token);
          queryClient.clear();
          navigate(getPostLoginPath(response.data.user?.role as UserRole));
        } else {
          setError('Đăng nhập thất bại: server không trả về token hoặc thông tin user.');
        }
      } catch (e) {
        console.error('Google login error:', e);
        setError('Đăng nhập Google thất bại. Vui lòng thử lại.');
      }
    };

    handleGoogleCallback();
  }, [navigate, queryClient, setAuth]);

  const handleGoogleLogin = () => {
    const params = new URLSearchParams({
      client_id: GOOGLE_CLIENT_ID,
      redirect_uri: REDIRECT_URI,
      response_type: 'token',
      scope: 'openid email profile',
      prompt: 'select_account',
    });
    window.location.href = 'https://accounts.google.com/o/oauth2/v2/auth?' + params.toString();
  };

  const handleLogin = async () => {
    setError('');

    if (!username || !password) {
      setError('⚠️ Vui lòng nhập đầy đủ thông tin!');
      return;
    }

    setLoading(true);
    try {
      const response = await apiClient.post('/login', { username, password });

      if (response.data.ok && response.data.token && response.data.user) {
        const role = response.data.user?.role as UserRole
        if (role === "SuperAdmin") {
          storeSuperAdminLoginHandoff(
            response.data.token,
            response.data.user
          )
          navigate("/platform/login", { replace: true })
          return
        }
        setAuth(response.data.user, response.data.token);
        queryClient.clear();
        navigate(getPostLoginPath(response.data.user?.role as UserRole));
      } else {
        setError(response.data.message || 'Đăng nhập thất bại — thiếu token từ server.');
      }
    } catch (err: unknown) {
      if (isAxiosError(err)) {
        const status = err.response?.status
        const serverMsg =
          typeof err.response?.data === 'object' &&
          err.response?.data !== null &&
          'message' in err.response.data
            ? String((err.response.data as { message?: string }).message ?? '').trim()
            : ''
        if (!err.response) {
          setError(
            'Không kết nối được máy chủ API. Hãy bật Flask (thường http://127.0.0.1:5000), kiểm tra Vite proxy /api và thử lại.'
          )
        } else if (serverMsg) {
          setError(serverMsg)
        } else if (status === 403) {
          setError('Tài khoản không được phép đăng nhập hoặc chưa đủ điều kiện (ví dụ chưa gán công ty).')
        } else if (status === 401) {
          setError('Tên đăng nhập/email hoặc mật khẩu không đúng.')
        } else if (status === 502 || status === 504) {
          setError(
            'Lỗi 502/504 — không kết nối được backend (Flask). Hãy mở terminal, chạy API trên cổng 5000 (ví dụ: python app/api/auth_api.py từ thư mục dự án), bật MySQL, rồi thử đăng nhập lại.'
          )
        } else if (status === 503) {
          setError(
            'Máy chủ tạm không sẵn sàng (503). Kiểm tra Flask có chạy, database có mở, và console Python có báo lỗi không.'
          )
        } else {
          setError(`Đăng nhập thất bại (mã ${status ?? '?'}). Vui lòng thử lại.`)
        }
      } else {
        setError('Đã xảy ra lỗi không xác định. Vui lòng thử lại.')
      }
    } finally {
      setLoading(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter') handleLogin();
  };

  return (
    <div className="fiam-login-page">
      <div className="topbar">
        <a href="#" className="topbar-link">🌐 Tiếng Việt</a>
        <a href="#" className="topbar-link">❓ Trợ giúp</a>
      </div>

      <div className="login-card">
        {/* LEFT - Robot mascot */}
        <div className="login-left">
          <div className="left-logo">
            <div className="left-logo-icon">
              <svg viewBox="0 0 24 24" width="22" height="22" fill="none">
                <path d="M12 2L2 7l10 5 10-5-10-5z" fill="white" />
                <path d="M2 12l10 5 10-5" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
                <path d="M2 17l10 5 10-5" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </div>
            <span className="left-logo-name">FIAM</span>
          </div>
          <div className="left-badge">NỀN TẢNG</div>
          <div className="left-title">Phân tích rủi ro<br />công nợ thông minh</div>
          <div className="left-sub">Tự động chấm điểm rủi ro với AI</div>

          <div className="robot-wrap">
            <div className="fc fc1" style={{ left: '-40px' }}>🤖 AI Risk Scoring</div>
            <div className="fc fc2">🔍 SHAP</div>
            <div className="fc fc3">⚡ Spark</div>
            <div className="fc fc4">📊 Dashboard</div>
            <div className="robot">
              <div className="r-head">
                <div className="r-ant"></div>
                <div className="r-ear l"></div>
                <div className="r-ear r"></div>
                <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '6px' }}>
                  <div className="r-eyes"><div className="r-eye"></div><div className="r-eye"></div></div>
                  <div className="r-mouth"></div>
                </div>
              </div>
              <div className="r-neck"></div>
              <div className="r-body">
                <div className="r-arm l"></div>
                <div className="r-arm r"></div>
                <div className="r-chest">
                  <div className="r-dot" style={{ background: '#0bbf8a', boxShadow: '0 0 8px #0bbf8a' }}></div>
                  <div className="r-dot" style={{ background: '#34d399', boxShadow: '0 0 8px #34d399' }}></div>
                  <div className="r-dot" style={{ background: '#f59e0b', boxShadow: '0 0 8px #f59e0b' }}></div>
                </div>
              </div>
              <div className="r-legs"><div className="r-leg"></div><div className="r-leg"></div></div>
            </div>
            <div className="r-glow"></div>
          </div>

          <div className="left-pills">
            <span className="left-pill">✓ Không nhập liệu thủ công</span>
            <span className="left-pill">✓ Không sai sót</span>
            <span className="left-pill">✓ Quản trị chủ động</span>
          </div>
        </div>

        {/* RIGHT - Form */}
        <div className="login-right">
          <div className="right-logo">
            <div className="right-logo-wrap">
              <div className="right-logo-icon">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none">
                  <path d="M12 2L2 7l10 5 10-5-10-5z" fill="white" />
                  <path d="M2 12l10 5 10-5" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
                  <path d="M2 17l10 5 10-5" stroke="white" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </div>
              <span className="right-logo-name">FIAM</span>
            </div>
            <div className="right-logo-sub">Financial Analytics Platform</div>
          </div>

          <div className="form-title">Đăng nhập</div>

          {error && (
            <div className="err-box" style={{ display: 'flex' }}>
              {error}
            </div>
          )}

          <div className="field">
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Số điện thoại/email hoặc tên đăng nhập"
              autoFocus
            />
          </div>
          <div className="field pass-wrap">
            <input
              type={showPass ? 'text' : 'password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Mật khẩu"
            />
            <span className="pass-eye" onClick={() => setShowPass(!showPass)}>
              {showPass ? '🙈' : '👁'}
            </span>
          </div>

          <button className="btn-submit" onClick={handleLogin} disabled={loading}>
            {loading ? 'Đang đăng nhập...' : 'Đăng nhập'}
          </button>

          <div className="form-links">
            <a href="#">Quên mật khẩu?</a>
            <a onClick={(e) => { e.preventDefault(); navigate('/register'); }} style={{ cursor: 'pointer' }}>Đăng ký</a>
          </div>

          <div className="divider">
            <hr />
            <span>Hoặc đăng nhập với</span>
            <hr />
          </div>

          <div className="social-row">
            <div className="social-btn" onClick={handleGoogleLogin} title="Google">
              <svg width="22" height="22" viewBox="0 0 24 24">
                <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
                <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
                <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z" />
                <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" />
              </svg>
            </div>
            <div className="social-btn" title="Microsoft">
              <svg width="22" height="22" viewBox="0 0 24 24">
                <path fill="#F25022" d="M1 1h10v10H1z" />
                <path fill="#00A4EF" d="M13 1h10v10H13z" />
                <path fill="#7FBA00" d="M1 13h10v10H1z" />
                <path fill="#FFB900" d="M13 13h10v10H13z" />
              </svg>
            </div>
          </div>

          <div className="footer-note">
            Chưa có tài khoản? <a onClick={(e) => { e.preventDefault(); navigate('/register'); }} style={{ cursor: 'pointer' }}>Đăng ký ngay</a>
          </div>
        </div>
      </div>

      <div className="page-footer">© 2025 FIAM · Financial Analytics Platform</div>
    </div>
  );
}