import { Navigate, useLocation } from "react-router-dom"

const MAP: Record<string, string> = {
  tenants: "/platform/tenants",
  "tenants/new": "/platform/tenants/new",
  admins: "/platform/admins",
  pipeline: "/platform/pipeline",
  usage: "/platform/usage",
  audit: "/platform/audit",
  settings: "/platform/settings",
}

/** /admin/platform/* cũ → /platform/* (giữ deep link). */
export default function AdminLegacyPlatformRedirect() {
  const loc = useLocation()
  const path = loc.pathname.replace(/^\/?admin\/platform\/?/, "").replace(/\/$/, "") || ""
  const key = path.split("/").filter(Boolean).join("/")
  const to = MAP[key] ?? "/platform/overview"
  return <Navigate to={to} replace />
}
