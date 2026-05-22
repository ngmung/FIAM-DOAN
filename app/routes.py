"""Legacy Streamlit page router — not imported by Flask API runtime."""
import streamlit as st


def _placeholder(title, subtitle, icon="🚧"):
    """Placeholder card cho các trang chưa triển khai."""
    st.markdown(
        f"""
        <div style="background:white;border-radius:16px;padding:48px 32px;
             border:1px solid #e2e8f0;text-align:center;
             box-shadow:0 1px 3px rgba(15,23,42,0.06);">
            <div style="font-size:56px;margin-bottom:16px;">{icon}</div>
            <div style="font-size:22px;font-weight:900;color:#0f172a;margin-bottom:8px;">{title}</div>
            <div style="font-size:14px;color:#64748b;">{subtitle}</div>
            <div style="margin-top:24px;display:inline-block;padding:6px 16px;
                 background:#f1f5f9;border-radius:999px;font-size:11px;
                 color:#64748b;font-weight:800;letter-spacing:0.04em;
                 text-transform:uppercase;">
                Coming soon
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_page(page, df=None):
    """
    Routing chính của FIAM.
    Dùng cấu trúc mới:
    - pages.analytics
    - pages.superadmin
    - pages.company_admin
    - pages.common
    """

    # =========================
    # TỔNG QUAN / ANALYTICS
    # =========================
    if page in ["Tổng quan", "Tổng quan AI", "Tổng quan công ty"]:
        _role = st.session_state.get("role", "")
        if _role == "CompanyAdmin":
            from pages.company_admin.command_center import render_command_center
            render_command_center()
        else:
            from pages.analytics.p01_tong_quan import render
            render(df)

    elif page in ["Phân tích doanh thu", "Dự báo doanh thu"]:
        from pages.analytics.p02_doanh_thu import render
        render(df)

    elif page == "Rủi ro khách hàng":
        from pages.analytics.p03_rui_ro import render
        render(df)

    elif page in ["Ưu tiên thu hồi", "Công nợ"]:
        from pages.analytics.p04_uu_tien import render
        render(df)

    elif page == "Giải thích SHAP":
        from pages.analytics.p05_shap import render
        render(df)

    elif page == "Phân khúc KH":
        from pages.analytics.p06_segment import render
        render(df)

    elif page in ["Benchmark", "Benchmark Spark"]:
        from pages.analytics.p07_benchmark import render
        render()

    # =========================
    # SUPERADMIN
    # =========================
    elif page == "Yêu cầu đăng ký":
        from pages.superadmin.registration_requests import show_registration_requests
        show_registration_requests()
    elif page in ["Công ty", "Danh sách công ty", "Quản trị công ty"]:
        try:
            from pages.superadmin.admin import render
            render()
        except ImportError:
            try:
                from pages.superadmin.companies import render
                render()
            except ImportError:
                _placeholder(
                    "Quản lý công ty",
                    "Danh sách công ty đã duyệt · Khoá/mở · Thông tin chi tiết",
                    "🏢",
                )

    elif page in ["Người dùng", "Người dùng hệ thống"]:
        _placeholder(
            "Quản lý người dùng",
            "Danh sách user toàn hệ thống · Phân vai trò · Reset mật khẩu",
            "👥",
        )

    elif page == "Phân quyền":
        _placeholder(
            "Phân quyền",
            "Ma trận Role × Feature · Gán quyền chi tiết · Bảo mật truy cập",
            "🔐",
        )

    elif page == "AI & Insight":
        _placeholder(
            "AI & Insight",
            "AI Assistant · Natural language query · Auto-insight",
            "🤖",
        )

    elif page in ["Cảnh báo", "Cảnh báo & Khuyến nghị"]:
        _placeholder(
            "Cảnh báo & Khuyến nghị",
            "AI phát hiện rủi ro · Cảnh báo công nợ · Đề xuất hành động",
            "🚨",
        )

    elif page in ["Audit Log", "Audit Log hệ thống"]:
        _placeholder(
            "Audit Log",
            "Lịch sử hoạt động · Filter theo user/action/time · Export",
            "📋",
        )

    elif page == "Cấu hình hệ thống":
        _placeholder(
            "Cấu hình hệ thống",
            "Email SMTP · Logo · Plan giá · Tham số toàn cục",
            "⚙️",
        )

    elif page == "Sao lưu dữ liệu":
        _placeholder(
            "Sao lưu dữ liệu",
            "Backup MySQL · Restore · Lịch sao lưu tự động · Export",
            "💾",
        )

    # =========================
    # COMPANY ADMIN
    # =========================
    elif page in ["Command Center", "AI Command Center"]:
        from pages.company_admin.command_center import render_command_center
        render_command_center()

    elif page in ["Upload dữ liệu", "Dữ liệu"]:
        try:
            from pages.company_admin.upload_data import render
            render()
        except ImportError:
            _placeholder(
                "Upload dữ liệu",
                "Tải lên dữ liệu kế toán · Validate · Lưu theo company_id",
                "📤",
            )

    elif page in ["Trạng thái xử lý", "Trạng thái xử lý dữ liệu"]:
        try:
            from pages.company_admin.processing_status import render
            render()
        except ImportError:
            _placeholder(
                "Trạng thái xử lý dữ liệu",
                "Theo dõi pipeline Raw → Bronze → Silver → Gold → Dashboard",
                "⚙️",
            )

    elif page == "AI Insights":
        _placeholder(
            "AI Insights",
            "Phân tích tự động · Phát hiện bất thường · Khuyến nghị hành động từ AI",
            "🤖",
        )

    elif page in ["Nhân viên", "Quản lý nhân viên", "Mời nhân viên"]:
        try:
            from pages.company_admin.invite_user import render
            render()
        except ImportError:
            _placeholder(
                "Nhân viên",
                "Mời nhân viên · Gán vai trò · Khóa/mở tài khoản",
                "👥",
            )

    elif page == "Cấu hình công ty":
        try:
            from pages.company_admin.company_settings import render
            render()
        except ImportError:
            try:
                from pages.company_admin.company_overview import render
                render()
            except ImportError:
                _placeholder(
                    "Cấu hình công ty",
                    "Thông tin công ty · MST · Ngành nghề · Ngưỡng cảnh báo",
                    "⚙️",
                )

    elif page == "Công ty khách hàng":
        from pages.company_admin.client_companies import render
        render()

    # =========================
    # AI / ACTION PAGES
    # =========================
    elif page == "AI Copilot":
        _placeholder(
            "AI Copilot",
            "Chat với dữ liệu tài chính · Hỏi rủi ro · Hỏi công nợ · Hỏi doanh thu",
            "💬",
        )

    elif page == "AI Timeline":
        _placeholder(
            "AI Timeline",
            "Dòng thời gian rủi ro · Lịch sử cảnh báo · Giải thích diễn biến",
            "🧠",
        )

    elif page == "Simulation":
        _placeholder(
            "Simulation",
            "Giả lập quyết định · Thử kịch bản giảm hạn mức / thu hồi / bán hàng",
            "🔮",
        )

    elif page in ["Danh sách việc cần làm", "Việc cần làm"]:
        _placeholder(
            "Danh sách việc cần làm",
            "Các hành động ưu tiên hôm nay do AI đề xuất",
            "✅",
        )

    elif page == "Gợi ý thu hồi":
        _placeholder(
            "Gợi ý thu hồi",
            "AI đề xuất khách cần thu trước và cách xử lý",
            "🎯",
        )

    # =========================
    # REPORTS / COMMON
    # =========================
    elif page in ["Báo cáo", "Báo cáo AI", "Xuất báo cáo"]:
        _placeholder(
            "Báo cáo",
            "Xuất Excel/PDF · Báo cáo công nợ · Báo cáo rủi ro · Báo cáo AI",
            "📄",
        )

    elif page in ["Hồ sơ", "Thông tin cá nhân"]:
        try:
            from pages.common.profile import render
            render()
        except ImportError:
            _placeholder(
                "Hồ sơ cá nhân",
                "Thông tin tài khoản · Đổi mật khẩu · Avatar",
                "👤",
            )

    # =========================
    # FALLBACK
    # =========================
    else:
        _placeholder(page, "Trang này đang được phát triển", "🚧")