import type { UserRole } from "@/stores/authStore"

/**
 * Đích sau đăng nhập thành công (`/login` chung).
 *
 * Flow multi-tenant: SuperAdmin tạo tenant → Admin công ty quản lý → Admin mời kế toán
 * (invite + role) → Kế toán accept → user gắn `company_id` / quyền. Kế toán không tự tạo
 * tenant; redirect theo role để vào đúng không gian làm việc.
 *
 * - CompanyAdmin / mặc định: Command Center `/admin`
 * - Accountant: workspace kế toán — `/admin/accounting` (AccountantWorkspaceHome)
 */
export function getPostLoginPath(role: UserRole | undefined): string {
  switch (role) {
    case "SuperAdmin":
      return "/platform/overview"
    case "Accountant":
      return "/admin/accounting"
    case "CompanyAdmin":
    case "Manager":
    default:
      return "/admin"
  }
}
