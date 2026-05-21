ROLE_ALLOWED_PAGES = {
    "SuperAdmin": [
        "Tổng quan",
        "Yêu cầu đăng ký",
        "Công ty",
        "Người dùng",
        "Phân quyền",
        "AI & Insight",
        "Benchmark",
        "Cảnh báo",
        "Audit Log",
        "Cấu hình hệ thống",
        "Sao lưu dữ liệu",
        "Thông tin cá nhân",
    ],

    "CompanyAdmin": [
        "Command Center",
        "Tổng quan",
        "Quản trị công ty",
        "Upload dữ liệu",
        "Trạng thái xử lý",
        "Phân tích doanh thu",
        "Rủi ro khách hàng",
        "Ưu tiên thu hồi",
        "Giải thích SHAP",
        "Phân khúc KH",
        "AI Copilot",
        "Thông tin cá nhân",
    ],

    "Accountant": [
        "Tổng quan",
        "Ưu tiên thu hồi",
        "AI Copilot",
        "Thông tin cá nhân",
    ],

    "Manager": [
        "Tổng quan",
        "Rủi ro khách hàng",
        "Ưu tiên thu hồi",
        "Giải thích SHAP",
        "Phân tích doanh thu",
    ],
}


def can_access(role, page):
    return page in ROLE_ALLOWED_PAGES.get(role, [])


def get_default_page(role):
    pages = ROLE_ALLOWED_PAGES.get(role, [])
    return pages[0] if pages else "Tổng quan"