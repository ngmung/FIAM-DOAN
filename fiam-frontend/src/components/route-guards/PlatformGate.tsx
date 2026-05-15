import { Navigate } from "react-router-dom"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"

export default function PlatformGate({ children }: { children: React.ReactNode }) {
  const role = useAuthStore((s) => s.user?.role)

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  return <>{children}</>
}
