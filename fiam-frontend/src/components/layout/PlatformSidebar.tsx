import { useMemo } from "react"
import { Shield, LogOut } from "lucide-react"
import { NavLink, useNavigate } from "react-router-dom"
import { cn } from "@/lib/utils"
import { getPlatformMenu, type MenuItem } from "@/config/menuConfig"
import { useAuthStore } from "@/stores/authStore"
import { authService } from "@/services/auth.service"
import { useQueryClient } from "@tanstack/react-query"
import { useTenantsDirectory } from "@/hooks/useSuperAdmin"

export default function PlatformSidebar() {
  const queryClient = useQueryClient()
  const user = useAuthStore((s) => s.user)
  const logoutStore = useAuthStore((s) => s.logout)
  const navigate = useNavigate()
  const { data: tenants = [] } = useTenantsDirectory()

  const menuGroups = getPlatformMenu()

  const pendingTenantCount = useMemo(
    () => tenants.filter((t) => String(t.db_status || "").toLowerCase() === "pending").length,
    [tenants]
  )

  const platformMenuBadge = (badge: MenuItem["menuBadge"]) => {
    if (badge === "platform_pending_tenants") return pendingTenantCount
    return 0
  }

  const handleLogout = async () => {
    await authService.logout()
    queryClient.clear()
    logoutStore()
    navigate("/login", { replace: true })
  }

  return (
    <aside
      className="flex h-screen w-[220px] shrink-0 flex-col border-r border-white/[0.06]"
      style={{
        background:
          "linear-gradient(168deg, #2a2648 0%, #241b4b 38%, #1c1738 100%)",
      }}
    >
      <div className="h-[4.5rem] flex items-center px-4 border-b border-white/[0.06]">
        <div className="flex items-center gap-2.5">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-violet-400/90 to-indigo-600/95 flex items-center justify-center shadow-[0_4px_14px_-4px_rgba(99,102,241,0.55)]">
            <Shield className="w-[1.35rem] h-[1.35rem] text-white" strokeWidth={2.25} />
          </div>
          <div className="flex flex-col leading-tight min-w-0">
            <span className="text-[0.95rem] font-bold text-white/95 tracking-wide truncate">FIAM</span>
            <span className="text-[8.5px] font-medium text-slate-400 tracking-[0.16em]">
              PLATFORM
            </span>
          </div>
        </div>
      </div>

      <nav className="flex-1 overflow-y-auto py-2.5 px-2.5 sidebar-scroll">
        {menuGroups.map((group, idx) => (
          <div key={idx} className="mb-3 last:mb-0">
            {group.label && (
              <div className="px-2.5 pt-2 pb-1 text-[9.5px] font-semibold text-slate-400/75 tracking-[0.13em] uppercase">
                {group.label}
              </div>
            )}
            <ul className="space-y-0.5">
              {group.items.map((item) => {
                const Icon = item.icon
                return (
                  <li key={item.href}>
                    <NavLink
                      to={item.href}
                      end={item.href === "/platform/overview"}
                      className={({ isActive }) =>
                        cn(
                          "group w-full flex items-center gap-2.5 px-2.5 py-2 rounded-[10px] text-[13px] transition-[background,box-shadow,color,transform] duration-150 relative",
                          isActive
                            ? "bg-white/[0.07] text-white font-medium shadow-[inset_0_0_0_1px_rgba(255,255,255,0.06),0_0_14px_-6px_rgba(167,139,250,0.18)]"
                            : "text-slate-400 hover:bg-white/[0.035] hover:text-slate-200"
                        )
                      }
                    >
                      {({ isActive }) => (
                        <>
                          {isActive ? (
                            <span className="absolute left-0 top-1/2 -translate-y-1/2 w-[3px] h-7 rounded-r-full bg-gradient-to-b from-violet-300 to-indigo-400 shadow-[0_0_8px_1px_rgba(196,181,253,0.25)]" />
                          ) : null}
                          <Icon
                            className={cn(
                              "w-[15px] h-[15px] flex-shrink-0 transition-[color,filter]",
                              isActive
                                ? "text-violet-200 drop-shadow-[0_0_4px_rgba(196,181,253,0.3)]"
                                : "text-slate-500 group-hover:text-slate-300"
                            )}
                          />
                          <span className="truncate flex-1 text-left">{item.label}</span>
                          {platformMenuBadge(item.menuBadge) > 0 ? (
                            <span
                              className="shrink-0 flex min-h-[1.125rem] min-w-[1.125rem] items-center justify-center rounded-full px-1 text-[10px] font-bold leading-none tabular-nums bg-rose-600 text-white shadow-[0_0_0_1px_rgba(0,0,0,0.08)]"
                              title="Số doanh nghiệp chờ duyệt — giảm khi đã duyệt / từ chối"
                            >
                              {platformMenuBadge(item.menuBadge) > 99
                                ? "99+"
                                : platformMenuBadge(item.menuBadge)}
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

      <div className="p-2.5 border-t border-white/[0.06]">
        <div className="flex items-center gap-2.5 px-2.5 py-2 rounded-[10px] bg-white/[0.04]">
          <div className="w-8 h-8 rounded-full bg-gradient-to-br from-violet-400/90 to-indigo-600 flex items-center justify-center text-white text-xs font-semibold flex-shrink-0">
            {user?.initials ?? "?"}
          </div>
          <div className="flex-1 min-w-0">
            <div className="text-[13px] font-medium text-white/90 truncate">
              Super Administrator
            </div>
            <div className="text-[11px] text-slate-500 truncate">
              FIAM Root
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="w-full flex items-center gap-2 px-2.5 py-2 mt-1.5 rounded-[10px] text-[13px] text-slate-500 hover:bg-white/[0.04] hover:text-slate-200 transition-colors"
        >
          <LogOut className="w-4 h-4 opacity-80" />
          <span>Đăng xuất</span>
        </button>
      </div>
    </aside>
  )
}
