import type { UserRole } from "@/stores/authStore"
import {
  FIAM_PERMISSION_GROUPS,
  type FiamPermissionKey,
} from "@/pages/admin/AdminPermissionsPage"

const ALL_KEYS: FiamPermissionKey[] = FIAM_PERMISSION_GROUPS.flatMap((g) =>
  g.items.map((i) => i.key)
)

/** Kế toán: thao tác nghiệp vụ + AI, không quản nhân sự / cấu hình tenant */
const ACCOUNTANT_KEYS = ALL_KEYS.filter(
  (k) => k !== "employee.manage" && k !== "company.config"
)

/** Quản lý: giống admin công ty nhưng không quản lý nhân viên (khớp menu FIAM) */
const MANAGER_KEYS = ALL_KEYS.filter((k) => k !== "employee.manage")

export function permissionKeysForRole(role: UserRole): FiamPermissionKey[] {
  switch (role) {
    case "SuperAdmin":
    case "CompanyAdmin":
      return [...ALL_KEYS]
    case "Manager":
      return MANAGER_KEYS
    case "Accountant":
      return ACCOUNTANT_KEYS
    default:
      return ACCOUNTANT_KEYS
  }
}

/** Thứ tự hiển thị giống ma trận phân quyền */
export function permissionLabelsForRole(
  role: UserRole
): { key: FiamPermissionKey; label: string }[] {
  const allowed = new Set(permissionKeysForRole(role))
  const out: { key: FiamPermissionKey; label: string }[] = []
  for (const g of FIAM_PERMISSION_GROUPS) {
    for (const it of g.items) {
      if (allowed.has(it.key)) out.push({ key: it.key, label: it.label })
    }
  }
  return out
}
