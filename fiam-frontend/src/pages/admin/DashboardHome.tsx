import { Navigate } from "react-router-dom"
import AdminDashboard from "@/pages/admin/AdminDashboard"
import { useAuthStore } from "@/stores/authStore"

/** Trang chủ /admin — ứng dụng nghiệp vụ tenant (Super Admin dùng /platform/overview). */
export default function DashboardHome() {
  const role = useAuthStore((s) => s.user?.role)
  if (role === "Accountant") {
    return <Navigate to="/admin/accounting" replace />
  }
  return <AdminDashboard />
}
