import { Navigate, useLocation } from "react-router-dom"
import { useAuthStore } from "@/stores/authStore"

/** Super Admin vào workspace tenant: full /admin với company_id (query) từ store. */
function superAdminWorkspaceActive(): boolean {
  try {
    const raw = localStorage.getItem("fiam_sa_workspace")
    if (!raw) return false
    const o = JSON.parse(raw) as { companyId?: string }
    return Boolean(o?.companyId && String(o.companyId).trim())
  } catch {
    return false
  }
}

function superAdminMayUseTenantPath(pathname: string): boolean {
  if (pathname === "/admin/workspace") return true
  if (pathname === "/admin/profile") return true
  if (pathname.startsWith("/admin/permissions")) return true
  if (superAdminWorkspaceActive()) return true
  return false
}

export default function TenantAppGate({ children }: { children: React.ReactNode }) {
  const role = useAuthStore((s) => s.user?.role)
  const loc = useLocation()

  if (role === "SuperAdmin" && !superAdminMayUseTenantPath(loc.pathname)) {
    return <Navigate to="/platform/overview" replace />
  }

  return <>{children}</>
}
