import type { User, UserRole } from "@/stores/authStore"

const ROLE_LABEL_VI: Record<UserRole, string> = {
  SuperAdmin: "Quản trị hệ thống",
  CompanyAdmin: "Admin công ty",
  Accountant: "Kế toán",
  Manager: "Quản lý",
}

function buildInitials(name: string): string {
  const p = name.trim().split(/\s+/).filter(Boolean)
  if (p.length === 0) return "U"
  if (p.length === 1) return p[0].slice(0, 2).toUpperCase()
  return (p[0][0] + p[p.length - 1][0]).toUpperCase()
}

/** Chuẩn hoá chuỗi role từ DB/API (mọi kiểu viết) → UserRole */
export function normalizeRole(raw: string): UserRole {
  const s = raw.trim()
  const key = s.toLowerCase().replace(/[\s_-]+/g, "")

  const map: Record<string, UserRole> = {
    superadmin: "SuperAdmin",
    companyadmin: "CompanyAdmin",
    admin: "CompanyAdmin",
    accountant: "Accountant",
    manager: "Manager",
  }

  if (map[key]) return map[key]

  if (s === "SuperAdmin") return "SuperAdmin"
  if (s === "CompanyAdmin") return "CompanyAdmin"
  if (s === "Accountant") return "Accountant"
  if (s === "Manager") return "Manager"

  return "Manager"
}

type RawAuth = Record<string, unknown>

export function normalizeUser(raw: RawAuth): User {
  const id = Number(raw.id ?? 0)
  const username = String(raw.username ?? "")

  const name =
    String(raw.name ?? raw.full_name ?? username).trim() || username || "Người dùng"

  const initialsRaw = raw.initials != null ? String(raw.initials).trim() : ""
  const initials = initialsRaw || buildInitials(name)

  const role = normalizeRole(String(raw.role ?? "Manager"))

  const labelRaw = raw.roleLabel != null ? String(raw.roleLabel).trim() : ""
  const roleLabel = labelRaw || ROLE_LABEL_VI[role]

  const company_id =
    raw.company_id != null && raw.company_id !== ""
      ? String(raw.company_id)
      : null

  let company: string | null = null
  if (raw.company != null && String(raw.company).trim()) {
    company = String(raw.company).trim()
  } else if (raw.company_name != null && String(raw.company_name).trim()) {
    company = String(raw.company_name).trim()
  }

  const emailRaw = raw.email != null ? String(raw.email).trim() : ""
  const email = emailRaw.length > 0 ? emailRaw : null

  const phoneRaw = raw.phone != null ? String(raw.phone).trim() : ""
  const phone = phoneRaw.length > 0 ? phoneRaw : null

  const createdRaw = raw.created_at != null ? String(raw.created_at).trim() : ""
  const created_at = createdRaw.length > 0 ? createdRaw : null

  const coStatRaw =
    raw.company_status != null ? String(raw.company_status).trim() : ""
  const company_status = coStatRaw.length > 0 ? coStatRaw : null

  // Danh sách tất cả công ty user thuộc về (từ /api/me)
  const company_ids: string[] = Array.isArray(raw.company_ids)
    ? (raw.company_ids as unknown[]).map(String).filter(Boolean)
    : company_id
    ? [company_id]
    : []

  return {
    id,
    username,
    name,
    initials,
    role,
    roleLabel,
    company_id,
    company_ids,
    company,
    email,
    phone,
    created_at,
    company_status,
  }
}

