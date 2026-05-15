"""
Trang p03_rui_ro: Rủi ro khách hàng
Sử dụng risk_dashboard_table_v2 với hybrid risk score (ML 20% + Aging 80%).
"""
import streamlit as st
import pandas as pd
import plotly.express as px

from utils import load_dashboard_v2, fmt_vnd


# ============================================================
# Helper functions
# ============================================================
def fmt_days(d):
    """Format days_since_last_payment, gắn label cho '9999' = chưa từng thanh toán."""
    try:
        d = int(d)
        if d >= 9000:
            return "Chưa từng"
        return f"{d} ngày"
    except Exception:
        return "—"


def band_color(band):
    """Màu cho từng band."""
    return {
        "HIGH": "#dc2626",
        "MEDIUM": "#f59e0b",
        "LOW": "#16a34a",
    }.get(str(band).upper(), "#94a3b8")


def render_kpi_cards(df):
    """4 thẻ KPI ở đầu trang."""
    df_with_debt = df[df["aging_total_debt"].fillna(0) > 0]
    total_debt = df_with_debt["aging_total_debt"].sum()
    high_count = int((df["final_risk_band"] == "HIGH").sum())
    p1_count = int(df["suggested_action"].astype(str).str.startswith("P1").sum())

    # Tính DSO ước lượng
    if len(df_with_debt) > 0 and df_with_debt["monthly_avg_revenue"].sum() > 0:
        dso = total_debt / df_with_debt["monthly_avg_revenue"].sum() * 30
    else:
        dso = 0

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(
            f"""<div style="background:#f8fafc;border-radius:8px;padding:16px;">
            <div style="font-size:13px;color:#64748b;margin-bottom:6px;">Tổng dư nợ</div>
            <div style="font-size:22px;font-weight:600;color:#0f172a;">{fmt_vnd(total_debt)}</div>
            <div style="font-size:11px;color:#94a3b8;margin-top:4px;">{len(df_with_debt)} KH có nợ</div>
            </div>""",
            unsafe_allow_html=True
        )
    with c2:
        st.markdown(
            f"""<div style="background:#f8fafc;border-radius:8px;padding:16px;">
            <div style="font-size:13px;color:#64748b;margin-bottom:6px;">HIGH risk</div>
            <div style="font-size:22px;font-weight:600;color:#dc2626;">{high_count}</div>
            <div style="font-size:11px;color:#94a3b8;margin-top:4px;">{high_count/max(len(df),1)*100:.1f}% danh mục</div>
            </div>""",
            unsafe_allow_html=True
        )
    with c3:
        dso_color = "#dc2626" if dso > 90 else "#16a34a"
        st.markdown(
            f"""<div style="background:#f8fafc;border-radius:8px;padding:16px;">
            <div style="font-size:13px;color:#64748b;margin-bottom:6px;">DSO trung bình</div>
            <div style="font-size:22px;font-weight:600;color:#0f172a;">{dso:.0f} ngày</div>
            <div style="font-size:11px;color:{dso_color};margin-top:4px;">Target: ≤ 90 ngày</div>
            </div>""",
            unsafe_allow_html=True
        )
    with c4:
        st.markdown(
            f"""<div style="background:#f8fafc;border-radius:8px;padding:16px;">
            <div style="font-size:13px;color:#64748b;margin-bottom:6px;">Cảnh báo P1</div>
            <div style="font-size:22px;font-weight:600;color:#dc2626;">{p1_count}</div>
            <div style="font-size:11px;color:#94a3b8;margin-top:4px;">Cần liên hệ ngay</div>
            </div>""",
            unsafe_allow_html=True
        )


def render_distribution_chart(df):
    """Biểu đồ phân bố risk band."""
    band_counts = df["final_risk_band"].value_counts().reset_index()
    band_counts.columns = ["band", "count"]
    band_counts = band_counts.set_index("band").reindex(["HIGH", "MEDIUM", "LOW"]).reset_index().fillna(0)

    fig = px.bar(
        band_counts,
        x="count",
        y="band",
        orientation="h",
        color="band",
        color_discrete_map={
            "HIGH": "#dc2626",
            "MEDIUM": "#f59e0b",
            "LOW": "#16a34a",
        },
        text="count"
    )
    fig.update_traces(textposition="outside", textfont_size=12)
    fig.update_layout(
        showlegend=False,
        height=180,
        margin=dict(l=0, r=20, t=10, b=0),
        xaxis_title=None,
        yaxis_title=None,
        plot_bgcolor="white",
    )
    fig.update_xaxes(showgrid=False, showticklabels=False)
    fig.update_yaxes(showgrid=False)
    st.plotly_chart(fig, use_container_width=True)


def render_filters(df):
    """Filter UI - return filtered df."""
    f1, f2, f3 = st.columns([1, 1, 2])

    with f1:
        bands = st.multiselect(
            "Risk band",
            options=["HIGH", "MEDIUM", "LOW"],
            default=["HIGH", "MEDIUM"],
            key="rui_ro_bands"
        )

    with f2:
        debt_filter = st.selectbox(
            "Tình trạng nợ",
            options=["Tất cả", "Có nợ", "Không nợ"],
            index=1,
            key="rui_ro_debt"
        )

    with f3:
        search = st.text_input(
            "Tìm kiếm",
            placeholder="Mã KH, tên KH...",
            key="rui_ro_search",
            label_visibility="collapsed"
        )

    # Apply filters
    out = df.copy()
    if bands:
        out = out[out["final_risk_band"].isin(bands)]

    if debt_filter == "Có nợ":
        out = out[out["aging_total_debt"].fillna(0) > 0]
    elif debt_filter == "Không nợ":
        out = out[out["aging_total_debt"].fillna(0) == 0]

    if search:
        s = search.lower().strip()
        mask = (
            out["customer_code"].astype(str).str.lower().str.contains(s, na=False) |
            out["customer_name"].astype(str).str.lower().str.contains(s, na=False) |
            out["customer_name_std"].astype(str).str.lower().str.contains(s, na=False)
        )
        out = out[mask]

    return out


def render_table(df):
    """Bảng danh sách KH rủi ro."""
    if df.empty:
        st.info("Không có khách hàng nào khớp bộ lọc.")
        return

    # Tạo bảng hiển thị
    display = df.copy()
    display["Mã KH"] = display["customer_code"].astype(str)
    display["Khách hàng"] = display["customer_name"].astype(str).str[:55]
    display["Dư nợ"] = display["aging_total_debt"].apply(fmt_vnd)
    display["Days no pay"] = display["aging_days_since_last_payment"].apply(fmt_days)
    display["ML"] = display["ml_risk_score"].apply(
        lambda x: f"{x:.2f}" if pd.notna(x) else "—"
    )
    display["Aging"] = display["aging_risk_score"].apply(
        lambda x: f"{x:.2f}" if pd.notna(x) else "—"
    )
    display["Final"] = display["final_risk_score"].apply(
        lambda x: f"{x:.2f}" if pd.notna(x) else "—"
    )
    display["Band"] = display["final_risk_band"]
    display["Action"] = display["suggested_action"]

    show_cols = ["Mã KH", "Khách hàng", "Dư nợ", "Days no pay",
                 "ML", "Aging", "Final", "Band", "Action"]

    st.dataframe(
        display[show_cols],
        use_container_width=True,
        hide_index=True,
        height=480,
        column_config={
            "Mã KH": st.column_config.TextColumn(width="small"),
            "Khách hàng": st.column_config.TextColumn(width="large"),
            "Dư nợ": st.column_config.TextColumn(width="small"),
            "Days no pay": st.column_config.TextColumn(width="small"),
            "ML": st.column_config.TextColumn(width="small"),
            "Aging": st.column_config.TextColumn(width="small"),
            "Final": st.column_config.TextColumn(width="small"),
            "Band": st.column_config.TextColumn(width="small"),
            "Action": st.column_config.TextColumn(width="medium"),
        }
    )


def render_detail_panel(df):
    """Panel chi tiết khi chọn 1 KH."""
    customers = df[df["aging_total_debt"].fillna(0) > 0].copy()
    if customers.empty:
        return

    customers = customers.sort_values("final_risk_score", ascending=False)
    options = [
        f"{row.customer_code} — {row.customer_name[:50]} (final: {row.final_risk_score:.2f})"
        for row in customers.itertuples()
    ]

    selected = st.selectbox(
        "Xem chi tiết khách hàng",
        options=["(chọn KH để xem chi tiết)"] + options,
        key="rui_ro_select_kh"
    )

    if selected.startswith("("):
        return

    code = selected.split(" — ")[0]
    row = customers[customers["customer_code"] == code].iloc[0]

    # 2 cột: thông tin + giải thích
    cL, cR = st.columns([1, 1])
    with cL:
        st.markdown("**Thông tin tài chính**")
        st.markdown(
            f"""
- **Tên:** {row['customer_name']}
- **Dư nợ hiện tại:** {fmt_vnd(row['aging_total_debt'])}
- **Doanh thu trung bình/tháng:** {fmt_vnd(row['monthly_avg_revenue']) if pd.notna(row['monthly_avg_revenue']) else '—'}
- **Lần thanh toán cuối:** {row['last_payment_date'].strftime('%d/%m/%Y') if pd.notna(row['last_payment_date']) else 'Chưa từng'}
- **Lần phát sinh hóa đơn cuối:** {row['last_invoice_date'].strftime('%d/%m/%Y') if pd.notna(row['last_invoice_date']) else 'Chưa từng'}
- **Số ngày không thanh toán:** {fmt_days(row['aging_days_since_last_payment'])}
- **Tỷ lệ thu hồi cả kỳ:** {row['aging_lifetime_payment_ratio']:.0%} (nếu có doanh thu)
- **Nợ tương đương:** {row['aging_debt_to_revenue_ratio']:.1f} tháng doanh thu
            """
        )

    with cR:
        st.markdown("**Đánh giá rủi ro**")

        # 3 score bar
        for label, val, base_color in [
            ("ML Score (predictive, weight 20%)", row["ml_risk_score"], "#3b82f6"),
            ("Aging Score (current, weight 80%)", row["aging_risk_score"], "#f59e0b"),
            ("Final Score (hybrid)", row["final_risk_score"], band_color(row["final_risk_band"])),
        ]:
            display_val = f"{val:.2f}" if pd.notna(val) else "N/A"
            pct = (val * 100) if pd.notna(val) else 0
            st.markdown(
                f"""
<div style="margin:10px 0;">
    <div style="display:flex;justify-content:space-between;font-size:12px;color:#475569;margin-bottom:4px;">
        <span>{label}</span><span><b>{display_val}</b></span>
    </div>
    <div style="background:#e2e8f0;border-radius:4px;height:8px;overflow:hidden;">
        <div style="background:{base_color};height:100%;width:{pct}%;"></div>
    </div>
</div>
                """,
                unsafe_allow_html=True
            )

        st.markdown("**Lý do rủi ro:**")
        st.info(row["risk_source"] if row["risk_source"] not in ["", "nan"] else "Bình thường")

        st.markdown("**Hành động đề xuất:**")
        action = row["suggested_action"]
        if action.startswith("P1"):
            st.error(action)
        elif action.startswith("P2"):
            st.warning(action)
        elif action.startswith("P3"):
            st.info(action)
        else:
            st.success(action)


# ============================================================
# Main render
# ============================================================
def render(df_legacy=None):
    """
    Trang Rủi ro khách hàng.
    Note: param df_legacy được app truyền vào nhưng không dùng — trang này
    đọc dashboard v2 trực tiếp.
    """
    st.title("⚠️ Rủi ro khách hàng")

    # Load data v2
    df = load_dashboard_v2()

    if df.empty:
        st.error(
            "Chưa có dữ liệu dashboard v2. "
            "Vui lòng chạy `python src/marts/build_hybrid_risk_score.py` trước."
        )
        st.stop()

    snapshot = df["snapshot_date"].dropna().max() if "snapshot_date" in df.columns else None
    if pd.notna(snapshot):
        st.caption(
            f"Snapshot: **{snapshot.strftime('%d/%m/%Y')}** · "
            f"Tổng KH trong dashboard: **{len(df)}** · "
            f"Hybrid Score = 20% ML + 80% Aging"
        )

    # ─── Section 1: KPI cards ───
    render_kpi_cards(df)

    st.markdown("---")

    # ─── Section 2: Phân bố + filter ───
    col_left, col_right = st.columns([1, 2])
    with col_left:
        st.markdown("**Phân bố risk band**")
        render_distribution_chart(df)

    with col_right:
        st.markdown("**Bộ lọc**")
        df_filtered = render_filters(df)
        st.caption(f"Hiển thị **{len(df_filtered)}** / {len(df)} khách hàng")

    st.markdown("---")

    # ─── Section 3: Table ───
    st.markdown("### Danh sách khách hàng")
    render_table(df_filtered)

    st.markdown("---")

    # ─── Section 4: Detail panel ───
    st.markdown("### Chi tiết khách hàng")
    render_detail_panel(df)

    # ─── Footer: Download ───
    st.markdown("---")
    csv = df_filtered.to_csv(index=False, encoding="utf-8-sig")
    st.download_button(
        "📥 Tải xuống danh sách đã lọc (CSV)",
        data=csv,
        file_name=f"rui_ro_kh_{snapshot.strftime('%Y%m%d') if pd.notna(snapshot) else 'export'}.csv",
        mime="text/csv",
    )