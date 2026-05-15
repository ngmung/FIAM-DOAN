import { Outlet } from "react-router-dom"
import { useEffect } from "react"
import Sidebar from "@/components/layout/Sidebar"
import TopBar from "@/components/layout/TopBar"
import { useAuthStore } from "@/stores/authStore"
import { useSelectedCompanyStore } from "@/stores/selectedCompanyStore"
import { authService } from "@/services/auth.service"

export default function AppShell() {
  useEffect(() => {
    let cancelled = false
    const { token, user, mergeUser } = useAuthStore.getState()

    // Hydrate selectedCompany with whatever company_ids we already have
    if (user?.company_ids?.length) {
      useSelectedCompanyStore.getState().hydrate(user.company_ids)
    }

    if (!token?.trim() || !user || user.role === "SuperAdmin") return

    void (async () => {
      const fresh = await authService.getMe()
      if (!cancelled && fresh) {
        mergeUser(fresh)
        // Re-validate selection against the freshest company list
        const freshIds = fresh.company_ids ?? []
        if (freshIds.length) {
          useSelectedCompanyStore.getState().hydrate(freshIds)
        }
      }
    })()

    return () => {
      cancelled = true
    }
  }, [])

  return (
    <div className="flex h-screen w-full min-h-0 bg-gray-50">
      <Sidebar />
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        <TopBar />
        <main className="flex-1 overflow-auto p-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
