import { Layers, LogOut } from "lucide-react"
import { NavLink, useNavigate } from "react-router-dom"
import { cn } from "@/lib/utils"
import { getMenuByRole, getSuperAdminTenantWorkspaceMenu } from "@/config/menuConfig"
import { useAuthStore } from "@/stores/authStore"
import { useSuperAdminWorkspaceStore } from "@/stores/superAdminWorkspaceStore"
import { authService } from "@/services/auth.service"
import { useQueryClient } from "@tanstack/react-query"
import { useAlerts, useNotifications, useReminderCalendar, useTasks } from "@/hooks/useDashboard"
import { useEffect, useMemo, useState } from "react"
import { isTaskStillOpen } from "@/components/dashboard/taskUtils"
import {
  ALERT_STATUS_CHANGED_EVENT,
  loadAlertStatuses,
} from "@/lib/alertStatusStore"

export default function Sidebar() {
  const queryClient = useQueryClient()
  const user = useAuthStore((s) => s.user)
  const logoutStore = useAuthStore((s) => s.logout)
  const navigate = useNavigate()
  const saWorkspaceId = useSuperAdminWorkspaceStore((s) => s.companyId)

  const menuGroups = user
    ? user.role === "SuperAdmin" && saWorkspaceId
      ? getSuperAdminTenantWorkspaceMenu()
      : getMenuByRole(user.role)
    : []

  const showBadges = !!user && (user.role !== "SuperAdmin" || !!saWorkspaceId)

  // Tính Monday của tuần hiện tại để khớp với scope mặc định của AI Timeline page
  const thisWeekMonday = useMemo(() => {
    const d = new Date()
    const day = d.getDay()
    const diff = day === 0 ? -6 : 1 - day
    d.setDate(d.getDate() + diff)
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
  }, [])

  const { data: tasksForBadge = [] } = useTasks(320, { enabled: showBadges })
  const { data: alertsForBadge = [] } = useAlerts(80, { enabled: showBadges })
  const { data: notificationsForBadge = [] } = useNotifications({ enabled: showBadges })
  const { data: calendarForBadge } = useReminderCalendar(thisWeekMonday, { enabled: showBadges })

  const [alertStatusTick, setAlertStatusTick] = useState(0)

  const openTaskBadge = useMemo(
    () => tasksForBadge.filter((t) => isTaskStillOpen(t.status)).length,
    [tasksForBadge]
  )

  useEffect(() => {
    const onChanged = () => setAlertStatusTick((x) => x + 1)
    window.addEventListener(ALERT_STATUS_CHANGED_EVENT, onChanged)
    window.addEventListener("storage", onChanged)
    return () => {
      window.removeEventListener(ALERT_STATUS_CHANGED_EVENT, onChanged)
      window.removeEventListener("storage", onChanged)
    }
  }, [])

  const alertBadge = useMemo(() => {
    if (!Array.isArray(alertsForBadge)) return 0
    const localMap = loadAlertStatuses()
    return alertsForBadge.filter((a) => {
      // Ưu tiên backend status; fallback localStorage; fallback "pending"
      const s = a.status ?? localMap[a.id] ?? "pending"
      return s !== "done"
    }).length
  }, [alertsForBadge, alertStatusTick])

  const notificationBadge = Array.isArray(notificationsForBadge) ? notificationsForBadge.length : 0

  // Badge AI Timeline = số alert chưa xử lý (đồng bộ với backend status)
  const timelineOpenBadge = useMemo(() => {
    if (Array.isArray(alertsForBadge) && alertsForBadge.length > 0) {
      const localMap = loadAlertStatuses()
      return alertsForBadge.filter((a) => {
        const s = a.status ?? localMap[a.id] ?? "pending"
        return s !== "done"
      }).length
    }
    // Fallback: calendar events chưa hoàn thành
    const events = calendarForBadge?.events ?? []
    return events.filter((e) => !(e.status ?? "").toLowerCase().includes("hoàn")).length
  }, [alertsForBadge, calendarForBadge, alertStatusTick])

  const getMenuBadge = (
    badgeType?: "tasks_open" | "alerts" | "notifications" | "timeline_open" | "platform_pending_tenants"
  ) => {
    if (!showBadges || !badgeType) return 0
    if (badgeType === "tasks_open") return openTaskBadge
    if (badgeType === "alerts") return alertBadge
    if (badgeType === "notifications") return notificationBadge
    if (badgeType === "timeline_open") return timelineOpenBadge
    return 0
  }

  const handleLogout = async () => {
    await authService.logout()
    queryClient.clear()
    logoutStore()
    navigate("/login", { replace: true })
  }

  return (
    <aside className="flex h-screen w-64 shrink-0 flex-col bg-[#0f172a]">
      <div className="h-20 flex items-center px-5 border-b border-white/5">
        <div className="flex items-center gap-3">
          <div className="w-11 h-11 rounded-xl bg-gradient-to-br from-emerald-400 to-emerald-600 flex items-center justify-center shadow-lg">
            <Layers className="w-6 h-6 text-white" strokeWidth={2.5} />
          </div>
          <div className="flex flex-col leading-tight">
            <span className="text-xl font-bold text-white tracking-wide">FIAM</span>
            <span className="text-[9px] font-medium text-slate-400 tracking-[0.2em]">
              RISK INTELLIGENCE
            </span>
          </div>
        </div>
      </div>

      <nav className="flex-1 overflow-y-auto py-4 px-3 sidebar-scroll">
        {menuGroups.map((group, idx) => (
          <div key={idx} className="mb-5">
            {group.label && (
              <div className="px-3 py-2 text-[11px] font-semibold text-slate-500 tracking-wider">
                {group.label}
              </div>
            )}
            <ul className="space-y-1">
              {group.items.map((item) => {
                const Icon = item.icon
                return (
                  <li key={item.href + item.label}>
                    <NavLink
                      to={item.href}
                      end={item.href === "/admin"}
                      onClick={() => item.onNavigate?.()}
                      className={({ isActive }) =>
                        cn(
                          "w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-all relative",
                          isActive
                            ? "bg-blue-600/15 text-white font-medium"
                            : "text-slate-400 hover:bg-white/5 hover:text-white"
                        )
                      }
                    >
                      {({ isActive }) => (
                        <>
                          {isActive && (
                            <span className="absolute left-0 top-1/2 -translate-y-1/2 w-1 h-6 bg-blue-500 rounded-r" />
                          )}
                          <Icon className="w-4 h-4 flex-shrink-0" />
                          <span className="truncate flex-1 text-left">{item.label}</span>
                          {getMenuBadge(item.menuBadge) > 0 ? (
                            <span className="shrink-0 min-w-[1.25rem] px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-rose-500/90 text-white tabular-nums">
                              {getMenuBadge(item.menuBadge) > 99
                                ? "99+"
                                : getMenuBadge(item.menuBadge)}
                            </span>
                          ) : null}
                        </>
                      )}
                    </NavLink>
                  </li>
                )
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="p-3 border-t border-white/5">
        <div className="flex items-center gap-3 px-3 py-2.5 rounded-lg bg-white/5">
          <div className="w-9 h-9 rounded-full bg-gradient-to-br from-emerald-400 to-emerald-600 flex items-center justify-center text-white text-sm font-semibold flex-shrink-0">
            {user?.initials ?? "?"}
          </div>
          <div className="flex-1 min-w-0">
            <div className="text-sm font-medium text-white truncate">
              {user?.name ?? "Đang tải…"}
            </div>
            <div className="text-xs text-slate-400 truncate">
              {user?.roleLabel ?? ""}
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="w-full flex items-center gap-2 px-3 py-2 mt-2 rounded-lg text-sm text-slate-400 hover:bg-white/5 hover:text-white transition-colors"
        >
          <LogOut className="w-4 h-4" />
          <span>Đăng xuất</span>
        </button>
      </div>
    </aside>
  )
}
