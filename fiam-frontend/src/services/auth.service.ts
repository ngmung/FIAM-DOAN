import apiClient from "@/lib/axios"
import type { User } from "@/stores/authStore"
import { isAxiosError } from "axios"

export type LoginPayload = {
  username: string
  password: string
}

export type LoginResponse = {
  ok: boolean
  token?: string
  user?: User
  message?: string
  redirect_url?: string
}

export type InviteUserPayload = {
  email: string
  fullName?: string
  role?: string
  /** Bắt buộc khi đăng nhập bằng SuperAdmin (mã công ty, ví dụ PB2025) */
  companyId?: string | number
}

export type InviteUserResponse = {
  ok: boolean
  message?: string
}

export const authService = {
  async login(payload: LoginPayload): Promise<LoginResponse> {
    const { data } = await apiClient.post<LoginResponse>("/login", payload)
    return data
  },

  async logout(): Promise<void> {
    try {
      await apiClient.post("/logout")
    } catch {
      // Ignore — logout local dù API fail
    }
  },

  async getMe(): Promise<User | null> {
    try {
      const { data } = await apiClient.get<{ ok: boolean; user: User }>("/me")
      return data.ok ? data.user : null
    } catch {
      return null
    }
  },

  async listMySessions(): Promise<
    { is_current: boolean; expires_at: string | null }[]
  > {
    try {
      const { data } = await apiClient.get<{
        ok: boolean
        sessions: { is_current: boolean; expires_at: string | null }[]
      }>("/me/sessions")
      return data.ok && Array.isArray(data.sessions) ? data.sessions : []
    } catch {
      return []
    }
  },

  async logoutOtherSessions(): Promise<{
    ok: boolean
    removed?: number
    message?: string
  }> {
    try {
      const { data } = await apiClient.post<{
        ok: boolean
        removed?: number
        message?: string
      }>("/logout-others")
      return data
    } catch (e: unknown) {
      if (
        isAxiosError(e) &&
        e.response?.data &&
        typeof e.response.data === "object" &&
        e.response.data !== null &&
        "message" in e.response.data
      ) {
        const msg = (e.response.data as { message?: unknown }).message
        if (typeof msg === "string") {
          return { ok: false, message: msg }
        }
      }
      return { ok: false, message: "Không gọi được máy chủ." }
    }
  },

  async invite(payload: InviteUserPayload): Promise<InviteUserResponse> {
    const body: Record<string, unknown> = {
      email: payload.email,
      full_name: payload.fullName ?? "",
      role: payload.role ?? "Manager",
    }
    if (payload.companyId != null && String(payload.companyId).trim() !== "") {
      body.company_id = String(payload.companyId).trim()
    }
    try {
      const { data } = await apiClient.post<InviteUserResponse>("/invite", body)
      return data
    } catch (e: unknown) {
      if (
        isAxiosError(e) &&
        e.response?.data &&
        typeof e.response.data === "object" &&
        e.response.data !== null &&
        "message" in e.response.data
      ) {
        const msg = (e.response.data as { message?: unknown }).message
        if (typeof msg === "string") {
          return { ok: false, message: msg }
        }
      }
      return {
        ok: false,
        message:
          "Không kết nối được máy chủ (API /api/invite). Hãy chạy Flask và kiểm tra proxy Vite.",
      }
    }
  },
}