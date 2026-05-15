import axios, { type AxiosError, type InternalAxiosRequestConfig } from "axios"
import { normalizeRole } from "@/lib/authUser"
import { useAuthStore } from "@/stores/authStore"
import { useSuperAdminWorkspaceStore } from "@/stores/superAdminWorkspaceStore"
import { useSelectedCompanyStore } from "@/stores/selectedCompanyStore"

// Mặc định /api → Vite proxy tới Flask (vite.config). Nếu chạy preview / tách server, tạo .env:
// VITE_API_BASE_URL=http://127.0.0.1:5000/api
const rawBase =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || "/api"
const baseURL = rawBase.endsWith("/") ? rawBase.slice(0, -1) : rawBase

function appendSuperAdminTenantScope(config: InternalAxiosRequestConfig) {
  const url = String(config.url || "")
  if (url.includes("/system/")) return
  if (
    url.includes("/login") ||
    url.includes("/register") ||
    url.includes("/google-login") ||
    url.includes("/invitations/accept")
  ) {
    return
  }
  if (url === "/me" || url.startsWith("/me?") || url.startsWith("/me/")) return

  let userRole: ReturnType<typeof normalizeRole> | "" = ""
  try {
    const u = JSON.parse(localStorage.getItem("fiam_user") || "{}") as { role?: string }
    userRole = u?.role != null && String(u.role).trim() ? normalizeRole(String(u.role)) : ""
  } catch {
    return
  }
  if (userRole !== "SuperAdmin") return

  const wid = useSuperAdminWorkspaceStore.getState().companyId?.trim()
  if (!wid) return

  const params = (config.params ?? {}) as Record<string, unknown>
  if (params.company_id != null && String(params.company_id).trim() !== "") return
  if (params.companyId != null && String(params.companyId).trim() !== "") return

  config.params = { ...params, company_id: wid }
}

/**
 * For non-SuperAdmin users with a selected company, inject ?company_id= into every
 * dashboard/data request so the backend scopes its queries correctly.
 * SuperAdmin already handled by appendSuperAdminTenantScope.
 */
function appendSelectedCompanyScope(config: InternalAxiosRequestConfig) {
  const url = String(config.url || "")
  // Skip auth, invitation and /me endpoints
  if (
    url.includes("/login") ||
    url.includes("/register") ||
    url.includes("/google-login") ||
    url.includes("/invitations/")
  ) return
  if (url === "/me" || url.startsWith("/me?") || url.startsWith("/me/")) return

  let userRole: ReturnType<typeof normalizeRole> | "" = ""
  try {
    const u = JSON.parse(localStorage.getItem("fiam_user") || "{}") as { role?: string }
    userRole = u?.role != null && String(u.role).trim() ? normalizeRole(String(u.role)) : ""
  } catch { return }
  // SuperAdmin scope is handled separately; skip to avoid double-inject
  if (userRole === "SuperAdmin") return

  // Already has a company_id param — don't overwrite an explicit override
  const params = (config.params ?? {}) as Record<string, unknown>
  if (params.company_id != null && String(params.company_id).trim() !== "") return
  if (params.companyId != null && String(params.companyId).trim() !== "") return

  const selectedId = useSelectedCompanyStore.getState().selectedCompanyId?.trim()
  if (!selectedId) return

  config.params = { ...params, company_id: selectedId }
}

const apiClient = axios.create({
  baseURL,
  timeout: 45000,
  headers: {
    "Content-Type": "application/json",
  },
})

// Request interceptor: tự động gắn JWT token vào header
apiClient.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = localStorage.getItem("fiam_token")
    if (token && config.headers) {
      config.headers.Authorization = `Bearer ${token}`
    }
    if (config.data instanceof FormData && config.headers) {
      delete config.headers["Content-Type"]
    }
    appendSuperAdminTenantScope(config)
    appendSelectedCompanyScope(config)
    return config
  },
  (error) => Promise.reject(error)
)

// Response interceptor: xử lý 401 (token hết hạn) — KHÔNG logout khi đang gọi login/register (401 là sai mật khẩu)
apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      const reqUrl = String(error.config?.url ?? "")
      const isAuthFormAttempt =
        reqUrl.includes("/login") ||
        reqUrl.includes("/register") ||
        reqUrl.includes("/google-login") ||
        reqUrl.includes("/invitations/accept") ||
        reqUrl.includes("/invitations/accept-preview")
      if (!isAuthFormAttempt) {
        useAuthStore.getState().logout()
        console.warn("Token expired or invalid")
      }
    }
    return Promise.reject(error)
  }
)

export default apiClient