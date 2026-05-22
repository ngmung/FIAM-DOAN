"""
Trang Tổng quan — Risk Intelligence Dashboard

Quy tắc:
- Không chế số liệu.
- Nếu chưa có dữ liệu CSV/model/benchmark thì hiển thị 0 hoặc "—".
- Nếu df rỗng thì hiển thị empty state.
- KPI/chart tự cập nhật khi dashboard.csv có dữ liệu.
"""

import re as _re
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from auth import get_connection


# ═══════════════════════════════════════════════════════════
# MARKDOWN HELPER
# ═══════════════════════════════════════════════════════════
def _md(html):
    """Render HTML qua st.markdown, tự strip leading whitespace mỗi dòng."""
    cleaned = _re.sub(r"^[ \t]+", "", html, flags=_re.MULTILINE)
    st.markdown(cleaned, unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════
# DATA FROM MYSQL
# ═══════════════════════════════════════════════════════════
@st.cache_data(ttl=60)
def get_system_stats():
    """Thống kê thật từ DB."""
    conn = get_connection()
    if not conn:
        return {
            "companies": 0,
            "users": 0,
            "pending": 0,
            "customers_registered": 0,
        }

    try:
        cursor = conn.cursor(dictionary=True)

        cursor.execute("SELECT COUNT(*) as cnt FROM companies WHERE status='active'")
        total_companies = cursor.fetchone()["cnt"]

        cursor.execute("SELECT COUNT(*) as cnt FROM users WHERE status='active'")
        total_users = cursor.fetchone()["cnt"]

        cursor.execute("SELECT COUNT(*) as cnt FROM users WHERE status='pending'")
        pending_users = cursor.fetchone()["cnt"]

        cursor.execute("""
            SELECT COALESCE(SUM(customers), 0) as total
            FROM companies
            WHERE status='active'
        """)
        customers_registered = cursor.fetchone()["total"]

        return {
            "companies": total_companies,
            "users": total_users,
            "pending": pending_users,
            "customers_registered": customers_registered,
        }

    except Exception:
        return {
            "companies": 0,
            "users": 0,
            "pending": 0,
            "customers_registered": 0,
        }
    finally:
        conn.close()


@st.cache_data(ttl=60)
def get_last_audit_time():
    """Lấy thời gian hoạt động gần nhất từ audit_log."""
    conn = get_connection()
    if not conn:
        return None

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT MAX(created_at) FROM audit_log")
        row = cursor.fetchone()
        return row[0] if row else None
    except Exception:
        return None
    finally:
        conn.close()


# ═══════════════════════════════════════════════════════════
# HELPERS
# ═══════════════════════════════════════════════════════════
def _humanize_time_ago(dt):
    if not dt:
        return "Chưa có"

    try:
        now = datetime.now()
        diff = now - dt
        seconds = int(diff.total_seconds())

        if seconds < 60:
            return "Vừa xong"
        if seconds < 3600:
            return f"{seconds // 60} phút trước"
        if seconds < 86400:
            return f"{seconds // 3600} giờ trước"

        days = seconds // 86400
        return f"{days} ngày trước"
    except Exception:
        return "—"


def _fmt_vnd(v):
    try:
        v = float(v)
        if abs(v) >= 1e9:
            return f"{v / 1e9:.2f} tỷ"
        if abs(v) >= 1e6:
            return f"{v / 1e6:.1f} tr"
        return f"{v:,.0f}"
    except Exception:
        return "—"


def _empty_chart_box(icon, title, msg, height=280):
    _md(f"""
    <div style="height:{height}px;display:flex;align-items:center;justify-content:center;
         background:#fafbfc;border-radius:8px;border:1px dashed #e5e7eb;">
        <div class="empty-state">
            <div class="empty-state-icon">{icon}</div>
            <div class="empty-state-title">{title}</div>
            <div class="empty-state-msg">{msg}</div>
        </div>
    </div>
    """)


def _kpi_card(color_class, icon, icon_color, label, value, trend_text, trend_class, sub):
    if trend_text and trend_text != "—":
        trend_html = f'<div class="kpi-trend {trend_class}">{trend_text}</div>'
    else:
        trend_html = '<div class="kpi-trend neutral">—</div>'

    return f"""
    <div class="kpi-card {color_class}">
        <div class="kpi-head">
            <div class="kpi-icon {icon_color}">{icon}</div>
            {trend_html}
        </div>
        <div class="kpi-label">{label}</div>
        <div class="kpi-value">{value}</div>
        <div class="kpi-sub">{sub}</div>
    </div>
    """


def _safe_latest(df):
    try:
        from utils import get_latest
        return get_latest(df)
    except Exception:
        return pd.DataFrame()


def _load_benchmark_safe():
    try:
        from utils import load_benchmark
        bench = load_benchmark()
        return bench if isinstance(bench, dict) else {}
    except Exception:
        return {}


def _model_values():
    """
    Đọc model metric từ:
    1. benchmark_results.json (nếu có AUC/RMSE)
    2. Metadata các file *.json trong thư mục models/ (fallback)
    """
    bench = _load_benchmark_safe()

    # Thử đọc từ model metadata
    try:
        from utils import load_model_meta
        meta = load_model_meta()
    except Exception:
        meta = {}

    # Lấy AUC: ưu tiên benchmark, sau đó metadata
    auc = bench.get("auc") or bench.get("AUC") or meta.get("auc")
    rmse = bench.get("rmse") or bench.get("RMSE") or meta.get("rmse")

    # Tên model
    risk_model = (
        bench.get("risk_model")
        or bench.get("model_name")
        or meta.get("risk_model_type")
        or meta.get("risk_model_name")
    )
    forecast_model = bench.get("forecast_model") or meta.get("forecast_model")

    # Thuật toán giải thích
    explain_algo = (
        bench.get("explain_algo")
        or bench.get("explainability")
        or meta.get("explain_algo")
    )

    # Thời gian train
    last_train = (
        bench.get("last_train")
        or bench.get("trained_at")
        or meta.get("last_train")
    )

    has_real_metric = auc is not None or rmse is not None

    if not has_real_metric:
        return {
            "has_model": False,
            "risk_model": "—",
            "auc": "—",
            "forecast_model": "—",
            "rmse": "—",
            "explain_algo": "—",
            "last_train": "Chưa huấn luyện",
        }

    # Format AUC đẹp (3 chữ số thập phân)
    if isinstance(auc, (int, float)):
        auc_str = f"{auc:.3f}"
    else:
        auc_str = str(auc) if auc else "—"

    if isinstance(rmse, (int, float)):
        rmse_str = f"{rmse:.3f}"
    else:
        rmse_str = str(rmse) if rmse else "—"

    return {
        "has_model": True,
        "risk_model": risk_model or "—",
        "auc": auc_str,
        "forecast_model": forecast_model or "—",
        "rmse": rmse_str,
        "explain_algo": explain_algo or "—",
        "last_train": last_train or "Đã huấn luyện",
    }

def _render_page_header(title, subtitle, last_update_str):
    _md(f"""
    <div class="page-title-wrap">
        <div>
            <div class="page-title">{title}</div>
            <div class="page-subtitle">{subtitle}</div>
        </div>
        <div class="page-right-meta">
            <div class="chip">⏱ Cập nhật: {last_update_str}</div>
        </div>
    </div>
    """)


def _render_model_performance():
    model = _model_values()

    dot_cls = "" if model["has_model"] else "gray"
    status_txt = "Hoạt động" if model["has_model"] else "Chờ dữ liệu"

    _md(f"""
    <div class="model-perf">
        <div class="model-perf-head">📈 Hiệu suất mô hình</div>
        <div class="model-perf-grid">
            <div class="model-perf-item">
                <div class="model-perf-label">Risk Model</div>
                <div class="model-perf-value small">{model["risk_model"]}</div>
                <div class="model-perf-sub"><span class="model-perf-dot {dot_cls}"></span> {status_txt}</div>
            </div>
            <div class="model-perf-item">
                <div class="model-perf-label">AUC</div>
                <div class="model-perf-value">{model["auc"]}</div>
                <div class="model-perf-sub">&nbsp;</div>
            </div>
            <div class="model-perf-item">
                <div class="model-perf-label">Forecast Model</div>
                <div class="model-perf-value small">{model["forecast_model"]}</div>
                <div class="model-perf-sub"><span class="model-perf-dot {dot_cls}"></span> {status_txt}</div>
            </div>
            <div class="model-perf-item">
                <div class="model-perf-label">RMSE</div>
                <div class="model-perf-value">{model["rmse"]}</div>
                <div class="model-perf-sub">&nbsp;</div>
            </div>
            <div class="model-perf-item">
                <div class="model-perf-label">Thuật toán giải thích</div>
                <div class="model-perf-value small">{model["explain_algo"]}</div>
                <div class="model-perf-sub"><span class="model-perf-dot {dot_cls}"></span> {model["last_train"]}</div>
            </div>
        </div>
    </div>
    """)


def _render_revenue_chart(df, title, empty_msg):
    _md('<div class="section-card">')
    _md(f'<div class="section-title">📈 {title}</div>')

    if df is not None and not df.empty and "total_sales" in df.columns and "month" in df.columns:
        try:
            monthly = df.groupby("month")["total_sales"].sum().reset_index()
            monthly = monthly.sort_values("month")

            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=monthly["month"],
                y=monthly["total_sales"],
                mode="lines+markers",
                name="Doanh thu",
                line=dict(color="#2563eb", width=3),
                marker=dict(size=7),
                fill="tozeroy",
                fillcolor="rgba(37,99,235,0.08)",
            ))
            fig.update_layout(
                height=280,
                margin=dict(l=0, r=0, t=10, b=0),
                plot_bgcolor="white",
                paper_bgcolor="white",
                font=dict(family="Be Vietnam Pro", size=11),
                yaxis=dict(title="VNĐ", gridcolor="#f1f5f9"),
                xaxis=dict(gridcolor="#f1f5f9"),
                legend=dict(orientation="h", yanchor="top", y=-0.1),
            )
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
        except Exception:
            _empty_chart_box("📊", "Chưa có dữ liệu doanh thu", "Lỗi khi xử lý dữ liệu biểu đồ")
    else:
        _empty_chart_box("📊", "Chưa có dữ liệu doanh thu", empty_msg)

    _md("</div>")


def _render_risk_distribution(df, title, empty_msg):
    _md('<div class="section-card">')
    _md(f'<div class="section-title">🎯 {title}</div>')

    if df is not None and not df.empty and "risk_score_100" in df.columns:
        try:
            latest = _safe_latest(df)

            if latest.empty:
                _empty_chart_box("🎯", "Chưa có dữ liệu Risk", empty_msg)
            else:
                low = int((latest["risk_score_100"] < 40).sum())
                mid = int(((latest["risk_score_100"] >= 40) & (latest["risk_score_100"] <= 70)).sum())
                high = int((latest["risk_score_100"] > 70).sum())
                total = low + mid + high

                if total > 0:
                    fig = go.Figure(data=[go.Pie(
                        labels=["Thấp", "Trung bình", "Cao"],
                        values=[low, mid, high],
                        hole=0.58,
                        marker=dict(colors=["#16a34a", "#f59e0b", "#dc2626"]),
                        textinfo="label+percent",
                        textfont=dict(size=10, family="Be Vietnam Pro"),
                    )])
                    fig.update_layout(
                        height=280,
                        margin=dict(l=0, r=0, t=10, b=0),
                        showlegend=False,
                        annotations=[dict(
                            text=f"<b>{total}</b><br>KH",
                            x=0.5,
                            y=0.5,
                            font=dict(size=18, color="#0f172a", family="Be Vietnam Pro"),
                            showarrow=False,
                        )],
                    )
                    st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})
                else:
                    _empty_chart_box("🎯", "Chưa có dữ liệu Risk", empty_msg)
        except Exception:
            _empty_chart_box("🎯", "Chưa có dữ liệu Risk", "Lỗi khi xử lý dữ liệu")
    else:
        _empty_chart_box("🎯", "Chưa có dữ liệu Risk", empty_msg)

    _md("</div>")


def _render_pipeline(has_data):
    model = _model_values()
    has_model = model["has_model"]

    steps = [
        ("📥", "Thu thập dữ liệu", "done" if has_data else "pending"),
        ("🧹", "Tiền xử lý", "done" if has_data else "pending"),
        ("🧠", "Huấn luyện mô hình", "done" if has_model else "pending"),
        ("📊", "Đánh giá mô hình", "done" if has_model else "pending"),
        ("🚀", "Triển khai", "done" if has_model else "pending"),
    ]

    pipeline_active = all(state == "done" for _, _, state in steps)
    header_dot_cls = "" if pipeline_active else "gray"
    header_status = "Hoạt động" if pipeline_active else "Chờ dữ liệu"
    header_status_cls = "" if pipeline_active else "gray"

    steps_html = ""
    for icon, label, state in steps:
        cls = "pending" if state == "pending" else ""
        status_txt = "Hoàn thành" if state == "done" else "Chờ dữ liệu"

        steps_html += f"""
        <div class="pipeline-step {cls}">
            <div class="pipeline-step-icon">{icon}</div>
            <div class="pipeline-step-label">{label}</div>
            <div class="pipeline-step-status">{status_txt}</div>
        </div>
        """

    _md(f"""
    <div class="pipeline-box">
        <div class="pipeline-header">
            <div class="pipeline-header-dot {header_dot_cls}"></div>
            <div>
                <div class="pipeline-header-title">ML Pipeline</div>
                <div class="pipeline-header-sub {header_status_cls}">{header_status}</div>
            </div>
        </div>
        <div class="pipeline-steps">
            {steps_html}
        </div>
        <div class="pipeline-action">Xem chi tiết pipeline →</div>
    </div>
    """)


# ═══════════════════════════════════════════════════════════
# SUPERADMIN DASHBOARD
# ═══════════════════════════════════════════════════════════
def render_superadmin():
    stats = get_system_stats()
    last_audit = get_last_audit_time()
    last_update_str = _humanize_time_ago(last_audit)

    try:
        from utils import load_dashboard
        df = load_dashboard()
    except Exception:
        df = pd.DataFrame()

    has_data = df is not None and not df.empty

    customers_analyzed = 0
    high_risk_count = 0

    if has_data:
        latest = _safe_latest(df)
        if not latest.empty:
            if "customer_id" in latest.columns:
                customers_analyzed = int(latest["customer_id"].nunique())
            if "risk_score_100" in latest.columns:
                high_risk_count = int((latest["risk_score_100"] > 70).sum())

    _render_page_header(
        title="Tổng quan",
        subtitle="Hệ thống phân tích rủi ro công nợ bằng Machine Learning",
        last_update_str=last_update_str,
    )

    kpi_html = '<div class="kpi-grid">'

    kpi_html += _kpi_card(
        "red",
        "⚠️",
        "red",
        "Risk Score cao",
        f"{high_risk_count:,}",
        "—",
        "neutral",
        "KH có risk > 70" if has_data else "Chưa có dữ liệu phân tích",
    )

    kpi_html += _kpi_card(
        "blue",
        "👥",
        "blue",
        "Khách hàng phân tích",
        f"{customers_analyzed:,}",
        "—",
        "neutral",
        "Đã chấm điểm AI" if has_data else "Chưa có dữ liệu",
    )

    kpi_html += _kpi_card(
        "",
        "🏢",
        "green",
        "Tổng công ty",
        f"{stats['companies']:,}",
        "—",
        "neutral",
        "Đang hoạt động",
    )

    pending_val = int(stats.get("pending", 0) or 0)
    kpi_html += _kpi_card(
        "purple",
        "👤",
        "purple",
        "Người dùng",
        f"{stats['users']:,}",
        f"+{pending_val}" if pending_val > 0 else "—",
        "up" if pending_val > 0 else "neutral",
        f"{pending_val} chờ duyệt" if pending_val > 0 else "Không có chờ duyệt",
    )

    kpi_html += "</div>"
    _md(kpi_html)

    _render_model_performance()

    col1, col2 = st.columns([1.3, 1])

    with col1:
        _render_revenue_chart(
            df,
            "Dự báo doanh thu toàn hệ thống",
            "Kế toán chưa upload dữ liệu doanh thu. Biểu đồ sẽ tự động hiển thị khi có data.",
        )

    with col2:
        _render_risk_distribution(
            df,
            "Phân bố Risk Score",
            "Model chưa chạy phân tích. Dữ liệu sẽ hiển thị khi pipeline hoàn tất.",
        )

    _render_pipeline(has_data)


# ═══════════════════════════════════════════════════════════
# COMPANY DASHBOARD
# ═══════════════════════════════════════════════════════════
def render_company_dashboard(df):
    company = st.session_state.get("company", {})
    last_audit = get_last_audit_time()
    last_update_str = _humanize_time_ago(last_audit)

    has_data = df is not None and not df.empty

    total_customers = 0
    high_risk = 0
    total_sales = 0
    collection_gap = 0

    if has_data:
        latest = _safe_latest(df)

        if not latest.empty:
            if "customer_id" in latest.columns:
                total_customers = int(latest["customer_id"].nunique())

            if "risk_score_100" in latest.columns:
                high_risk = int((latest["risk_score_100"] > 70).sum())
            elif "is_risky" in latest.columns:
                high_risk = int((latest["is_risky"] == 1).sum())

            if "total_sales" in latest.columns:
                total_sales = float(latest["total_sales"].sum())

            if "collection_gap" in latest.columns:
                collection_gap = float(latest["collection_gap"].sum())

    _render_page_header(
        title="Risk Intelligence — Công ty",
        subtitle=f"{company.get('name', '')} · {company.get('industry', '') or 'Chưa phân loại'}",
        last_update_str=last_update_str,
    )

    kpi_html = '<div class="kpi-grid">'

    kpi_html += _kpi_card(
        "red",
        "⚠️",
        "red",
        "Risk Score cao",
        f"{high_risk:,}",
        "—",
        "neutral",
        "KH có risk > 70" if has_data else "Chưa có dữ liệu",
    )

    kpi_html += _kpi_card(
        "blue",
        "👥",
        "blue",
        "Khách hàng phân tích",
        f"{total_customers:,}",
        "—",
        "neutral",
        "Đã chấm điểm AI" if has_data else "Chưa có dữ liệu",
    )

    kpi_html += _kpi_card(
        "",
        "💰",
        "green",
        "Doanh thu",
        _fmt_vnd(total_sales),
        "—",
        "neutral",
        "Tổng tích lũy" if has_data else "Chưa có dữ liệu",
    )

    kpi_html += _kpi_card(
        "orange",
        "📊",
        "orange",
        "Công nợ",
        _fmt_vnd(collection_gap),
        "—",
        "neutral",
        "Cần thu hồi" if has_data else "Chưa có dữ liệu",
    )

    kpi_html += "</div>"
    _md(kpi_html)

    _render_model_performance()

    col1, col2 = st.columns([1.3, 1])

    with col1:
        _render_revenue_chart(
            df,
            "Doanh thu công ty",
            "Upload dữ liệu để xem biểu đồ doanh thu.",
        )

    with col2:
        _render_risk_distribution(
            df,
            "Phân bố Risk Score",
            "Chờ pipeline chạy để hiển thị Risk Score.",
        )

    _render_pipeline(has_data)


# ═══════════════════════════════════════════════════════════
# ENTRY POINT
# ═══════════════════════════════════════════════════════════
def render(df=None):
    role = st.session_state.get("role", "")

    if role == "SuperAdmin":
        render_superadmin()
    else:
        if df is None:
            df = pd.DataFrame()
        render_company_dashboard(df)