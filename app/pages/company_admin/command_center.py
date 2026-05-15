import streamlit as st

from utils import load_dashboard, fmt_vnd, fmt_pct, get_latest


ONBOARDING_STEPS = [
    ("sales_uploaded",   "Upload dữ liệu bán hàng",   "📦"),
    ("payment_uploaded", "Upload dữ liệu thanh toán",  "💳"),
    ("master_uploaded",  "Upload dữ liệu khách hàng",  "👥"),
    ("data_verified",    "Xác thực dữ liệu",           "✅"),
    ("mart_created",     "Chạy AI pipeline",            "⚡"),
    ("dashboard_on",     "Kích hoạt dashboard AI",      "🚀"),
]

AI_UNLOCKS = [
    ("🎯", "Phát hiện rủi ro",       "AI phân loại khách hàng theo mức độ rủi ro thu hồi nợ."),
    ("⏰", "Cảnh báo quá hạn",       "Danh sách khách hàng sắp hoặc đã quá hạn thanh toán."),
    ("📈", "Dự báo doanh thu",       "Dự báo dòng tiền 30–90 ngày dựa trên lịch sử thanh toán."),
    ("💬", "Gợi ý thu hồi AI",       "AI đề xuất thứ tự ưu tiên và cách xử lý từng khách hàng."),
    ("👥", "Phân khúc khách hàng",   "Nhóm khách hàng theo hành vi thanh toán."),
    ("📊", "Báo cáo tự động",        "Xuất báo cáo công nợ, rủi ro, dự báo theo định kỳ."),
]


def render_command_center():
    company = st.session_state.get("company", {})
    company_id = st.session_state.get("company_id", "")
    company_name = company.get("name", "Workspace của bạn") if isinstance(company, dict) else "Workspace của bạn"
    company_type = company.get("company_type", "client") if isinstance(company, dict) else "client"

    _render_context_banner(company_name, company_type)

    tenant = None
    if company_id:
        try:
            from tenant_workspace import sync_tenant_record_from_disk
            tenant = sync_tenant_record_from_disk(str(company_id))
        except Exception:
            pass

    is_active = tenant is not None and tenant.get("tenant_status") == "ACTIVE"

    if not is_active:
        _render_onboarding(company_name, tenant)
    else:
        df = load_dashboard()
        _render_dashboard(company_name, df)


def _render_context_banner(company_name: str, company_type: str):
    """One-line banner that tells the user exactly which workspace context they are in."""
    dismissed_key = f"ctx_banner_dismissed_{company_type}"
    if st.session_state.get(dismissed_key):
        return
    if company_type == "owner":
        color, icon, title, desc = (
            "#0d9373", "🏠",
            "Không gian làm việc nội bộ",
            f"Bạn đang ở <b>{company_name}</b> — đây là công ty của bạn. "
            "Từ đây bạn quản lý toàn bộ hệ thống và các công ty khách hàng.",
        )
    else:
        color, icon, title, desc = (
            "#b45309", "🏢",
            "Workspace khách hàng",
            f"Bạn đang xem <b>{company_name}</b> — đây là công ty khách hàng. "
            "Dữ liệu, pipeline và báo cáo ở đây hoàn toàn tách biệt với workspace nội bộ của bạn.",
        )
    col_text, col_close = st.columns([10, 1])
    with col_text:
        st.markdown(
            f'<div style="padding:10px 14px;border-left:4px solid {color};'
            f'background:rgba(255,255,255,0.04);border-radius:6px;margin-bottom:12px;">'
            f'<span style="font-weight:700;color:{color};">{icon} {title}</span>'
            f'<span style="color:rgba(255,255,255,0.65);font-size:13px;"> — {desc}</span></div>',
            unsafe_allow_html=True,
        )
    with col_close:
        if st.button("✕", key=f"close_ctx_banner_{company_type}", help="Ẩn thông báo này"):
            st.session_state[dismissed_key] = True
            st.rerun()


def _nav_to(page):
    role = st.session_state.get("role", "CompanyAdmin")
    st.session_state[f"{role}_page"] = page
    st.rerun()


def _render_onboarding(company_name, tenant):
    onboarding = (tenant or {}).get("onboarding", {})
    done = sum(1 for k, _, _ in ONBOARDING_STEPS if onboarding.get(k, False))
    total_steps = len(ONBOARDING_STEPS)
    pct = int(done / total_steps * 100) if total_steps else 0

    pct_color = "#0bbf8a" if pct == 100 else "#f59e0b" if pct > 0 else "#94a3b8"

    # ── Hero ──
    st.markdown(f"""
    <div style="background: linear-gradient(135deg, #0F172A 0%, #0d2d45 100%);
         border-radius: 20px; padding: 40px 48px; margin-bottom: 28px; color: white;">
        <div style="display: flex; align-items: flex-start;
             justify-content: space-between; gap: 32px; flex-wrap: wrap;">
            <div style="flex: 1; min-width: 260px;">
                <div style="font-size: 11px; font-weight: 800; color: #475569;
                     text-transform: uppercase; letter-spacing: 0.12em; margin-bottom: 10px;">
                    FIAM · AI Workspace
                </div>
                <div style="font-size: 26px; font-weight: 900; margin-bottom: 10px;
                     line-height: 1.25;">
                    Chào mừng, {company_name}
                </div>
                <div style="font-size: 14px; color: rgba(255,255,255,0.58);
                     line-height: 1.75; margin-bottom: 0;">
                    Workspace chưa có dữ liệu. Upload file kế toán để AI bắt đầu phân tích
                    rủi ro, dự báo doanh thu và phát hiện công nợ quá hạn tự động.
                </div>
            </div>
            <div style="text-align: right; min-width: 120px; padding-top: 4px;">
                <div style="font-size: 11px; color: #475569; margin-bottom: 4px;">
                    Tiến trình khởi tạo
                </div>
                <div style="font-size: 40px; font-weight: 900; color: {pct_color};
                     line-height: 1;">
                    {pct}%
                </div>
                <div style="font-size: 11px; color: #475569; margin-top: 2px;">
                    {done} / {total_steps} bước
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # ── CTAs ──
    _c1, _c2, _ = st.columns([2, 2, 3])
    with _c1:
        if st.button("📤  Upload dữ liệu →", type="primary", use_container_width=True):
            _nav_to("Upload dữ liệu")
    with _c2:
        if st.button("⚙️  Trạng thái pipeline", use_container_width=True):
            _nav_to("Trạng thái xử lý")

    st.markdown("<div style='height:24px'></div>", unsafe_allow_html=True)

    # ── Checklist + AI unlocks ──
    col_check, col_ai = st.columns([1, 1])

    with col_check:
        st.markdown("""
        <div style="background:white;border-radius:16px;padding:24px 28px;
             border:1px solid #e2e8f0;box-shadow:0 1px 3px rgba(15,23,42,0.06);">
            <div style="font-size:13px;font-weight:900;color:#0f172a;margin-bottom:16px;">
                Tiến trình khởi tạo workspace
            </div>
        """, unsafe_allow_html=True)

        for key, label, icon in ONBOARDING_STEPS:
            done_step = bool(onboarding.get(key, False))
            check = "✓" if done_step else "○"
            dot_bg = "#dcfce7" if done_step else "#f8fafc"
            dot_color = "#0bbf8a" if done_step else "#cbd5e1"
            text_color = "#0f172a" if done_step else "#94a3b8"
            weight = "700" if done_step else "500"
            st.markdown(f"""
            <div style="display:flex;align-items:center;gap:12px;padding:9px 0;
                 border-bottom:1px solid #f8fafc;">
                <div style="width:28px;height:28px;border-radius:50%;
                     background:{dot_bg};color:{dot_color};
                     display:flex;align-items:center;justify-content:center;
                     font-size:12px;font-weight:900;flex-shrink:0;">
                    {check}
                </div>
                <div style="font-size:13px;font-weight:{weight};color:{text_color};">
                    {icon} &nbsp;{label}
                </div>
            </div>
            """, unsafe_allow_html=True)

        st.markdown("</div>", unsafe_allow_html=True)

    with col_ai:
        st.markdown("""
        <div style="background:white;border-radius:16px;padding:24px 28px;
             border:1px solid #e2e8f0;box-shadow:0 1px 3px rgba(15,23,42,0.06);">
            <div style="font-size:13px;font-weight:900;color:#0f172a;margin-bottom:4px;">
                AI mở khóa sau khi kích hoạt
            </div>
            <div style="font-size:11px;color:#94a3b8;margin-bottom:16px;">
                Upload đủ dữ liệu → AI pipeline → Workspace active
            </div>
        """, unsafe_allow_html=True)

        for icon, title, desc in AI_UNLOCKS:
            st.markdown(f"""
            <div style="display:flex;align-items:flex-start;gap:12px;padding:10px 0;
                 border-bottom:1px solid #f8fafc;">
                <div style="width:36px;height:36px;border-radius:10px;background:#f1f5f9;
                     display:flex;align-items:center;justify-content:center;
                     font-size:16px;flex-shrink:0;">
                    {icon}
                </div>
                <div>
                    <div style="font-size:13px;font-weight:700;color:#0f172a;">{title}</div>
                    <div style="font-size:11px;color:#64748b;line-height:1.5;margin-top:1px;">{desc}</div>
                </div>
            </div>
            """, unsafe_allow_html=True)

        st.markdown("</div>", unsafe_allow_html=True)


def _render_dashboard(company_name, df):
    if df is None or df.empty:
        st.warning("Chưa có dữ liệu dashboard. Hệ thống đang xử lý hoặc chưa upload.")
        return

    try:
        latest = get_latest(df)
    except Exception:
        latest = (
            df.sort_values("month").groupby("customer_id").last().reset_index()
            if "month" in df.columns and "customer_id" in df.columns
            else df
        )

    if latest is None or latest.empty:
        st.warning("Không có dữ liệu gần nhất.")
        return

    # ── Page header ──
    st.markdown(f"""
    <div style="margin-bottom:24px;">
        <div style="font-size:11px;font-weight:800;color:#94a3b8;
             text-transform:uppercase;letter-spacing:0.1em;margin-bottom:4px;">
            AI Command Center
        </div>
        <div style="font-size:22px;font-weight:900;color:#0f172a;">{company_name}</div>
    </div>
    """, unsafe_allow_html=True)

    # ── KPIs ──
    total_revenue = latest["total_sales"].sum() if "total_sales" in latest.columns else 0
    total_receivable = latest["collection_gap"].sum() if "collection_gap" in latest.columns else 0
    overdue_ratio = (
        float((latest["collection_gap"] > 0).mean())
        if "collection_gap" in latest.columns
        else 0.0
    )
    if "risk_probability" in latest.columns:
        high_risk = int((latest["risk_probability"] > 0.7).sum())
    elif "risk_score_100" in latest.columns:
        high_risk = int((latest["risk_score_100"] > 70).sum())
    else:
        high_risk = 0

    kpi_cards = [
        ("Doanh thu",     fmt_vnd(total_revenue),     "#0f172a"),
        ("Tổng công nợ",  fmt_vnd(total_receivable),  "#dc2626"),
        ("% Quá hạn",     fmt_pct(overdue_ratio),     "#f59e0b"),
        ("KH rủi ro cao", str(high_risk),              "#7c3aed"),
    ]
    kpi_cols = st.columns(4)
    for col, (label, value, color) in zip(kpi_cols, kpi_cards):
        with col:
            st.markdown(f"""
            <div style="background:white;border-radius:14px;padding:20px 22px;
                 border:1px solid #e2e8f0;box-shadow:0 1px 3px rgba(15,23,42,0.06);">
                <div style="font-size:11px;color:#94a3b8;font-weight:700;
                     text-transform:uppercase;margin-bottom:8px;">{label}</div>
                <div style="font-size:22px;font-weight:900;color:{color};">{value}</div>
            </div>
            """, unsafe_allow_html=True)

    st.markdown("<div style='height:20px'></div>", unsafe_allow_html=True)

    # ── Charts ──
    col_trend, col_risk = st.columns([3, 2])

    with col_trend:
        st.markdown("""
        <div style="font-size:13px;font-weight:800;color:#0f172a;margin-bottom:10px;">
            📈 Xu hướng công nợ
        </div>
        """, unsafe_allow_html=True)
        if "month" in df.columns and "collection_gap" in df.columns:
            trend = df.groupby("month")["collection_gap"].sum().reset_index()
            st.line_chart(trend, x="month", y="collection_gap", use_container_width=True)
        else:
            st.info("Không có dữ liệu xu hướng.")

    with col_risk:
        st.markdown("""
        <div style="font-size:13px;font-weight:800;color:#0f172a;margin-bottom:10px;">
            ⚠️ Top KH rủi ro cao
        </div>
        """, unsafe_allow_html=True)
        risk_col = (
            "risk_probability" if "risk_probability" in latest.columns
            else "risk_score_100" if "risk_score_100" in latest.columns
            else None
        )
        if risk_col:
            top_risk = latest.sort_values(risk_col, ascending=False).head(5)
            show_cols = (
                ["customer_id", risk_col]
                + (["collection_gap"] if "collection_gap" in top_risk.columns else [])
            )
            st.dataframe(top_risk[show_cols], use_container_width=True, hide_index=True)
        else:
            st.info("Không có dữ liệu rủi ro.")

    st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)

    # ── AI Summary ──
    st.markdown(f"""
    <div style="background:linear-gradient(135deg,#ede9fe 0%,#e0f2fe 100%);
         border-radius:14px;padding:20px 24px;border:1px solid #ddd6fe;">
        <div style="font-size:11px;font-weight:800;color:#7c3aed;
             text-transform:uppercase;letter-spacing:0.08em;margin-bottom:8px;">
            🤖 AI Insight
        </div>
        <div style="font-size:14px;color:#0f172a;line-height:1.75;">
            Tổng công nợ hiện tại <b>{fmt_vnd(total_receivable)}</b>,
            tỷ lệ quá hạn <b>{fmt_pct(overdue_ratio)}</b>.
            Có <b>{high_risk} khách hàng</b> được AI xếp loại rủi ro cao — cần ưu tiên xử lý.
            Xem chi tiết tại <b>Rủi ro khách hàng</b>.
        </div>
    </div>
    """, unsafe_allow_html=True)
