import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import './LandingPage.css';

export default function LandingPage() {
  const navigate = useNavigate();

  useEffect(() => {
    // Smooth scroll cho anchor links
    const handleAnchorClick = (e: MouseEvent) => {
      const target = e.target as HTMLElement;
      const link = target.closest('a[href^="#"]') as HTMLAnchorElement;
      if (!link) return;

      const id = link.getAttribute('href');
      if (!id || id === '#') return;

      e.preventDefault();
      const element = document.querySelector(id);
      if (element) {
        element.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }

      // Update active state
      document.querySelectorAll('.nav-links a').forEach(l => l.classList.remove('active'));
      if (link.closest('.nav-links')) {
        link.classList.add('active');
      }
    };

    document.addEventListener('click', handleAnchorClick);
    return () => document.removeEventListener('click', handleAnchorClick);
  }, []);

  return (
    <div className="fiam-landing">
      {/* NAVIGATION */}
      <nav>
        <div className="nav-inner">
          <a href="/" className="nav-brand">
            <div className="nav-icon-wrap">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2">
                <path d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5" />
              </svg>
            </div>
            <div>
              <div className="nav-brand-name">FIAM</div>
              <div className="nav-brand-sub">Financial Analytics Platform</div>
            </div>
          </a>
          <ul className="nav-links">
            <li><a href="#value" className="active">Giải pháp</a></li>
            <li><a href="#features">Tính năng</a></li>
            <li><a href="#intel">Quy trình</a></li>
            <li><a href="#contact">Liên hệ</a></li>
          </ul>
          <div className="nav-right">
            <button type="button" onClick={() => navigate('/platform/login')} className="btn-platform-login">
              Cổng vận hành
            </button>
            <button type="button" onClick={() => navigate('/login')} className="btn-login">Đăng nhập</button>
            <button type="button" onClick={() => navigate('/register')} className="btn-signup">Đăng ký →</button>
          </div>
        </div>
      </nav>

      {/* HERO SECTION */}
      <div className="hero-section">
        <div className="hero">
          <div className="hero-left">
            <h1>Phân tích rủi ro<br />công nợ khách hàng<br /><span>tự động với AI</span></h1>
            <div className="hero-checks">
              <div className="hc">
                <div className="hc-icon">
                  <svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg>
                </div>
                <div>Tự động phát hiện khách hàng <strong>có nguy cơ chậm thanh toán</strong></div>
              </div>
              <div className="hc">
                <div className="hc-icon">
                  <svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg>
                </div>
                <div>Ưu tiên thu hồi dựa trên <strong>expected cash recovery thực tế</strong></div>
              </div>
              <div className="hc">
                <div className="hc-icon">
                  <svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg>
                </div>
                <div>AI giải thích rõ lý do rủi ro từng khách hàng <strong>(SHAP)</strong></div>
              </div>
              <div className="hc">
                <div className="hc-icon">
                  <svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg>
                </div>
                <div>Pipeline <strong>Bronze → Silver → Gold</strong> tự động với Apache Spark</div>
              </div>
            </div>
            <div className="hero-btns">
              <a href="#contact" className="btn-hero-p">Bắt đầu dùng thử</a>
              <a href="#features" className="btn-hero-g">
                <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" /><polygon points="10 8 16 12 10 16 10 8" /></svg>
                Xem bản Demo
              </a>
            </div>
          </div>
          <div className="hero-right">
            <div className="person-circle"></div>
            <div className="person-wrap">
              <img className="person-img" src="/images/hero.png" alt="FIAM Hero" />
            </div>
            <div className="float-el fl-dashboard">
              <div className="fl-db-title">Xu hướng doanh thu</div>
              <div className="fl-db-bars">
                <div className="fl-db-bar" style={{ height: '38%', background: 'var(--teal-mid)' }}></div>
                <div className="fl-db-bar" style={{ height: '52%', background: 'var(--teal-mid)' }}></div>
                <div className="fl-db-bar" style={{ height: '45%', background: 'var(--teal-mid)' }}></div>
                <div className="fl-db-bar" style={{ height: '68%', background: 'var(--teal)' }}></div>
                <div className="fl-db-bar" style={{ height: '78%', background: 'var(--teal)' }}></div>
                <div className="fl-db-bar" style={{ height: '90%', background: 'var(--teal)' }}></div>
                <div className="fl-db-bar" style={{ height: '100%', background: 'var(--teal)' }}></div>
              </div>
              <div className="fl-db-stat">
                <span className="lbl">AUC Score</span>
                <span className="val">0.84 ↑</span>
              </div>
            </div>
            <div className="float-el fl-risk">
              <div className="fl-risk-title">Phân loại rủi ro</div>
              <div className="fl-risk-row">
                <span className="rr-name"><span className="rr-dot" style={{ background: '#ef4444' }}></span>KH-0042</span>
                <span className="rr-pill r-hi">Cao</span>
              </div>
              <div className="fl-risk-row">
                <span className="rr-name"><span className="rr-dot" style={{ background: '#f59e0b' }}></span>KH-0118</span>
                <span className="rr-pill r-md">Trung bình</span>
              </div>
              <div className="fl-risk-row">
                <span className="rr-name"><span className="rr-dot" style={{ background: '#22c55e' }}></span>KH-0237</span>
                <span className="rr-pill r-lo">Thấp</span>
              </div>
            </div>
            <div className="float-el fl-chat">
              <div className="fl-chat-hdr">
                <div className="fl-chat-avatar">
                  <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3" /><path d="M12 1v4M12 19v4M4.22 4.22l2.83 2.83M16.95 16.95l2.83 2.83M1 12h4M19 12h4" /></svg>
                </div>
                <div className="fl-chat-name">FIAM AI</div>
              </div>
              <div className="fl-chat-msg">KH-0042 có nguy cơ chậm thanh toán cao — SHAP: collection_gap +0.87</div>
              <div className="fl-chat-dot"><span></span><span></span><span></span></div>
            </div>
            <div className="fl-icon fl-icon-spark">
              <svg viewBox="0 0 24 24"><path d="M13 10V3L4 14h7v7l9-11h-7z" /></svg>
              <div className="fl-icon-lbl">Spark</div>
            </div>
            <div className="fl-icon fl-icon-shap">
              <svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="8" /><line x1="21" y1="21" x2="16.65" y2="16.65" /></svg>
              <div className="fl-icon-lbl">SHAP</div>
            </div>
            <div className="fl-icon fl-icon-export">
              <svg viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="7 10 12 15 17 10" /><line x1="12" y1="15" x2="12" y2="3" /></svg>
              <div className="fl-icon-lbl bot">Export</div>
            </div>
          </div>
        </div>
      </div>

      {/* TRUSTED */}
      <div className="trusted">
        <div className="trusted-inner">
          <div className="trusted-lbl">Được tin dùng bởi</div>
          <div className="trusted-logos">
            <div className="tlogo-item"><div className="tlogo-icon" style={{ background: '#1d4ed8' }}>P</div><span>Phương Bắc</span></div>
            <div className="tlogo-item"><div className="tlogo-icon" style={{ background: '#065f46' }}>M</div><span>Minh Khuê Group</span></div>
            <div className="tlogo-item"><div className="tlogo-icon" style={{ background: '#78350f' }}>S</div><span>SV Pan</span></div>
            <div className="tlogo-item"><div className="tlogo-icon" style={{ background: '#b91c1c' }}>H</div><span>Hòa Phát</span></div>
            <div className="tlogo-item"><div className="tlogo-icon" style={{ background: '#7c3aed' }}>T</div><span>TH Group</span></div>
          </div>
        </div>
      </div>

      {/* VALUE SECTION */}
      <section id="value">
        <div className="value-section">
          <div className="value-inner">
            <div className="value-top">
              <div>
                <div className="sec-eyebrow">Tại sao chọn FIAM</div>
                <div className="sec-title" style={{ maxWidth: '380px' }}>Giá trị cốt lõi làm nên sự khác biệt</div>
                <p className="sec-desc">Chúng tôi không chỉ cung cấp dữ liệu — chúng tôi cung cấp sự an tâm cho mọi quyết định tài chính.</p>
              </div>
              <a href="#features" className="sec-link">Tìm hiểu về phương pháp AI →</a>
            </div>
            <div className="value-cards">
              <div className="vc">
                <div className="vc-icon" style={{ background: 'var(--teal-light)' }}>
                  <svg stroke="var(--teal3)" viewBox="0 0 24 24"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /></svg>
                </div>
                <h3>Chính xác</h3>
                <p>Thuật toán AI phân tích hàng triệu điểm dữ liệu, đưa ra dự báo rủi ro với sai số cực thấp, vượt xa phương pháp truyền thống.</p>
              </div>
              <div className="vc">
                <div className="vc-icon" style={{ background: 'var(--teal-light)' }}>
                  <svg stroke="var(--teal2)" viewBox="0 0 24 24"><path d="M13 10V3L4 14h7v7l9-11h-7z" /></svg>
                </div>
                <h3>Tốc độ</h3>
                <p>Phân tích rủi ro trong tích tắc nhờ Apache Spark. Phản hồi thời gian thực, hỗ trợ ra quyết định ngay khi cần.</p>
              </div>
              <div className="vc">
                <div className="vc-icon" style={{ background: 'var(--teal-light)' }}>
                  <svg stroke="var(--teal)" viewBox="0 0 24 24"><rect x="3" y="11" width="18" height="11" rx="2" /><path d="M7 11V7a5 5 0 0 1 10 0v4" /></svg>
                </div>
                <h3>Bảo mật</h3>
                <p>Dữ liệu mã hóa cấp độ cao, tuân thủ tiêu chuẩn quốc tế, bảo vệ thông tin doanh nghiệp tuyệt đối.</p>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* DARK FEATURE */}
      <div className="dark-feat">
        <div className="dark-feat-inner">
          <div>
            <div className="df-badge">✦ Tính năng mới</div>
            <h2>Nhận báo cáo rủi ro tự động hàng tuần</h2>
            <p className="dark-feat-desc">Không bao giờ bỏ lỡ dấu hiệu cảnh báo sớm. AI tự động tổng hợp và gửi trực tiếp các điểm nóng rủi ro vào hộp thư của bạn.</p>
            <div className="df-feats">
              <div className="df-feat">
                <div className="df-icon">
                  <svg viewBox="0 0 24 24"><path d="M18 8h1a4 4 0 0 1 0 8h-1" /><path d="M2 8h16v9a4 4 0 0 1-4 4H6a4 4 0 0 1-4-4V8z" /></svg>
                </div>
                Cảnh báo tức thì khi phát hiện khách hàng rủi ro cao
              </div>
              <div className="df-feat">
                <div className="df-icon">
                  <svg viewBox="0 0 24 24"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><polyline points="14 2 14 8 20 8" /></svg>
                </div>
                Bản tóm tắt AI dễ đọc, không cần chuyên gia phân tích
              </div>
              <div className="df-feat">
                <div className="df-icon">
                  <svg viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="7 10 12 15 17 10" /></svg>
                </div>
                Export báo cáo PDF / Excel tự động mỗi tuần
              </div>
            </div>
          </div>
          <div className="dark-img">
            <img src="https://images.unsplash.com/photo-1460925895917-afdab827c52f?w=800&q=85" alt="Data analysis" />
            <div className="dark-img-badge">
              <div className="dib-row"><div className="dib-dot"></div>Pipeline đang chạy</div>
              <div className="dib-sub">Spark ETL · Bronze → Gold · 6 bước</div>
            </div>
          </div>
        </div>
      </div>

      {/* FEATURES */}
      <section className="features-section" id="features">
        <div className="features-inner">
          <div className="feat-hdr">
            <div className="feat-pill">+ Core Features</div>
            <div className="sec-title">Tính năng <span>nổi bật</span></div>
            <p className="sec-desc" style={{ margin: '0 auto' }}>Giải pháp end-to-end từ dữ liệu thô đến quyết định kinh doanh thông minh</p>
          </div>
          <div className="feat-grid">
            <div className="fc">
              <div className="fi" style={{ background: 'var(--teal-light)' }}>
                <svg stroke="var(--teal3)" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3" /><path d="M12 1v4M12 19v4M4.22 4.22l2.83 2.83M16.95 16.95l2.83 2.83M1 12h4M19 12h4M4.22 19.78l2.83-2.83M16.95 7.05l2.83-2.83" /></svg>
              </div>
              <h3>AI Risk Scoring</h3>
              <p>Chấm điểm rủi ro từng KH bằng XGBoost/LightGBM. Ablation study chứng minh hiệu quả vượt trội baseline.</p>
              <div className="fc-tags">
                <span className="fct" style={{ background: 'var(--teal-light)', color: 'var(--teal3)' }}>XGBoost</span>
                <span className="fct" style={{ background: 'var(--teal-light)', color: 'var(--teal3)' }}>LightGBM</span>
              </div>
            </div>
            <div className="fc hl">
              <div className="fi" style={{ background: 'var(--teal-light)' }}>
                <svg stroke="var(--teal2)" viewBox="0 0 24 24"><circle cx="11" cy="11" r="8" /><line x1="21" y1="21" x2="16.65" y2="16.65" /></svg>
              </div>
              <h3>SHAP Explainability</h3>
              <p>Không chỉ biết ai rủi ro — còn biết tại sao. Top 3 yếu tố được giải thích bằng ngôn ngữ nghiệp vụ dễ hiểu.</p>
              <div className="fc-tags">
                <span className="fct" style={{ background: 'var(--teal-light)', color: 'var(--teal2)' }}>SHAP</span>
                <span className="fct" style={{ background: 'var(--teal-light)', color: 'var(--teal2)' }}>Explainable AI</span>
              </div>
            </div>
            <div className="fc">
              <div className="fi" style={{ background: 'var(--teal-light)' }}>
                <svg stroke="var(--teal)" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10" /><polyline points="12 6 12 12 16 14" /></svg>
              </div>
              <h3>Smart Collection</h3>
              <p>Tự động xếp hạng ưu tiên thu hồi theo expected cash recovery. 47% effort → bao phủ 89% tổng nợ.</p>
              <div className="fc-tags">
                <span className="fct" style={{ background: 'var(--teal-light)', color: 'var(--teal3)' }}>Auto Ranking</span>
                <span className="fct" style={{ background: 'var(--teal-light)', color: 'var(--teal3)' }}>Cash Recovery</span>
              </div>
            </div>
            <div className="fc">
              <div className="fi" style={{ background: 'var(--teal-light)' }}>
                <svg stroke="var(--teal3)" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" /><rect x="14" y="3" width="7" height="7" /><rect x="14" y="14" width="7" height="7" /><rect x="3" y="14" width="7" height="7" /></svg>
              </div>
              <h3>Dashboard trực quan</h3>
              <p>6 trang phân tích Streamlit với biểu đồ tương tác. Benchmark Spark vs Pandas minh bạch hiệu năng.</p>
              <div className="fc-tags">
                <span className="fct" style={{ background: 'var(--teal-light)', color: 'var(--teal2)' }}>Streamlit</span>
                <span className="fct" style={{ background: 'var(--teal-light)', color: 'var(--teal2)' }}>Interactive</span>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* INTEL SECTION */}
      <section className="intel-section" id="intel">
        <div className="intel-inner">
          <div className="intel-hdr">
            <div className="sec-eyebrow">Kiến trúc dữ liệu</div>
            <div className="sec-title">Kiến trúc Dự báo <span>Đa Tầng</span></div>
            <p className="sec-desc" style={{ margin: '0 auto' }}>Tự động hóa toàn bộ quy trình từ dữ liệu thô đến quyết định kinh doanh với Apache Spark và Machine Learning.</p>
          </div>
          <div className="intel-grid">
            <div className="ic">
              <div className="ic-icon" style={{ background: 'var(--teal-light)' }}>
                <svg stroke="var(--teal2)" viewBox="0 0 24 24"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12" /></svg>
              </div>
              <h3>Dự báo hành vi thanh toán</h3>
              <p>Sử dụng thuật toán máy phân tích hơn 500 biến số hành vi để dự đoán khả năng chậm thanh toán trước 30 ngày.</p>
              <div className="ic-checks">
                <div className="icc"><svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg>Phân tích ẩn hình động tiến</div>
                <div className="icc"><svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg>Nhận diện dấu hiệu kiệt quệ tài chính</div>
              </div>
            </div>
            <div className="ic dark">
              <div className="ic-icon" style={{ background: 'rgba(11,191,138,.18)' }}>
                <svg stroke="var(--teal)" viewBox="0 0 24 24"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /></svg>
              </div>
              <h3>Chấm điểm tín dụng tự động</h3>
              <p>Loại bỏ yếu tố cảm tính. Hệ thống tự động xếp hạng (A+ đến D) ngay khi nhận dữ liệu đầu vào.</p>
              <div className="ic-metric">
                <div className="mv">AUC 0.84</div>
                <div className="ml">Accuracy Rate</div>
              </div>
            </div>
            <div className="ic">
              <div className="ic-icon" style={{ background: '#fef2f2' }}>
                <svg stroke="#dc2626" viewBox="0 0 24 24"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" /><line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" /></svg>
              </div>
              <h3>AI Early Warning</h3>
              <p>Cảnh báo rủi ro sớm qua AI Insight dashboard. Thông báo tức thì khi khách hàng có biến động tín dụng.</p>
              <div style={{ marginTop: '10px', background: '#fef2f2', borderRadius: '8px', padding: '9px 12px', fontSize: '11px', fontWeight: 700, color: '#dc2626' }}>
                🔴 HIGH RISK ALERT · KH-0042 thay đổi xếp hạng
              </div>
            </div>
            <div className="ic dark">
              <div style={{ fontSize: '11px', fontWeight: 700, color: 'rgba(255,255,255,.4)', marginBottom: '12px', textTransform: 'uppercase', letterSpacing: '.5px' }}>
                Quy trình từ Dữ liệu đến Quyết định
              </div>
              <div className="ic-flow">
                <div className="icf"><div className="icf-n">1</div><div className="icf-l">RAW DATA<br />Hóa đơn, ERP</div></div>
                <div className="icf"><div className="icf-n">2</div><div className="icf-l">AI ANALYSIS<br />Spark · ML</div></div>
                <div className="icf"><div className="icf-n" style={{ background: 'var(--teal)' }}>3</div><div className="icf-l">INSIGHT<br />Báo cáo & Alert</div></div>
              </div>
              <div style={{ marginTop: '12px', paddingTop: '12px', borderTop: '1px solid rgba(255,255,255,.07)', fontSize: '12px', color: 'rgba(255,255,255,.4)' }}>
                → Hành động chiến lược · Tối ưu dòng tiền
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* CUSTOMERS */}
      <section className="cust-section" id="customers">
        <div className="cust-inner">
          <div className="cust-hdr">
            <div className="sec-eyebrow">Khách hàng</div>
            <div className="sec-title">Khách hàng tiêu biểu &amp; <span>Hiệu quả thực tế</span></div>
            <p className="sec-desc" style={{ margin: '0 auto', textAlign: 'center' }}>Được tin dùng bởi các doanh nghiệp hàng đầu tại Việt Nam</p>
          </div>
          <div className="cust-grid">
            <div className="cust-card">
              <div className="cust-banner" style={{ background: 'linear-gradient(135deg,#0b1d35,#1d4ed8)' }}>
                <svg className="cust-wave" viewBox="0 0 400 80" preserveAspectRatio="none">
                  <path d="M0,40 C100,0 200,80 400,40 L400,80 L0,80 Z" fill="#fff" />
                </svg>
                <div className="cust-c"><div className="cust-av">P</div><h3>PHƯƠNG BẮC</h3></div>
              </div>
              <div className="cust-body">
                <div className="cust-ind">Vật liệu xây dựng</div>
                <div className="cust-name">Công ty TNHH VLXD Phương Bắc</div>
                <div className="cust-kpi">↑ Tăng hiệu quả thu hồi 35%</div>
              </div>
            </div>
            <div className="cust-card">
              <div className="cust-banner" style={{ background: 'linear-gradient(135deg,#065f46,#10b981)' }}>
                <svg className="cust-wave" viewBox="0 0 400 80" preserveAspectRatio="none">
                  <path d="M0,40 C100,0 200,80 400,40 L400,80 L0,80 Z" fill="#fff" />
                </svg>
                <div className="cust-c"><div className="cust-av">M</div><h3>Minh Khuê Group</h3></div>
              </div>
              <div className="cust-body">
                <div className="cust-ind">Tập đoàn đa ngành</div>
                <div className="cust-name">Minh Khuê Group</div>
                <div className="cust-kpi">↓ Giảm 25% nợ quá hạn · Tăng tốc 2x</div>
              </div>
            </div>
            <div className="cust-card">
              <div className="cust-banner" style={{ background: 'linear-gradient(135deg,#78350f,#f59e0b)' }}>
                <svg className="cust-wave" viewBox="0 0 400 80" preserveAspectRatio="none">
                  <path d="M0,40 C100,0 200,80 400,40 L400,80 L0,80 Z" fill="#fff" />
                </svg>
                <div className="cust-c"><div className="cust-av">S</div><h3>SV PAN</h3></div>
              </div>
              <div className="cust-body">
                <div className="cust-ind">Sản xuất &amp; Phân phối</div>
                <div className="cust-name">SV Pan</div>
                <div className="cust-kpi">↑ Đẩy nhanh sản xuất &amp; thu hồi</div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* SOLUTIONS */}
      <section className="sol-section" id="solutions">
        <div className="sol-inner">
          <div className="sol-hdr">
            <div className="sec-eyebrow">Giải pháp chuyên biệt</div>
            <div className="sec-title">Tối Ưu Hóa Rủi Ro <span>Theo Từng Ngành</span></div>
            <p className="sec-desc" style={{ margin: '0 auto', textAlign: 'center' }}>FIAM kết hợp dữ liệu AI và kiến thức chuyên sâu để giải quyết bài toán nợ quá hạn cho doanh nghiệp dẫn đầu.</p>
          </div>
          <div className="sol-grid">
            <div className="sol-card">
              <div className="sol-text">
                <div className="sol-tag">Bán lẻ (Retail)</div>
                <h3>Chấm điểm nhà phân phối thời gian thực</h3>
                <p>Quản lý hàng nghìn giao dịch nhỏ lẻ, công nợ gối đầu và rủi ro từ sức mua đột ngột giảm.</p>
                <div className="sol-check">
                  <svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg>
                  Tự động hóa hạn mức tín dụng · Giảm 35% nợ xấu
                </div>
              </div>
              <div className="sol-img">
                <img src="https://images.unsplash.com/photo-1441986300917-64674bd600d8?w=400&q=75" alt="Retail" />
              </div>
            </div>
            <div className="sol-card feat">
              <div className="sol-text">
                <div className="sol-tag">Sản xuất (Manufacturing)</div>
                <h3>Theo dõi rủi ro toàn bộ chuỗi cung ứng</h3>
                <p>Vốn lưu động lớn và chu kỳ dài. Một mắt xích nợ quá hạn có thể đình trệ toàn bộ dây chuyền.</p>
                <div className="sol-metrics">
                  <div className="sol-m"><div className="mv">92%</div><div className="ml">Độ chính xác</div></div>
                  <div className="sol-m"><div className="mv">40%</div><div className="ml">Giảm DSO</div></div>
                </div>
              </div>
              <div className="sol-img">
                <img src="https://images.unsplash.com/photo-1581091226825-a6a2a5aee158?w=400&q=75" alt="Manufacturing" />
              </div>
            </div>
            <div className="sol-card">
              <div className="sol-text">
                <div className="sol-tag">Logistics</div>
                <h3>Tự động hóa nhắc nợ thông minh</h3>
                <p>Phí lưu kho và vận chuyển chồng chất tạo ra các khoản nợ khó đòi xuyên biên giới.</p>
                <div className="sol-check">
                  <svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg>
                  Giảm tỷ lệ nợ xấu Logistics 35% trong 6 tháng
                </div>
              </div>
              <div className="sol-img">
                <img src="https://images.unsplash.com/photo-1586528116311-ad8dd3c8310d?w=400&q=75" alt="Logistics" />
              </div>
            </div>
            <div className="sol-card">
              <div className="sol-text">
                <div className="sol-tag">Năng lượng (Energy)</div>
                <h3>Dự báo rủi ro hợp đồng dài hạn</h3>
                <p>Hợp đồng giá trị lớn, biến động thị trường ảnh hưởng trực tiếp đến khả năng thanh toán đối tác.</p>
                <div className="sol-check">
                  <svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg>
                  Dự báo rủi ro 60 ngày cho tập đoàn năng lượng lớn
                </div>
              </div>
              <div className="sol-img">
                <img src="https://images.unsplash.com/photo-1473341304170-971dccb5ac1e?w=400&q=75" alt="Energy" />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* WHY */}
      <section className="why-section">
        <div className="why-inner">
          <div className="why-lbl">Tại sao chọn chúng tôi?</div>
          <div className="why-title">Hơn cả một phần mềm,<br />đó là một Hệ tư duy Quản trị.</div>
          <div className="why-grid">
            <div className="why-item">
              <div className="why-icon" style={{ background: 'var(--teal-light)' }}>
                <svg stroke="var(--teal3)" viewBox="0 0 24 24"><path d="M22 12h-4l-3 9L9 3l-3 9H2" /></svg>
              </div>
              <h4>Dữ liệu Tập trung</h4>
              <p>Hợp nhất dữ liệu từ Excel, ERP vào một bảng điều khiển rủi ro duy nhất với pipeline Spark tự động.</p>
            </div>
            <div className="why-item">
              <div className="why-icon" style={{ background: 'var(--teal-light)' }}>
                <svg stroke="var(--teal2)" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3" /><path d="M12 1v4M12 19v4M4.22 4.22l2.83 2.83M16.95 16.95l2.83 2.83M1 12h4M19 12h4" /></svg>
              </div>
              <h4>Trí tuệ Nhân tạo</h4>
              <p>Phát hiện sớm các dấu hiệu khủng hoảng tài chính của đối tác trước khi nó trở thành nợ xấu.</p>
            </div>
            <div className="why-item">
              <div className="why-icon" style={{ background: 'var(--teal-light)' }}>
                <svg stroke="var(--teal)" viewBox="0 0 24 24"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /></svg>
              </div>
              <h4>Tuân thủ &amp; Bảo mật</h4>
              <p>Đảm bảo mọi hoạt động nhắc nợ và thu hồi tuân thủ nghiêm ngặt chuẩn mực đạo đức và pháp lý.</p>
            </div>
          </div>
        </div>
      </section>

      {/* CTA */}
      <div className="cta-section">
        <div className="cta-inner">
          <h2>Sẵn sàng bảo vệ<br />doanh nghiệp của bạn?</h2>
          <p>Tham gia cùng hàng trăm doanh nghiệp đang dùng FIAM để bảo vệ lợi nhuận và tăng trưởng bền vững.</p>
          <div className="cta-btns">
            <a href="#contact" className="btn-cp">Bắt đầu miễn phí</a>
            <a href="#features" className="btn-cg">Liên hệ chuyên gia</a>
          </div>
        </div>
      </div>

      {/* CONTACT */}
      <section className="contact-section" id="contact">
        <div className="contact-inner">
          <div className="cl">
            <div className="cl-tag">📍 Liên hệ với chúng tôi</div>
            <h2>Dùng thử FIAM<br /><span>hoàn toàn miễn phí</span></h2>
            <p>FIAM giúp doanh nghiệp tự động phân tích rủi ro công nợ, dự báo dòng tiền và ưu tiên thu hồi — không cần cài đặt, bắt đầu trong 2 phút.</p>
            <div className="cl-checks">
              <div className="clc"><div className="clc-d"><svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg></div>Tự động phát hiện khách hàng rủi ro cao</div>
              <div className="clc"><div className="clc-d"><svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg></div>AI giải thích lý do rủi ro từng khách hàng (SHAP)</div>
              <div className="clc"><div className="clc-d"><svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg></div>Dashboard 6 trang trực quan, dễ sử dụng</div>
              <div className="clc"><div className="clc-d"><svg viewBox="0 0 24 24"><polyline points="20 6 9 17 4 12" /></svg></div>Export báo cáo PDF / Excel tự động</div>
            </div>
          </div>
          <div className="cf">
            <h3>Nhận tư vấn miễn phí</h3>
            <p>Điền thông tin — chúng tôi sẽ liên hệ trong 24h</p>
            <div className="form-row">
              <div className="fg"><label className="fl">Họ và tên <sup>*</sup></label><input className="fi-input" type="text" placeholder="Nguyễn Văn A" /></div>
              <div className="fg"><label className="fl">Số điện thoại <sup>*</sup></label><input className="fi-input" type="tel" placeholder="0912 345 678" /></div>
            </div>
            <div className="fg"><label className="fl">Email doanh nghiệp</label><input className="fi-input" type="email" placeholder="example@company.com" /></div>
            <div className="fg"><label className="fl">Tên công ty <sup>*</sup></label><input className="fi-input" type="text" placeholder="Công ty TNHH..." /></div>
            <div className="fg"><label className="fl">Lĩnh vực quan tâm</label><input className="fi-input" type="text" placeholder="Phân tích rủi ro công nợ..." /></div>
            <button className="btn-form">Nhận tư vấn miễn phí →</button>
            <div className="form-note">Miễn phí · Không cần thẻ tín dụng · Hủy bất cứ lúc nào</div>
          </div>
        </div>
      </section>

      {/* FOOTER */}
      <footer>
        <div className="footer-top">
          <div className="footer-inner-top">
            <div className="footer-brand-col">
              <div className="footer-brand">
                <div className="nav-icon-wrap" style={{ width: '36px', height: '36px', background: 'var(--teal)', borderRadius: '10px', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#fff" strokeWidth="2"><path d="M12 2L2 7l10 5 10-5-10-5zM2 17l10 5 10-5M2 12l10 5 10-5" /></svg>
                </div>
                <div>
                  <div style={{ fontSize: '16px', fontWeight: 900, color: 'var(--text)' }}>FIAM</div>
                  <div style={{ fontSize: '10px', color: 'var(--muted)' }}>Financial Analytics Platform</div>
                </div>
              </div>
              <p className="footer-about">Hệ thống phân tích rủi ro công nợ tự động, giúp doanh nghiệp bảo vệ dòng tiền với công nghệ AI tiên tiến.</p>
              <div className="footer-contact-list">
                <div className="footer-contact-item">📧 <a href="mailto:contact@fiam.vn">contact@fiam.vn</a></div>
                <div className="footer-contact-item">📞 <a href="tel:19001234">1900 1234</a></div>
                <div className="footer-contact-item">🌐 <a href="#">https://fiam.vn</a></div>
              </div>
            </div>
            <div className="footer-link-col">
              <div className="footer-col-title">Công ty</div>
              <a href="#">Về FIAM</a>
              <a href="#">Tin tức</a>
              <a href="#">Tuyển dụng</a>
              <a href="#">Hợp tác</a>
              <a href="#contact">Liên hệ</a>
            </div>
            <div className="footer-link-col">
              <div className="footer-col-title">Sản phẩm</div>
              <a href="#features">AI Risk Scoring</a>
              <a href="#features">SHAP Explainability</a>
              <a href="#features">Smart Collection</a>
              <a href="#features">Dashboard</a>
            </div>
            <div className="footer-link-col">
              <div className="footer-col-title">Liên kết</div>
              <a href="#">Facebook</a>
              <a href="#">Youtube</a>
              <a href="#">LinkedIn</a>
              <a href="#">Zalo</a>
              <a href="#">Chính sách bảo mật</a>
            </div>
          </div>
        </div>
        <div className="footer-bottom">
          <div className="footer-bottom-inner">
            <div className="footer-copy">© 2025 FIAM JSC. All rights reserved.</div>
            <div className="footer-socials">
              <a href="#" className="social-btn-foot" style={{ background: '#1877f2' }}>f</a>
              <a href="#" className="social-btn-foot" style={{ background: '#ff0000' }}>▶</a>
              <a href="#" className="social-btn-foot" style={{ background: '#0077b5' }}>in</a>
              <a href="#" className="social-btn-foot" style={{ background: '#00b0f5' }}>z</a>
            </div>
            <div className="footer-policy"><a href="#">Chính sách bảo vệ dữ liệu cá nhân</a></div>
          </div>
        </div>
      </footer>
    </div>
  );
}