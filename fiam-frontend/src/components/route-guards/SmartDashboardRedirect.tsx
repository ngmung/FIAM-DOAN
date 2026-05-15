import { Navigate } from "react-router-dom"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"

/** /dashboard legacy → đích theo vai trò */
export default function SmartDashboardRedirect() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated)
  const user = useAuthStore((s) => s.user)

  if (!isAuthenticated || !user) {
    return <Navigate to="/login" replace />
  }

  return <Navigate to={getPostLoginPath(user.role)} replace />
}
