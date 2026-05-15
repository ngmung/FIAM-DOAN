import { Link, Navigate, useNavigate } from "react-router-dom"
import { useMemo, useState, useEffect } from "react"
import {
  Building2,
  UserCheck,
  Clock,
  Lock,
  Activity,
  Loader2,
  MoreHorizontal,
  Download,
  RefreshCw,
  Eye,
  LogIn,
  KeyRound,
  Ban,
  Mail,
  Route,
  FileText,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import { useCompanyAdminsSuperadmin } from "@/hooks/useSuperAdmin"
import type { CompanyAdminRow } from "@/services/systemAdmin.service"
import "./SuperAdminCompanyAdminsPage.css"

type AdminUiStatus = "active" | "pending" | "locked"

function formatRelative(iso: string | null | undefined): string {
  if (!iso) return "—"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return "—"
  const sec = Math.round((Date.now() - d.getTime()) / 1000)
  if (sec < 45) return "Vừa xong"
  if (sec < 3600) return `${Math.floor(sec / 60)} phút trước`
  if (sec < 86400) return `${Math.floor(sec / 3600)} giờ trước`
  return `${Math.floor(sec / 86400)} ngày trước`
}

function getAdminUiStatus(r: CompanyAdminRow): AdminUiStatus {
  const us = (r.user_status || "").toLowerCase()
  const cs = (r.company_status || "").toLowerCase()
  if (us === "inactive" || cs === "inactive" || cs === "rejected") return "locked"
  if (cs === "pending" || us === "pending" || us === "invited") return "pending"
  if (us === "active" && cs === "active") return "active"
  return "pending"
}

function isWithinDays(iso: string | null | undefined, days: number): boolean {
  if (!iso) return false
  const t = new Date(iso).getTime()
  if (!Number.isFinite(t)) return false
  return Date.now() - t < days * 86400_000
}

function planClass(plan: string | undefined) {
  const p = (plan || "starter").toLowerCase()
  if (p === "enterprise") return "ca-plan ca-plan-starter ca-plan-enterprise"
  if (p === "pro" || p === "professional" || p === "growth") return "ca-plan ca-plan-starter ca-plan-pro"
  return "ca-plan ca-plan-starter"
}

function avatarColor(cid: string | undefined): string {
  const id = cid || "x"
  let h = 0
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) % 360
  const hues = [250, 220, 200, 170, 330, 280]
  const hue = hues[h % hues.length]
  return `hsl(${hue} 55% 46%)`
}

function companyInitials(name?: string) {
  const s = (name || "?").trim()
  if (!s) return "?"
  const parts = s.split(/\s+/)
  if (parts.length >= 2) return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
  return s.slice(0, 2).toUpperCase()
}

function StatusBadge({ s }: { s: AdminUiStatus }) {
  if (s === "active")
    return (
      <span className="ca-badge-status ca-badge-status--active">
        <span className="ca-dot ca-dot--g" />
        Đang hoạt động
      </span>
    )
  if (s === "pending")
    return (
      <span className="ca-badge-status ca-badge-status--pending">
        <span className="ca-dot ca-dot--y" />
        Chờ kích hoạt
      </span>
    )
  return (
    <span className="ca-badge-status ca-badge-status--locked">
      <span className="ca-dot ca-dot--r" />
      Bị khóa
    </span>
  )
}

function PipelineHealthCell({ k }: { k?: string }) {
  const key = (k || "healthy").toLowerCase()
  const map: Record<string, { label: string; cls: string; dot: string }> = {
    healthy: { label: "Healthy", cls: "ca-ph-ok", dot: "bg-emerald-500" },
    running: { label: "Running", cls: "ca-ph-run", dot: "bg-blue-500 animate-pulse" },
    delayed: { label: "Delayed", cls: "ca-ph-warn", dot: "bg-amber-500" },
    no_mart: { label: "No mart", cls: "ca-ph-muted", dot: "bg-slate-400" },
    failed: { label: "Failed", cls: "ca-ph-bad", dot: "bg-red-500" },
  }
  const m = map[key] || map.healthy
  return (
    <span className={`ca-ph ${m.cls}`}>
      <span className={`ca-dot ${m.dot}`} />
      {m.label}
    </span>
  )
}

type StatusFilter = "all" | AdminUiStatus

function exportAdminsCsv(rows: CompanyAdminRow[]) {
  const headers = [
    "company_id",
    "company_name",
    "admin",
    "email",
    "status",
    "plan",
    "mart_count",
    "staff_count",
    "pipeline_health",
  ]
  const lines = [
    headers.join(","),
    ...rows.map((r) =>
      [
        r.company_id,
        `"${(r.company_name || "").replace(/"/g, '""')}"`,
        `"${(r.full_name || r.username || "").replace(/"/g, '""')}"`,
        `"${(r.email || "").replace(/"/g, '""')}"`,
        getAdminUiStatus(r),
        r.plan_code,
        r.mart_count ?? 0,
        r.staff_count ?? 0,
        r.pipeline_health_key,
      ].join(",")
    ),
  ]
  const blob = new Blob(["\uFEFF" + lines.join("\n")], { type: "text/csv;charset=utf-8;" })
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = `fiam-company-admins-${new Date().toISOString().slice(0, 10)}.csv`
  a.click()
  URL.revokeObjectURL(url)
}

export default function SuperAdminCompanyAdminsPage() {
  const role = useAuthStore((s) => s.user?.role)
  const navigate = useNavigate()
  const { data, isPending, refetch } = useCompanyAdminsSuperadmin()
  const [search, setSearch] = useState("")
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all")
  const [planFilter, setPlanFilter] = useState("all")
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(10)

  const rows = data ?? []

  const kpis = useMemo(() => {
    const total = rows.length
    let active = 0
    let pending = 0
    let locked = 0
    let recent = 0
    for (const r of rows) {
      const s = getAdminUiStatus(r)
      if (s === "active") active++
      else if (s === "pending") pending++
      else locked++
      if (
        isWithinDays(r.tenant_last_sync_at, 7) ||
        isWithinDays(r.invited_at, 7) ||
        isWithinDays(r.created_at, 7)
      ) {
        recent++
      }
    }
    return { total, active, pending, locked, recent }
  }, [rows])

  const filtered = useMemo(() => {
    let list = [...rows]
    const q = search.trim().toLowerCase()
    if (q) {
      list = list.filter((r) => {
        const name = (r.company_name || "").toLowerCase()
        const admin = (r.full_name || "").toLowerCase()
        const email = (r.email || "").toLowerCase()
        const un = (r.username || "").toLowerCase()
        const cid = (r.company_id || "").toLowerCase()
        return (
          name.includes(q) || admin.includes(q) || email.includes(q) || un.includes(q) || cid.includes(q)
        )
      })
    }
    if (statusFilter !== "all") {
      list = list.filter((r) => getAdminUiStatus(r) === statusFilter)
    }
    if (planFilter !== "all") {
      list = list.filter(
        (r) => (r.plan_code || "starter").toLowerCase() === planFilter.toLowerCase()
      )
    }
    return list
  }, [rows, search, statusFilter, planFilter])

  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize))
  const pageSafe = Math.min(page, pageCount)
  const pageRows = useMemo(() => {
    const start = (pageSafe - 1) * pageSize
    return filtered.slice(start, start + pageSize)
  }, [filtered, pageSafe, pageSize])

  useEffect(() => {
    setPage(1)
  }, [search, statusFilter, planFilter, pageSize])

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  return (
    <ErpWorkbenchShell
      className="ca-shell"
      breadcrumbs={[{ label: "SuperAdmin" }, { label: "Admin công ty" }]}
      title="Admin công ty"
      subtitle="Quản lý admin từng tenant — gói dịch vụ, pipeline, mart và trạng thái kích hoạt trong một control plane."
      actions={null}
    >
      <div className="ca-page">
        <section aria-label="Tổng quan">
          <div className="ca-kpi-grid">
            <div className="ca-kpi">
              <div className="ca-kpi-icon ca-kpi-icon--slate">
                <Building2 className="size-4" />
              </div>
              <div className="ca-kpi-body">
                <div className="ca-kpi-val">{isPending ? "…" : kpis.total}</div>
                <div className="ca-kpi-lab">Tổng admin công ty</div>
                <div className="ca-kpi-sub">Một dòng / một admin · có thể nhiều tenant</div>
              </div>
            </div>
            <div className="ca-kpi">
              <div className="ca-kpi-icon ca-kpi-icon--emerald">
                <UserCheck className="size-4" />
              </div>
              <div className="ca-kpi-body">
                <div className="ca-kpi-val">{isPending ? "…" : kpis.active}</div>
                <div className="ca-kpi-lab">Đang hoạt động</div>
                <div className="ca-kpi-sub">
                  {kpis.total ? `${Math.round((kpis.active / kpis.total) * 1000) / 10}%` : "0%"} tổng
                </div>
              </div>
            </div>
            <div className="ca-kpi">
              <div className="ca-kpi-icon ca-kpi-icon--amber">
                <Clock className="size-4" />
              </div>
              <div className="ca-kpi-body">
                <div className="ca-kpi-val">{isPending ? "…" : kpis.pending}</div>
                <div className="ca-kpi-lab">Chưa kích hoạt</div>
                <div className="ca-kpi-sub">Pending / invited / công ty chờ duyệt</div>
              </div>
            </div>
            <div className="ca-kpi">
              <div className="ca-kpi-icon ca-kpi-icon--rose">
                <Lock className="size-4" />
              </div>
              <div className="ca-kpi-body">
                <div className="ca-kpi-val">{isPending ? "…" : kpis.locked}</div>
                <div className="ca-kpi-lab">Bị khóa</div>
                <div className="ca-kpi-sub">User inactive hoặc tenant suspended</div>
              </div>
            </div>
            <div className="ca-kpi">
              <div className="ca-kpi-icon ca-kpi-icon--blue">
                <Activity className="size-4" />
              </div>
              <div className="ca-kpi-body">
                <div className="ca-kpi-val">{isPending ? "…" : kpis.recent}</div>
                <div className="ca-kpi-lab">Online gần đây</div>
                <div className="ca-kpi-sub">Theo sync tenant hoặc hoạt động admin 7 ngày</div>
              </div>
            </div>
          </div>
        </section>

        <div className="ca-toolbar">
          <input
            className="ca-search"
            placeholder="Tìm công ty, tên admin, email, mã tenant…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <select
            className="ca-select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as StatusFilter)}
          >
            <option value="all">Trạng thái: Tất cả</option>
            <option value="active">Đang hoạt động</option>
            <option value="pending">Chưa kích hoạt</option>
            <option value="locked">Bị khóa</option>
          </select>
          <select className="ca-select" value={planFilter} onChange={(e) => setPlanFilter(e.target.value)}>
            <option value="all">Gói: Tất cả</option>
            <option value="starter">Starter</option>
            <option value="pro">Pro</option>
            <option value="growth">Growth</option>
            <option value="enterprise">Enterprise</option>
          </select>
          <select
            className="ca-select"
            value={String(pageSize)}
            onChange={(e) => setPageSize(Number(e.target.value))}
          >
            <option value="10">10 / trang</option>
            <option value="25">25 / trang</option>
            <option value="50">50 / trang</option>
          </select>
          <button
            type="button"
            className="ca-icon-btn"
            disabled={isPending}
            title="Làm mới"
            onClick={() => void refetch()}
          >
            <RefreshCw className={`size-3.5 ${isPending ? "animate-spin" : ""}`} />
          </button>
          <button
            type="button"
            className="ca-btn"
            disabled={!filtered.length}
            onClick={() => exportAdminsCsv(filtered)}
          >
            <Download className="size-3.5" />
            Xuất CSV
          </button>
          <Link to="/platform/tenants/new" className="ca-btn ca-btn-primary">
            + Thêm tenant
          </Link>
        </div>

        <div className="ca-table-card">
          <div className="ca-table-head">
            <span>Danh sách admin theo tenant</span>
            <span className="text-emerald-700 font-semibold normal-case text-xs flex items-center gap-1.5">
              <span className="size-2 rounded-full bg-emerald-500" />
              Platform health từ pipeline và mart
            </span>
          </div>
          <div className="ca-table-wrap">
            <table className="ca-table">
              <thead>
                <tr>
                  <th>Tenant</th>
                  <th>Tenant ID</th>
                  <th>Gói</th>
                  <th>Admin</th>
                  <th>Email</th>
                  <th>Trạng thái</th>
                  <th>Pipeline</th>
                  <th>Mart</th>
                  <th>Nhân viên</th>
                  <th>Hoạt động</th>
                  <th className="w-px text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {isPending ? (
                  <tr>
                    <td colSpan={11} className="text-center py-12 ca-muted">
                      <Loader2 className="size-5 animate-spin inline mr-2 align-middle" />
                      Đang tải…
                    </td>
                  </tr>
                ) : pageRows.length === 0 ? (
                  <tr>
                    <td colSpan={11} className="text-center py-12 ca-muted">
                      Không có bản ghi phù hợp.
                    </td>
                  </tr>
                ) : (
                  pageRows.map((r) => {
                    const cid = r.company_id || ""
                    const ui = getAdminUiStatus(r)
                    return (
                      <tr
                        key={`${cid}-${r.user_id}`}
                        onClick={() =>
                          navigate(`/platform/tenants?highlight=${encodeURIComponent(cid)}`)
                        }
                      >
                        <td>
                          <div className="ca-tenant-cell">
                            <div
                              className="ca-avatar"
                              style={{ background: avatarColor(cid) }}
                              aria-hidden
                            >
                              {companyInitials(r.company_name)}
                            </div>
                            <div className="min-w-0">
                              <div className="ca-tenant-name truncate">{r.company_name}</div>
                              <div className="ca-mono truncate">{r.username}</div>
                            </div>
                          </div>
                        </td>
                        <td>
                          <span className="ca-mono">{cid}</span>
                        </td>
                        <td>
                          <span className={planClass(r.plan_code)}>
                            {(r.plan_code || "starter").toUpperCase()}
                          </span>
                        </td>
                        <td>
                          <div className="ca-admin-name">{r.full_name || "—"}</div>
                        </td>
                        <td>
                          <div className="ca-mail">{r.email || "—"}</div>
                        </td>
                        <td>
                          <StatusBadge s={ui} />
                        </td>
                        <td>
                          <PipelineHealthCell k={r.pipeline_health_key} />
                        </td>
                        <td>
                          <span className="ca-num">{r.mart_count ?? 0}</span>
                        </td>
                        <td>
                          <span className="ca-num">{r.staff_count ?? 0}</span>
                        </td>
                        <td>
                          <div className="ca-muted">{formatRelative(r.tenant_last_sync_at)}</div>
                          {(r.invited_at || r.created_at) && (
                            <div className="text-[10px] text-slate-400 mt-0.5">
                              Lời mời / tạo: {formatRelative(r.invited_at || r.created_at)}
                            </div>
                          )}
                        </td>
                        <td className="text-right" onClick={(e) => e.stopPropagation()}>
                          <DropdownMenu>
                            <DropdownMenuTrigger asChild>
                              <button type="button" className="ca-icon-btn" aria-label="Thao tác">
                                <MoreHorizontal className="size-4" />
                              </button>
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end" className="w-56">
                              <DropdownMenuItem asChild>
                                <Link
                                  to={`/platform/tenants?highlight=${encodeURIComponent(cid)}`}
                                  className="flex items-center gap-2 cursor-pointer"
                                >
                                  <Eye className="size-3.5 opacity-80" />
                                  Xem tenant
                                </Link>
                              </DropdownMenuItem>
                              <DropdownMenuItem disabled title="Cần API impersonate an toàn">
                                <span className="flex items-center gap-2">
                                  <LogIn className="size-3.5 opacity-80" />
                                  Đăng nhập impersonate
                                </span>
                              </DropdownMenuItem>
                              <DropdownMenuItem disabled title="Cần flow reset password">
                                <span className="flex items-center gap-2">
                                  <KeyRound className="size-3.5 opacity-80" />
                                  Reset mật khẩu
                                </span>
                              </DropdownMenuItem>
                              <DropdownMenuItem disabled title="Cần PATCH user/company">
                                <span className="flex items-center gap-2">
                                  <Ban className="size-3.5 opacity-80" />
                                  Khóa tài khoản
                                </span>
                              </DropdownMenuItem>
                              <DropdownMenuItem disabled title="SMTP / invitations API">
                                <span className="flex items-center gap-2">
                                  <Mail className="size-3.5 opacity-80" />
                                  Gửi lại lời mời
                                </span>
                              </DropdownMenuItem>
                              <DropdownMenuSeparator />
                              <DropdownMenuItem asChild>
                                <Link
                                  to="/platform/pipeline"
                                  className="flex items-center gap-2 cursor-pointer"
                                >
                                  <Route className="size-3.5 opacity-80" />
                                  Xem pipeline
                                </Link>
                              </DropdownMenuItem>
                              <DropdownMenuItem asChild>
                                <Link
                                  to="/platform/pipeline"
                                  className="flex items-center gap-2 cursor-pointer"
                                >
                                  <FileText className="size-3.5 opacity-80" />
                                  Xem logs
                                </Link>
                              </DropdownMenuItem>
                            </DropdownMenuContent>
                          </DropdownMenu>
                        </td>
                      </tr>
                    )
                  })
                )}
              </tbody>
            </table>
          </div>
          {!isPending && filtered.length > 0 ? (
            <div className="ca-pagination">
              <span>
                Hiển thị {(pageSafe - 1) * pageSize + 1} –{" "}
                {Math.min(pageSafe * pageSize, filtered.length)} trong {filtered.length} kết quả
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  className="ca-page-btn"
                  disabled={pageSafe <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  ‹
                </button>
                {Array.from({ length: pageCount }, (_, i) => i + 1).map((n) => (
                  <button
                    key={n}
                    type="button"
                    className={`ca-page-btn ${n === pageSafe ? "ca-page-btn--on" : ""}`}
                    onClick={() => setPage(n)}
                  >
                    {n}
                  </button>
                ))}
                <button
                  type="button"
                  className="ca-page-btn"
                  disabled={pageSafe >= pageCount}
                  onClick={() => setPage((p) => Math.min(pageCount, p + 1))}
                >
                  ›
                </button>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
