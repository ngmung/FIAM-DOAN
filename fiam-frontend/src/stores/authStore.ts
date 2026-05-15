import { create } from "zustand"
import { normalizeUser } from "@/lib/authUser"

function isValidSessionToken(t: string | null | undefined): t is string {
  if (t == null || typeof t !== "string") return false
  const s = t.trim()
  return s.length > 0 && s !== "undefined" && s !== "null"
}

// Khớp với enum role trong DB
export type UserRole = "SuperAdmin" | "CompanyAdmin" | "Accountant" | "Manager"

export type User = {
  id: number
  username: string
  name: string
  initials: string
  role: UserRole
  roleLabel: string
  company_id?: string | null
  /** Tất cả công ty user thuộc về — dùng cho multi-company copilot */
  company_ids?: string[]
  company?: string | null
  /** companies.status từ MySQL: pending | active | inactive | rejected */
  company_status?: string | null
  email?: string | null
  phone?: string | null
  /** ISO từ API /api/me (users.created_at) */
  created_at?: string | null
}

type AuthState = {
  user: User | null
  token: string | null
  isAuthenticated: boolean
  setAuth: (user: User, token: string) => void
  mergeUser: (patch: Partial<User>) => void
  logout: () => void
  hydrate: () => void  // load từ localStorage khi reload
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  token: null,
  isAuthenticated: false,

  setAuth: (user, token) => {
    if (!isValidSessionToken(token)) {
      console.error("[auth] setAuth: token không hợp lệ, bỏ qua")
      return
    }
    const t = token.trim()
    const normalized = normalizeUser(user as unknown as Record<string, unknown>)
    localStorage.setItem("fiam_token", t)
    localStorage.setItem("fiam_user", JSON.stringify(normalized))
    set({ user: normalized, token: t, isAuthenticated: true })
  },

  mergeUser: (patch) => {
    set((state) => {
      if (!state.user) return {}
      const merged = normalizeUser({
        ...(state.user as unknown as Record<string, unknown>),
        ...(patch as Record<string, unknown>),
      })
      localStorage.setItem("fiam_user", JSON.stringify(merged))
      return { user: merged }
    })
  },

  logout: () => {
    localStorage.removeItem("fiam_token")
    localStorage.removeItem("fiam_user")
    set({ user: null, token: null, isAuthenticated: false })
  },

  hydrate: () => {
    const raw = localStorage.getItem("fiam_token")
    const userStr = localStorage.getItem("fiam_user")
    if (!isValidSessionToken(raw) || !userStr) {
      if (raw && !isValidSessionToken(raw)) {
        localStorage.removeItem("fiam_token")
        localStorage.removeItem("fiam_user")
      }
      return
    }
    const token = raw.trim()
    try {
      const parsed = JSON.parse(userStr) as Record<string, unknown>
      const user = normalizeUser(parsed)
      set({ user, token, isAuthenticated: true })
    } catch {
      localStorage.removeItem("fiam_token")
      localStorage.removeItem("fiam_user")
    }
  },
}))

// Trước đây hydrate chỉ gọi trong useEffect(App): lần render đầu vẫn
// isAuthenticated=false -> RequireAuth đẩy về /login và dashboard fetch sai trạng thái.
if (typeof window !== "undefined") {
  useAuthStore.getState().hydrate()
}