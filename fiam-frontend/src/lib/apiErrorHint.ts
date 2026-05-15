import axios from "axios"

/** Gợi ý tiếng Việt khi gọi API thất bại (mạng, 401, cổng proxy, v.v.) */
export function apiErrorUserHint(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const payload = err.response?.data as { message?: string } | undefined
    const fromServer =
      typeof payload?.message === "string" && payload.message.trim() ? payload.message.trim() : ""

    if (!err.response) {
      return (
        fromServer ||
        "Không kết nối được API. Hãy chạy backend Flask (thư mục app): python api/auth_api.py — mặc định cổng 5000. " +
          "Nếu API dùng cổng khác, tạo fiam-frontend/.env.development với dòng VITE_PROXY_TARGET=http://127.0.0.1:CỔNG rồi chạy lại npm run dev."
      )
    }

    if (fromServer) return fromServer

    const st = err.response.status
    if (st === 401) {
      return "Phiên đăng nhập hết hạn hoặc token không hợp lệ — đăng nhập lại."
    }
    if (st === 403) {
      return "Không có quyền truy cập dữ liệu công ty (403)."
    }
    if (st === 404) {
      return "Không tìm thấy endpoint — khởi động lại Flask sau khi cập nhật code backend."
    }
    if (st >= 500) {
      return "Lỗi máy chủ (5xx). Xem cửa sổ terminal đang chạy Flask để xem traceback."
    }
  }
  if (err instanceof Error) {
    const m = err.message
    if (m.includes("JSON") || m.includes("Unexpected token")) {
      return "Phản hồi API không phải JSON hợp lệ — thường do backend trả lỗi HTML hoặc máy chủ proxy sai. Kiểm tra Flask đang chạy đúng cổng."
    }
    return m
  }
  return "Lỗi không xác định khi gọi API."
}
