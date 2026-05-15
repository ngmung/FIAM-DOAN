import type { User } from "@/stores/authStore"

/** Handoff 1 bước: đăng nhập đúng ở /login nhưng là SuperAdmin → chuyển sang cổng Platform (không nhập lại mật khẩu). */
export const SUPERADMIN_HANDOFF_STORAGE_KEY = "__fiam_superadmin_handoff_v1"

export function storeSuperAdminLoginHandoff(token: string, user: unknown) {
  sessionStorage.setItem(
    SUPERADMIN_HANDOFF_STORAGE_KEY,
    JSON.stringify({ token, user })
  )
}

function isSuperAdminUser(u: unknown): u is User {
  return (
    typeof u === "object" &&
    u !== null &&
    "role" in u &&
    (u as { role: string }).role === "SuperAdmin"
  )
}

export function takeSuperAdminLoginHandoff(): { token: string; user: User } | null {
  const raw = sessionStorage.getItem(SUPERADMIN_HANDOFF_STORAGE_KEY)
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as { token?: string; user?: unknown }
    if (!parsed.token || !isSuperAdminUser(parsed.user)) {
      sessionStorage.removeItem(SUPERADMIN_HANDOFF_STORAGE_KEY)
      return null
    }
    sessionStorage.removeItem(SUPERADMIN_HANDOFF_STORAGE_KEY)
    return { token: parsed.token, user: parsed.user }
  } catch {
    sessionStorage.removeItem(SUPERADMIN_HANDOFF_STORAGE_KEY)
    return null
  }
}
