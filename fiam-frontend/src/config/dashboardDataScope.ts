/**
 * Phạm vi dữ liệu dashboard — mặc định mart năm 2025.
 * Sau khi upload thêm kỳ (ví dụ 2026): đặt VITE_DASHBOARD_MULTI_YEAR=true và
 * VITE_DASHBOARD_PRIMARY_YEAR=2026, VITE_DASHBOARD_RANGE_LABEL="01/2025 – 03/2026"
 */

export const DASHBOARD_PRIMARY_YEAR = Number(
  import.meta.env.VITE_DASHBOARD_PRIMARY_YEAR ?? 2025
)

export const DASHBOARD_MULTI_YEAR =
  import.meta.env.VITE_DASHBOARD_MULTI_YEAR === "true"

export const DASHBOARD_RANGE_LABEL =
  (import.meta.env.VITE_DASHBOARD_RANGE_LABEL as string | undefined)?.trim() ?? ""

export type DashboardComparisonMode = "prev_month" | "yoy"

export function getComparisonMode(): DashboardComparisonMode {
  return DASHBOARD_MULTI_YEAR ? "yoy" : "prev_month"
}

/** Chỉ gọi khi backend xác nhận can_compare === true. */
export function comparisonTrendLabel(mode: DashboardComparisonMode): string {
  if (mode === "yoy") return "so với cùng kỳ năm trước"
  return "so với tháng liền trước (đã xác nhận)"
}

/** Dòng phụ dưới tiêu đề Command Center */
export function getDataScopeSubtitle(): string {
  if (DASHBOARD_MULTI_YEAR && DASHBOARD_RANGE_LABEL) {
    return `Dữ liệu phân tích: ${DASHBOARD_RANGE_LABEL} · Đang xem: năm ${DASHBOARD_PRIMARY_YEAR}`
  }
  return `Dữ liệu phân tích hiện tại: năm tài chính ${DASHBOARD_PRIMARY_YEAR} · Cập nhật từ mart công ty`
}

export function getCommandCenterTagline(): string {
  return "Trung tâm điều hành công nợ, rủi ro khách hàng và dòng tiền"
}
