import { Link, useNavigate } from "react-router-dom"
import {
  Shield, Bell, Search, Sparkles, ChevronDown,
  LogOut, User, Settings, X, Building2, GitBranch, AlertTriangle,
} from "lucide-react"
import { useMemo, useState, useRef, useEffect } from "react"
import { useAuthStore } from "@/stores/authStore"
import { useTenantsDirectory, usePipelineJobs } from "@/hooks/useSuperAdmin"
import { authService } from "@/services/auth.service"
import { useQueryClient } from "@tanstack/react-query"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

export default function PlatformTopBar() {
  const queryClient = useQueryClient()
  const logoutStore = useAuthStore((s) => s.logout)
  const navigate = useNavigate()
  const { data: tenants } = useTenantsDirectory()
  const { data: pipelineJobs } = usePipelineJobs()

  // ── Search ──────────────────────────────────────────────────
  const [searchQuery, setSearchQuery] = useState("")
  const [debouncedQuery, setDebouncedQuery] = useState("")
  const [searchOpen, setSearchOpen] = useState(false)
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const searchInputRef = useRef<HTMLInputElement>(null)
  const searchContainerRef = useRef<HTMLDivElement>(null)

  const handleSearchChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = e.target.value
    setSearchQuery(val)
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => setDebouncedQuery(val), 250)
  }

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (
        searchContainerRef.current &&
        !searchContainerRef.current.contains(e.target as Node)
      ) {
        setSearchOpen(false)
      }
    }
    document.addEventListener("mousedown", handler)
    return () => document.removeEventListener("mousedown", handler)
  }, [])

  const searchResults = useMemo(() => {
    const q = debouncedQuery.trim().toLowerCase()
    if (q.length < 2) return []
    return (tenants ?? [])
      .filter(
        (t) =>
          (t.company_id ?? "").toLowerCase().includes(q) ||
          (t.name ?? "").toLowerCase().includes(q) ||
          (t.admin_name ?? "").toLowerCase().includes(q) ||
          (t.admin_email ?? "").toLowerCase().includes(q),
      )
      .slice(0, 8)
  }, [debouncedQuery, tenants])

  const clearSearch = () => {
    setSearchQuery("")
    setDebouncedQuery("")
    setSearchOpen(false)
    searchInputRef.current?.blur()
  }

  // ── Notifications (real data only) ──────────────────────────
  const pendingTenants = useMemo(
    () => (tenants ?? []).filter((t) => String(t.db_status ?? "").toLowerCase() === "pending"),
    [tenants],
  )

  const failedJobs = useMemo(
    () => (pipelineJobs ?? []).filter((j) => (j.status ?? "").toLowerCase() === "failed"),
    [pipelineJobs],
  )

  const notificationCount = pendingTenants.length + failedJobs.length
  const hasNotifications = notificationCount > 0

  // ── Auth ────────────────────────────────────────────────────
  const handleLogout = async () => {
    await authService.logout()
    queryClient.clear()
    logoutStore()
    navigate("/login", { replace: true })
  }

  return (
    <header className="h-16 bg-white border-b border-gray-200 flex items-center justify-between px-6 gap-4">
      {/* ── Left: Logo ── */}
      <div className="flex items-center shrink-0">
        <Link
          to="/platform/overview"
          className="flex items-center gap-2.5 px-2 py-1.5 rounded-lg hover:bg-violet-50 transition-colors"
        >
          <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-violet-500 to-indigo-600 flex items-center justify-center shadow-sm">
            <Shield className="w-4 h-4 text-white" strokeWidth={2.25} />
          </div>
          <span className="text-sm font-bold text-indigo-950">FIAM Platform</span>
        </Link>
      </div>

      {/* ── Center: Search ── */}
      <div
        ref={searchContainerRef}
        className="hidden lg:flex items-center justify-center flex-[1.2] min-w-0 px-4"
      >
        <div className="relative w-full max-w-[460px]">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400 pointer-events-none" />
          <input
            ref={searchInputRef}
            type="text"
            value={searchQuery}
            onChange={handleSearchChange}
            onFocus={() => setSearchOpen(true)}
            placeholder="Tìm tenant, email, pipeline..."
            className="w-full pl-10 pr-8 py-2 text-sm bg-gray-50 border border-gray-200 rounded-lg
              focus:outline-none focus:bg-white focus:border-violet-400 focus:ring-2 focus:ring-violet-100
              transition-all"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={clearSearch}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 p-0.5 rounded text-gray-400 hover:text-gray-600"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}

          {/* Results panel */}
          {searchOpen && debouncedQuery.trim().length >= 2 && (
            <div className="absolute top-full left-0 right-0 mt-1.5 bg-white border border-gray-200 rounded-xl shadow-lg overflow-hidden z-50">
              {searchResults.length === 0 ? (
                <div className="px-4 py-5 text-center text-sm text-gray-400">
                  Không tìm thấy kết quả cho{" "}
                  <span className="font-medium text-gray-600">"{debouncedQuery}"</span>
                </div>
              ) : (
                <>
                  <div className="px-3 py-2 border-b border-gray-100 text-[11px] font-semibold text-gray-400 uppercase tracking-wide">
                    {searchResults.length} tenant khớp
                  </div>
                  <ul className="max-h-72 overflow-y-auto">
                    {searchResults.map((t) => (
                      <li key={t.company_id}>
                        <button
                          type="button"
                          className="w-full flex items-center gap-3 px-3 py-2.5 hover:bg-violet-50 transition-colors text-left"
                          onClick={() => {
                            navigate(
                              `/platform/tenants?highlight=${encodeURIComponent(t.company_id)}`,
                            )
                            clearSearch()
                          }}
                        >
                          <div className="w-7 h-7 rounded-lg bg-violet-100 flex items-center justify-center shrink-0">
                            <Building2 className="w-3.5 h-3.5 text-violet-600" />
                          </div>
                          <div className="min-w-0 flex-1">
                            <div className="text-sm font-medium text-gray-900 truncate">
                              {t.name || t.company_id}
                            </div>
                            <div className="text-[11px] text-gray-400 truncate">
                              {t.company_id} · {t.admin_email || t.admin_name || "—"}
                            </div>
                          </div>
                          <span
                            className={`shrink-0 text-[10px] font-semibold px-1.5 py-0.5 rounded-full ${
                              (t.db_status ?? "").toLowerCase() === "active"
                                ? "bg-emerald-50 text-emerald-700"
                                : (t.db_status ?? "").toLowerCase() === "pending"
                                  ? "bg-amber-50 text-amber-700"
                                  : "bg-gray-100 text-gray-600"
                            }`}
                          >
                            {t.db_status || "—"}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                  <div className="px-3 py-2 border-t border-gray-100">
                    <button
                      type="button"
                      className="text-xs font-medium text-violet-600 hover:text-violet-800"
                      onClick={() => {
                        navigate("/platform/tenants")
                        clearSearch()
                      }}
                    >
                      Xem tất cả tenant →
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </div>

      {/* ── Right: AI, Bell, Profile ── */}
      <div className="flex items-center gap-2 justify-end shrink-0">
        <button
          type="button"
          onClick={() => navigate("/platform/ai")}
          className="hidden md:flex items-center gap-1.5 px-3 py-1.5 rounded-lg
            bg-gradient-to-br from-violet-500 to-indigo-600 text-white text-sm font-medium
            hover:shadow-md transition-all"
          title="Platform Intelligence"
        >
          <Sparkles className="w-4 h-4" />
          <span>AI</span>
        </button>

        {/* Bell — real data only */}
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              className="relative p-2 rounded-lg hover:bg-gray-100 transition-colors"
              title="Thông báo hệ thống"
            >
              <Bell className="w-5 h-5 text-gray-600" />
              {hasNotifications && (
                <span className="absolute top-1.5 right-1.5 w-1.5 h-1.5 rounded-full bg-rose-500 ring-2 ring-white" />
              )}
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-80">
            <DropdownMenuLabel className="flex items-center justify-between py-2.5 px-3">
              <span className="text-sm font-semibold text-gray-800">Thông báo</span>
              {notificationCount > 0 && (
                <span className="text-[10px] font-bold bg-rose-50 text-rose-600 px-1.5 py-0.5 rounded-full">
                  {notificationCount}
                </span>
              )}
            </DropdownMenuLabel>
            <DropdownMenuSeparator className="my-0" />

            {!hasNotifications ? (
              <div className="px-3 py-6 text-center">
                <div className="text-sm font-medium text-gray-500">
                  Không có cảnh báo hệ thống
                </div>
                <div className="text-xs text-gray-400 mt-1">Tất cả hoạt động bình thường</div>
              </div>
            ) : (
              <div className="py-1">
                {pendingTenants.length > 0 && (
                  <DropdownMenuItem asChild className="px-0 py-0 focus:bg-transparent">
                    <Link
                      to="/platform/tenants?filter=pending_only"
                      className="flex items-start gap-3 px-3 py-2.5 hover:bg-amber-50 transition-colors cursor-pointer rounded-none"
                    >
                      <div className="w-7 h-7 rounded-lg bg-amber-100 flex items-center justify-center shrink-0 mt-0.5">
                        <Building2 className="w-3.5 h-3.5 text-amber-600" />
                      </div>
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-gray-900">
                          {pendingTenants.length} yêu cầu chờ duyệt
                        </div>
                        <div className="text-[11px] text-gray-500 mt-0.5">
                          Đăng ký tenant mới — cần phê duyệt
                        </div>
                      </div>
                    </Link>
                  </DropdownMenuItem>
                )}

                {failedJobs.slice(0, 3).map((job) => (
                  <DropdownMenuItem key={job.id} asChild className="px-0 py-0 focus:bg-transparent">
                    <Link
                      to="/platform/pipeline"
                      className="flex items-start gap-3 px-3 py-2.5 hover:bg-red-50 transition-colors cursor-pointer rounded-none"
                    >
                      <div className="w-7 h-7 rounded-lg bg-red-100 flex items-center justify-center shrink-0 mt-0.5">
                        <AlertTriangle className="w-3.5 h-3.5 text-red-500" />
                      </div>
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-red-700">
                          Pipeline lỗi · {job.tenant_name || job.tenant_id}
                        </div>
                        <div className="text-[11px] text-gray-500 mt-0.5">
                          {job.job_type}
                          {job.current_step ? ` · ${job.current_step}` : ""}
                        </div>
                      </div>
                    </Link>
                  </DropdownMenuItem>
                ))}

                {failedJobs.length > 3 && (
                  <div className="px-3 py-1.5 text-[11px] text-gray-400">
                    +{failedJobs.length - 3} pipeline lỗi khác
                  </div>
                )}
              </div>
            )}

            <DropdownMenuSeparator className="my-0" />
            <div className="py-1">
              <DropdownMenuItem asChild>
                <Link
                  to="/platform/pipeline"
                  className="flex items-center gap-2 px-3 py-2 text-xs text-gray-600"
                >
                  <GitBranch className="w-3.5 h-3.5" />
                  Pipeline & ETL
                </Link>
              </DropdownMenuItem>
              <DropdownMenuItem asChild>
                <Link
                  to="/platform/audit"
                  className="flex items-center gap-2 px-3 py-2 text-xs text-gray-600"
                >
                  Nhật ký hệ thống
                </Link>
              </DropdownMenuItem>
            </div>
          </DropdownMenuContent>
        </DropdownMenu>

        <div className="w-px h-8 bg-gray-200 mx-0.5 hidden sm:block" />

        {/* Profile */}
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              className="flex items-center gap-2.5 pl-1 pr-2 py-1 rounded-lg hover:bg-gray-50 transition-colors"
            >
              <div className="w-8 h-8 rounded-full bg-gradient-to-br from-violet-500 to-indigo-600 flex items-center justify-center text-white text-xs font-bold shrink-0">
                SA
              </div>
              <div className="hidden sm:flex flex-col items-start leading-tight min-w-0">
                <span className="text-[13px] font-semibold text-gray-900 truncate">
                  Super Administrator
                </span>
                <span className="text-[11px] text-gray-400 truncate">FIAM Root</span>
              </div>
              <ChevronDown className="w-3.5 h-3.5 text-gray-400 shrink-0 hidden sm:block" />
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-52">
            <DropdownMenuLabel className="py-2.5 px-3">
              <div className="flex flex-col gap-0.5">
                <span className="text-sm font-semibold text-gray-900 normal-case tracking-normal">
                  Super Administrator
                </span>
                <span className="text-[11px] font-normal text-gray-400">FIAM Root</span>
              </div>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem asChild>
              <Link to="/platform/profile" className="flex items-center gap-2">
                <User className="w-4 h-4" />
                Thông tin cá nhân
              </Link>
            </DropdownMenuItem>
            <DropdownMenuItem asChild>
              <Link to="/platform/settings" className="flex items-center gap-2">
                <Settings className="w-4 h-4" />
                Cài đặt nền tảng
              </Link>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              onClick={handleLogout}
              className="flex items-center gap-2 text-red-600 focus:text-red-600 focus:bg-red-50 cursor-pointer"
            >
              <LogOut className="w-4 h-4" />
              Đăng xuất
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  )
}
