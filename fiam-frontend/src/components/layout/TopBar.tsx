import { useEffect, useRef, useState } from "react"
import { Link, useLocation, useNavigate } from "react-router-dom"
import { Search, Bell, Sparkles, ChevronDown, CheckCircle2 } from "lucide-react"
import { useQuery } from "@tanstack/react-query"
import { useAuthStore } from "@/stores/authStore"
import { useSelectedCompanyStore } from "@/stores/selectedCompanyStore"
import { useSuperAdminWorkspaceStore } from "@/stores/superAdminWorkspaceStore"
import { useNotifications } from "@/hooks/useDashboard"
import { SA_PROFILE_HREF } from "@/config/menuConfig"
import { companyAdminService } from "@/services/companyAdmin.service"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

export default function TopBar() {
  const user = useAuthStore((s) => s.user)
  /** Tách primitive — tránh selector trả về object mới mỗi lần (React 19 + zustand dễ lặp re-render). */
  const saWorkspaceId = useSuperAdminWorkspaceStore((s) => s.companyId)
  const saWorkspaceName = useSuperAdminWorkspaceStore((s) => s.companyName)
  const selectedCompanyId = useSelectedCompanyStore((s) => s.selectedCompanyId)
  const selectedCompanyName = useSelectedCompanyStore((s) => s.selectedCompanyName)
  const setSelectedCompany = useSelectedCompanyStore((s) => s.setSelectedCompany)
  const navigate = useNavigate()
  const location = useLocation()
  const searchRef = useRef<HTMLInputElement>(null)
  const [query, setQuery] = useState("")
  const { data: notifications, isPending: ntfPending } = useNotifications()

  const warnCount =
    notifications?.filter((n) => n.level === "warning" || n.level === "error").length ?? 0

  const isMultiCompany = (user?.company_ids?.length ?? 0) > 1

  // Load company list only for multi-company admins to power the switcher
  const { data: companiesList } = useQuery({
    queryKey: ["my-companies"],
    queryFn: () => companyAdminService.listMyCompanies(),
    enabled: isMultiCompany && user?.role === "CompanyAdmin",
    staleTime: 5 * 60 * 1000,
  })

  const companyLine =
    user?.role === "SuperAdmin" && saWorkspaceId
      ? saWorkspaceName || saWorkspaceId
      : user?.role === "SuperAdmin"
        ? "Nền tảng FIAM"
        : selectedCompanyName?.trim()
          ? selectedCompanyName
          : user?.company?.trim()
            ? user.company
            : isMultiCompany
              ? "Chọn công ty..."
              : "Chưa gán công ty"

  const roleLine = user?.roleLabel ?? "—"

  const companyLifecycleBadge = (() => {
    if (user?.role === "SuperAdmin") return null
    const st = (user?.company_status ?? "").trim().toLowerCase()
    if (st === "active") {
      return (
        <div className="hidden sm:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-50 border border-emerald-200 flex-shrink-0">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
          <span className="text-xs font-medium text-emerald-700">Đang hoạt động</span>
        </div>
      )
    }
    if (st === "pending") {
      return (
        <div className="hidden sm:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-50 border border-amber-200 flex-shrink-0">
          <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />
          <span className="text-xs font-medium text-amber-900">Chờ duyệt công ty</span>
        </div>
      )
    }
    if (st === "inactive") {
      return (
        <div className="hidden sm:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-red-50 border border-red-200 flex-shrink-0">
          <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
          <span className="text-xs font-medium text-red-800">Tạm ngưng</span>
        </div>
      )
    }
    if (st === "rejected") {
      return (
        <div className="hidden sm:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-red-50 border border-red-200 flex-shrink-0">
          <span className="w-1.5 h-1.5 rounded-full bg-red-500" />
          <span className="text-xs font-medium text-red-800">Đăng ký bị từ chối</span>
        </div>
      )
    }
    if (user?.company_id) {
      return (
        <div className="hidden sm:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-50 border border-slate-200 flex-shrink-0">
          <span className="text-xs font-medium text-slate-600">Trạng thái công ty: —</span>
        </div>
      )
    }
    return null
  })()

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K")) {
        e.preventDefault()
        searchRef.current?.focus()
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [])

  const runSearch = () => {
    const q = query.trim()
    if (!q) {
      searchRef.current?.focus()
      return
    }
    navigate(`/admin/risk-customers?q=${encodeURIComponent(q)}`)
  }

  const openCopilot = () => {
    if (location.pathname === "/admin") {
      document.getElementById("ai-copilot")?.scrollIntoView({ behavior: "smooth", block: "start" })
      setTimeout(() => {
        const el = document.querySelector<HTMLInputElement>("#ai-copilot input[type='text']")
        el?.focus()
      }, 400)
    } else {
      navigate("/admin/ai/copilot")
    }
  }

  return (
    <header className="relative h-16 bg-white border-b border-gray-200 flex items-center justify-between px-6 gap-4">
      {user?.role === "SuperAdmin" && saWorkspaceId ? (
        <div className="absolute top-0 left-0 right-0 h-0.5 bg-amber-400 z-10" aria-hidden />
      ) : null}
      <div className="flex items-center gap-3 min-w-0">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              className="flex items-center gap-2 px-3 py-1.5 rounded-lg hover:bg-gray-50 transition-colors max-w-[min(280px,36vw)] min-w-0"
            >
              <span className="text-sm font-semibold text-gray-900 truncate text-left">
                {companyLine}
              </span>
              <ChevronDown className="w-4 h-4 text-gray-500 flex-shrink-0" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-72">
            <DropdownMenuLabel>
              {isMultiCompany ? "Chuyển công ty" : "Công ty đang xem"}
            </DropdownMenuLabel>

            {/* Multi-company switcher */}
            {isMultiCompany && companiesList?.length ? (
              <>
                {companiesList.map((co) => (
                  <DropdownMenuItem
                    key={co.id}
                    className="flex items-center justify-between gap-2 cursor-pointer"
                    onSelect={() => {
                      setSelectedCompany(co.id, co.name)
                      // Navigate to dashboard scoped to the new company
                      navigate("/admin")
                    }}
                  >
                    <span className="flex flex-col min-w-0">
                      <span className="font-medium text-gray-900 truncate">{co.name}</span>
                      {co.tax && (
                        <span className="text-[11px] text-gray-500">MST {co.tax}</span>
                      )}
                    </span>
                    {co.id === selectedCompanyId && (
                      <CheckCircle2 className="w-4 h-4 text-emerald-500 flex-shrink-0" />
                    )}
                  </DropdownMenuItem>
                ))}
                <DropdownMenuSeparator />
                <DropdownMenuItem asChild>
                  <Link to="/admin/companies">Quản lý công ty khách hàng</Link>
                </DropdownMenuItem>
              </>
            ) : (
              <DropdownMenuItem disabled className="font-medium text-gray-900">
                {companyLine}
              </DropdownMenuItem>
            )}

            <DropdownMenuSeparator />
            {user?.role !== "SuperAdmin" && (
              <DropdownMenuItem asChild>
                <Link to="/admin/settings">Cấu hình công ty</Link>
              </DropdownMenuItem>
            )}
            <DropdownMenuItem asChild>
              <Link to={user?.role === "SuperAdmin" ? SA_PROFILE_HREF : "/admin/profile"}>
                Thông tin cá nhân
              </Link>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        {companyLifecycleBadge}

        {user?.role === "SuperAdmin" && saWorkspaceId ? (
          <div className="hidden md:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-50 border border-amber-200/90 flex-shrink-0 max-w-[min(340px,42vw)]">
            <span className="text-[10px] font-bold text-amber-900 uppercase tracking-wide truncate">
              SuperAdmin · đang xem tenant {saWorkspaceId}
            </span>
          </div>
        ) : null}
      </div>

      <div className="flex-1 max-w-md mx-2 sm:mx-6 min-w-[120px]">
        <div className="relative">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400 pointer-events-none" />
          <input
            ref={searchRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && runSearch()}
            placeholder="Tìm khách hàng (Enter) · Ctrl+K"
            className="w-full pl-10 pr-12 py-2 text-sm bg-gray-50 border border-gray-200 rounded-lg focus:outline-none focus:bg-white focus:border-blue-500 focus:ring-2 focus:ring-blue-100 transition-all"
          />
          <kbd className="absolute right-3 top-1/2 -translate-y-1/2 px-1.5 py-0.5 text-[10px] font-mono text-gray-500 bg-white border border-gray-200 rounded">
            AI
          </kbd>
        </div>
      </div>

      <div className="flex items-center gap-2 flex-shrink-0">
        <button
          type="button"
          onClick={openCopilot}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-gradient-to-br from-violet-500 to-blue-600 text-white text-sm font-medium hover:shadow-md transition-all"
          title="Mở AI Copilot"
        >
          <Sparkles className="w-4 h-4" />
          <span className="hidden sm:inline">AI</span>
        </button>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              className="relative p-2 rounded-lg hover:bg-gray-100 transition-colors"
              title="Thông báo"
            >
              <Bell className="w-5 h-5 text-gray-600" />
              {!ntfPending && (notifications?.length ?? 0) > 0 ? (
                <span
                  className={`absolute top-1 right-1 min-w-[8px] h-2 rounded-full ring-2 ring-white ${
                    warnCount > 0 ? "bg-amber-500" : "bg-blue-500"
                  }`}
                />
              ) : null}
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-72 max-h-[min(360px,70vh)] overflow-y-auto">
            <DropdownMenuLabel>Thông báo</DropdownMenuLabel>
            {ntfPending ? (
              <div className="px-2 py-3 text-xs text-gray-500">Đang tải…</div>
            ) : !notifications?.length ? (
              <div className="px-2 py-3 text-xs text-gray-500">Không có thông báo.</div>
            ) : (
              notifications.map((n) => (
                <DropdownMenuItem key={n.id} className="flex flex-col items-start gap-0.5 py-2 cursor-default focus:bg-gray-50">
                  <span className="text-xs font-semibold text-gray-900">{n.title}</span>
                  <span className="text-[11px] text-gray-600 leading-snug whitespace-normal">
                    {n.body}
                  </span>
                  <span
                    className={`text-[10px] mt-0.5 ${
                      n.level === "warning" || n.level === "error"
                        ? "text-amber-700"
                        : "text-gray-400"
                    }`}
                  >
                    {n.level}
                  </span>
                </DropdownMenuItem>
              ))
            )}
            <DropdownMenuSeparator />
            <DropdownMenuItem asChild>
              <Link to="/admin/ai/alerts">Cảnh báo & khuyến nghị</Link>
            </DropdownMenuItem>
            <DropdownMenuItem asChild>
              <Link to="/admin">Về AI Command Center</Link>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        <div className="w-px h-8 bg-gray-200 mx-0.5 hidden sm:block" />

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              className="flex items-center gap-2.5 pl-1 pr-2 py-1 rounded-lg hover:bg-gray-50 transition-colors max-w-[min(220px,30vw)] min-w-0"
            >
              <div className="w-9 h-9 rounded-full bg-gradient-to-br from-blue-500 to-violet-600 flex items-center justify-center text-white text-sm font-semibold flex-shrink-0">
                {user?.initials ?? "?"}
              </div>
              <div className="flex flex-col items-start leading-tight min-w-0 hidden sm:flex">
                <span className="text-sm font-semibold text-gray-900 truncate w-full text-left">
                  {user?.name ?? "—"}
                </span>
                <span className="text-xs text-gray-500 truncate w-full text-left">
                  {roleLine}
                </span>
              </div>
              <ChevronDown className="w-4 h-4 text-gray-400 flex-shrink-0 hidden sm:block" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-52">
            <DropdownMenuLabel>Tài khoản</DropdownMenuLabel>
            <DropdownMenuItem asChild>
              <Link to={user?.role === "SuperAdmin" ? SA_PROFILE_HREF : "/admin/profile"}>
                Hồ sơ
              </Link>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem asChild>
              <Link to="/admin">Dashboard</Link>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  )
}
