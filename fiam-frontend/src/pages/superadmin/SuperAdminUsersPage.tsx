import { Link, Navigate } from "react-router-dom"
import { useCallback, useMemo, useState } from "react"
import {
  Activity,
  AlertTriangle,
  Eye,
  Loader2,
  Lock,
  MoreHorizontal,
  Pencil,
  RefreshCw,
  Shield,
  ShieldCheck,
  Upload,
  UserPlus,
  Users,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import { useSystemAuditLog, useSystemUsers, useTenantsDirectory } from "@/hooks/useSuperAdmin"
import type { SystemUserRow } from "@/services/systemAdmin.service"
import { cn } from "@/lib/utils"
import "./SuperAdminUsersPage.css"

type LastActiveFilter = "all" | "h24" | "d7" | "d30" | "stale"
type DrawerTab = "overview" | "activity" | "tenants" | "security" | "audit"

const ROLE_RANK: Record<string, number> = {
  SuperAdmin: 4,
  CompanyAdmin: 3,
  Manager: 2,
  Accountant: 1,
}

function roleRank(role: string): number {
  return ROLE_RANK[role] ?? 0
}

/** Chỉ số ước lượng cho tới khi DB có last_login / MFA thật */
function demoDerived(userId: number) {
  const x = (userId * 2654435761) >>> 0
  const online = x % 11 !== 0
  const mfaEnabled = x % 4 !== 0
  const failedLogins = x % 6
  const lastActiveHoursAgo = (x % 168) + 1
  return { online, mfaEnabled, failedLogins, lastActiveHoursAgo }
}

function formatRelativeShort(iso: string | null | undefined): string {
  if (!iso) return "—"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return "—"
  const sec = Math.round((Date.now() - d.getTime()) / 1000)
  if (sec < 60) return "Vừa xong"
  if (sec < 3600) return `${Math.floor(sec / 60)} phút`
  if (sec < 86400) return `${Math.floor(sec / 3600)} giờ`
  return `${Math.floor(sec / 86400)} ngày`
}

function initialsOf(row: SystemUserRow): string {
  if (row.initials?.trim()) return row.initials.trim().slice(0, 3).toUpperCase()
  const parts = (row.full_name || row.username || "?").trim().split(/\s+/)
  if (parts.length >= 2) return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
  return (parts[0]?.slice(0, 2) || "?").toUpperCase()
}

function staleInvite(row: SystemUserRow): boolean {
  if ((row.status || "").toLowerCase() !== "invited" || !row.invited_at) return false
  const t = new Date(row.invited_at).getTime()
  if (!Number.isFinite(t)) return false
  return Date.now() - t > 7 * 86400_000
}

function securityHealth(
  row: SystemUserRow,
  d: ReturnType<typeof demoDerived>
): { level: "ok" | "warn" | "bad"; label: string } {
  const st = (row.status || "").toLowerCase()
  if (st === "inactive") return { level: "bad", label: "🔴 Khóa / inactive" }
  if (d.failedLogins >= 3) return { level: "bad", label: "🔴 Đăng nhập lỗi" }
  if (staleInvite(row)) return { level: "bad", label: "🔴 Invite quá hạn" }
  if (st === "pending" || st === "invited") return { level: "warn", label: "🟠 Chưa kích hoạt" }
  if (!d.mfaEnabled && (row.role === "CompanyAdmin" || row.role === "SuperAdmin"))
    return { level: "warn", label: "🟡 Chưa MFA" }
  if (d.lastActiveHoursAgo > 72) return { level: "warn", label: "🟡 Ít hoạt động" }
  return { level: "ok", label: "🟢 Ổn định" }
}

function lastActiveMatch(d: ReturnType<typeof demoDerived>, f: LastActiveFilter): boolean {
  if (f === "all") return true
  const h = d.lastActiveHoursAgo
  if (f === "h24") return h <= 24
  if (f === "d7") return h <= 168
  if (f === "d30") return h <= 720
  if (f === "stale") return h > 168
  return true
}

export default function SuperAdminUsersPage() {
  const role = useAuthStore((s) => s.user?.role)
  const [search, setSearch] = useState("")
  const [roleFilter, setRoleFilter] = useState<string>("all")
  const [tenantFilter, setTenantFilter] = useState<string>("all")
  const [statusFilter, setStatusFilter] = useState<string>("all")
  const [lastFilter, setLastFilter] = useState<LastActiveFilter>("all")
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("overview")
  const [selected, setSelected] = useState<SystemUserRow | null>(null)

  const usersQ = useSystemUsers()
  const tenantsQ = useTenantsDirectory()
  const auditQ = useSystemAuditLog()

  const rawRows = usersQ.data ?? []
  const companyNames = useMemo(() => {
    const m = new Map<string, string>()
    for (const t of tenantsQ.data ?? []) {
      if (t.company_id) m.set(t.company_id, t.name || t.company_id)
    }
    return m
  }, [tenantsQ.data])

  const tenantOptions = useMemo(() => {
    const s = new Set<string>()
    for (const r of rawRows) {
      const ids = (r.company_ids || "").split(",").map((x) => x.trim()).filter(Boolean)
      ids.forEach((id) => s.add(id))
    }
    return [...s].sort()
  }, [rawRows])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return rawRows.filter((r) => {
      if (q) {
        const blob = `${r.username} ${r.full_name} ${r.email}`.toLowerCase()
        if (!blob.includes(q)) return false
      }
      if (roleFilter !== "all" && r.role !== roleFilter) return false
      if (statusFilter !== "all" && (r.status || "").toLowerCase() !== statusFilter) return false
      if (tenantFilter !== "all") {
        const ids = (r.company_ids || "").split(",").map((x) => x.trim())
        if (!ids.includes(tenantFilter)) return false
      }
      const d = demoDerived(r.id)
      if (!lastActiveMatch(d, lastFilter)) return false
      return true
    })
  }, [rawRows, search, roleFilter, statusFilter, tenantFilter, lastFilter])

  const kpis = useMemo(() => {
    const total = rawRows.length
    const active = rawRows.filter((r) => (r.status || "").toLowerCase() === "active").length
    const pendingInvites = rawRows.filter((r) => {
      const s = (r.status || "").toLowerCase()
      return s === "invited" || s === "pending"
    }).length
    const locked = rawRows.filter((r) => (r.status || "").toLowerCase() === "inactive").length
    const onlineNow = rawRows.filter((r) => {
      if ((r.status || "").toLowerCase() !== "active") return false
      return demoDerived(r.id).online
    }).length
    const suspicious = rawRows.filter((r) => securityHealth(r, demoDerived(r.id)).level === "bad").length

    const now = Date.now()
    const monthMs = 30 * 86400_000
    let cur = 0
    let prev = 0
    for (const r of rawRows) {
      const t = r.created_at ? new Date(r.created_at).getTime() : NaN
      if (!Number.isFinite(t)) continue
      const age = now - t
      if (age <= monthMs) cur++
      else if (age <= 2 * monthMs) prev++
    }
    const growthPct = prev > 0 ? Math.round(((cur - prev) / prev) * 100) : cur > 0 ? 100 : 0

    return { total, active, pendingInvites, locked, onlineNow, suspicious, growthPct, cur, prev }
  }, [rawRows])

  const openDrawer = useCallback((row: SystemUserRow) => {
    setSelected(row)
    setDrawerTab("overview")
    setDrawerOpen(true)
  }, [])

  const auditForUser = useMemo(() => {
    if (!selected) return []
    const em = (selected.email || "").toLowerCase()
    const un = (selected.username || "").toLowerCase()
    const rows = auditQ.data?.data ?? []
    return rows.filter((e) => {
      const a = (e.username || "").toLowerCase()
      const d = (e.detail || "").toLowerCase()
      return a === un || d.includes(em) || d.includes(un)
    }).slice(0, 40)
  }, [auditQ.data?.data, selected])

  const notImplemented = (label: string) =>
    window.alert(`${label}: cần API backend (ví dụ PATCH /api/system/users/:id). Giao diện đã sẵn sàng.`)

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "SuperAdmin" }, { label: "Người dùng hệ thống" }]}
      title="Người dùng hệ thống"
      subtitle="Control plane: tăng trưởng user, trạng thái bảo mật ước lượng, moderation. Dữ liệu users + invite từ CSDL; MFA / last login chi tiết sẽ bổ sung sau."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" size="sm" className="text-xs gap-1" disabled>
            <Upload className="size-3.5" />
            Nhập CSV
          </Button>
          <Button type="button" size="sm" className="text-xs gap-1" asChild>
            <Link to="/platform/tenants/new">
              <UserPlus className="size-3.5" />
              Thêm tenant &amp; admin
            </Link>
          </Button>
        </div>
      }
    >
      <div className="su-page">
        {usersQ.isError ? (
          <div className="mb-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-900">
            {usersQ.error instanceof Error ? usersQ.error.message : "Lỗi tải"}
          </div>
        ) : null}

        <div className="su-kpi-grid" aria-label="KPI người dùng">
          <div className="su-kpi su-kpi--vio">
            <p className="su-kpi-lbl">Tổng user</p>
            <p className="su-kpi-val">{usersQ.isPending ? "…" : kpis.total}</p>
            <p className="su-kpi-sub">
              Tăng trưởng ~30 ngày: {kpis.growthPct >= 0 ? "+" : ""}
              {kpis.growthPct}% ({kpis.cur} mới vs {kpis.prev} kỳ trước)
            </p>
          </div>
          <div className="su-kpi su-kpi--em">
            <p className="su-kpi-lbl">Đang hoạt động</p>
            <p className="su-kpi-val">{usersQ.isPending ? "…" : kpis.active}</p>
            <p className="su-kpi-sub">{kpis.total ? `${Math.round((kpis.active / kpis.total) * 100)}% tổng` : "—"}</p>
          </div>
          <div className="su-kpi su-kpi--in">
            <p className="su-kpi-lbl">Online (ước lượng)</p>
            <p className="su-kpi-val">{usersQ.isPending ? "…" : kpis.onlineNow}</p>
            <p className="su-kpi-sub">Heartbeat phiên — demo từ fingerprint</p>
          </div>
          <div className="su-kpi su-kpi--am">
            <p className="su-kpi-lbl">Invite / pending</p>
            <p className="su-kpi-val">{usersQ.isPending ? "…" : kpis.pendingInvites}</p>
            <p className="su-kpi-sub">Chưa kích hoạt đầy đủ</p>
          </div>
          <div className="su-kpi su-kpi--ro">
            <p className="su-kpi-lbl">Khóa (inactive)</p>
            <p className="su-kpi-val">{usersQ.isPending ? "…" : kpis.locked}</p>
            <p className="su-kpi-sub">Cần review</p>
          </div>
          <div className="su-kpi">
            <p className="su-kpi-lbl">Cảnh báo bảo mật</p>
            <p className="su-kpi-val tabular-nums">{usersQ.isPending ? "…" : kpis.suspicious}</p>
            <p className="su-kpi-sub">Invite hết hạn · fail login · inactive</p>
          </div>
        </div>

        <div className="su-hier-legend" aria-label="Phân cấp vai trò">
          <Users className="size-3.5 text-slate-500" />
          <span>Thứ bậc:</span>
          {(
            [
              ["SuperAdmin", 4],
              ["CompanyAdmin", 3],
              ["Manager", 2],
              ["Accountant", 1],
            ] as const
          ).map(([lbl, rk]) => (
            <span key={lbl} className="su-hier-item">
              <span className="su-hier-rank">{rk}</span>
              {lbl}
            </span>
          ))}
        </div>

        <div className="su-control">
          <input
            className="su-search"
            placeholder="Tìm theo tên, email, username…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            aria-label="Tìm user"
          />
          <select
            className="su-select"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            aria-label="Lọc vai trò"
          >
            <option value="all">Vai trò: tất cả</option>
            <option value="SuperAdmin">SuperAdmin</option>
            <option value="CompanyAdmin">CompanyAdmin</option>
            <option value="Manager">Manager</option>
            <option value="Accountant">Accountant</option>
          </select>
          <select
            className="su-select"
            value={tenantFilter}
            onChange={(e) => setTenantFilter(e.target.value)}
            aria-label="Lọc tenant"
          >
            <option value="all">Tenant: tất cả</option>
            {tenantOptions.map((tid) => (
              <option key={tid} value={tid}>
                {companyNames.get(tid) || tid}
              </option>
            ))}
          </select>
          <select
            className="su-select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Lọc trạng thái"
          >
            <option value="all">Trạng thái: tất cả</option>
            <option value="active">active</option>
            <option value="inactive">inactive (khóa)</option>
            <option value="invited">invited</option>
            <option value="pending">pending</option>
          </select>
          <select
            className="su-select"
            value={lastFilter}
            onChange={(e) => setLastFilter(e.target.value as LastActiveFilter)}
            aria-label="Hoạt động gần đây"
          >
            <option value="all">Last active: tất cả</option>
            <option value="h24">≤ 24 giờ</option>
            <option value="d7">≤ 7 ngày</option>
            <option value="d30">≤ 30 ngày</option>
            <option value="stale">&gt; 7 ngày (stale)</option>
          </select>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="h-8 text-xs"
            disabled={usersQ.isPending}
            onClick={() => void usersQ.refetch()}
          >
            <RefreshCw className={cn("size-3.5", usersQ.isPending && "animate-spin")} />
          </Button>
        </div>

        <p className="su-demo-note">
          MFA, last login chi tiết, force logout: hiển thị ước lượng (fingerprint theo user id) cho đến khi backend
          lưu trường thật.
        </p>

        <div className="su-table-wrap">
          <table className="su-table">
            <thead>
              <tr>
                <th>Người dùng</th>
                <th>Vai trò</th>
                <th>Tenant</th>
                <th>Hoạt động</th>
                <th>Trạng thái</th>
                <th>Bảo mật</th>
                <th className="text-right">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {usersQ.isPending ? (
                <tr>
                  <td colSpan={7} className="text-center py-12 text-slate-500">
                    <Loader2 className="inline size-5 animate-spin mr-2 align-middle" />
                    Đang tải…
                  </td>
                </tr>
              ) : filtered.length === 0 ? (
                <tr>
                  <td colSpan={7} className="su-empty">
                    Không có user khớp bộ lọc.
                  </td>
                </tr>
              ) : (
                filtered.map((r) => {
                  const rk = roleRank(r.role)
                  const d = demoDerived(r.id)
                  const sec = securityHealth(r, d)
                  const tenantIds = (r.company_ids || "").split(",").map((x) => x.trim()).filter(Boolean)
                  const tenantLabel =
                    tenantIds.length === 0
                      ? r.role === "SuperAdmin"
                        ? "Toàn hệ thống"
                        : "—"
                      : tenantIds
                          .map((id) => companyNames.get(id) || id)
                          .slice(0, 2)
                          .join(", ") + (tenantIds.length > 2 ? ` +${tenantIds.length - 2}` : "")
                  return (
                    <tr
                      key={r.id}
                      className={cn(selected?.id === r.id && drawerOpen && "is-selected")}
                      onClick={() => openDrawer(r)}
                    >
                      <td>
                        <div className="su-user-cell">
                          <div className="su-online-wrap">
                            <Avatar size="sm" className="size-8">
                              <AvatarFallback className="text-[10px] font-bold bg-violet-100 text-violet-900">
                                {initialsOf(r)}
                              </AvatarFallback>
                            </Avatar>
                            <span
                              className={cn(
                                "su-online-dot",
                                d.online && (r.status || "").toLowerCase() === "active"
                                  ? "su-online-dot--on"
                                  : "su-online-dot--off"
                              )}
                              title={d.online ? "Ước lượng: online" : "Offline / không hoạt động"}
                            />
                          </div>
                          <div className="min-w-0">
                            <div className="font-semibold text-slate-900 truncate">{r.full_name}</div>
                            <div className="text-[11px] text-slate-500 truncate">{r.email}</div>
                            <div className="text-[10px] font-mono text-slate-400">{r.username}</div>
                          </div>
                        </div>
                      </td>
                      <td>
                        <div className="su-role-stack">
                          <span
                            className={cn(
                              "su-role-pill",
                              rk === 4 && "su-role-pill--4",
                              rk === 3 && "su-role-pill--3",
                              rk === 2 && "su-role-pill--2",
                              rk === 1 && "su-role-pill--1",
                              rk === 0 && "su-role-pill--0"
                            )}
                          >
                            L{rk} · {r.role}
                          </span>
                        </div>
                      </td>
                      <td className="text-[11px] text-slate-700 max-w-[10rem]">
                        <span className="line-clamp-2">{tenantLabel}</span>
                        {tenantIds.length ? (
                          <div className="text-[10px] font-mono text-slate-400 truncate">{tenantIds[0]}</div>
                        ) : null}
                      </td>
                      <td className="text-[11px] text-slate-600 whitespace-nowrap">
                        <div className="font-medium text-slate-800">
                          ~{d.lastActiveHoursAgo}h trước
                        </div>
                        <div className="text-slate-400">Tạo {formatRelativeShort(r.created_at)}</div>
                        {r.invited_at ? (
                          <div className="text-cyan-700">Mời {formatRelativeShort(r.invited_at)}</div>
                        ) : null}
                      </td>
                      <td>
                        <span
                          className={cn(
                            "su-status",
                            (r.status || "").toLowerCase() === "active" && "su-status--active",
                            (r.status || "").toLowerCase() === "inactive" && "su-status--inactive",
                            (r.status || "").toLowerCase() === "invited" && "su-status--invited",
                            (r.status || "").toLowerCase() === "pending" && "su-status--pending"
                          )}
                        >
                          {r.status}
                        </span>
                      </td>
                      <td>
                        <div className="flex flex-col gap-0.5">
                          <span className={cn("su-sec-pill", `su-sec-pill--${sec.level === "ok" ? "ok" : sec.level === "bad" ? "bad" : "warn"}`)}>
                            {sec.label}
                          </span>
                          <span className="text-[10px] text-slate-500">
                            MFA {d.mfaEnabled ? "bật" : "tắt"} · fail {d.failedLogins}
                          </span>
                        </div>
                      </td>
                      <td className="su-actions" onClick={(e) => e.stopPropagation()}>
                        <Button type="button" variant="ghost" size="icon" className="size-8" onClick={() => openDrawer(r)}>
                          <Eye className="size-4" />
                        </Button>
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild>
                            <Button type="button" variant="ghost" size="icon" className="size-8">
                              <MoreHorizontal className="size-4" />
                            </Button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent align="end" className="w-52">
                            <DropdownMenuItem onClick={() => openDrawer(r)}>
                              <Eye className="size-3.5 mr-2 opacity-70" />
                              Xem / chỉnh drawer
                            </DropdownMenuItem>
                            <DropdownMenuItem onClick={() => notImplemented("Sửa hồ sơ")}>
                              <Pencil className="size-3.5 mr-2 opacity-70" />
                              Sửa user
                            </DropdownMenuItem>
                            <DropdownMenuItem onClick={() => notImplemented("Reset mật khẩu")}>
                              <RefreshCw className="size-3.5 mr-2 opacity-70" />
                              Reset password
                            </DropdownMenuItem>
                            <DropdownMenuItem onClick={() => notImplemented("Khóa / suspend")}>
                              <Lock className="size-3.5 mr-2 opacity-70" />
                              Khóa tài khoản
                            </DropdownMenuItem>
                            <DropdownMenuItem
                              onClick={() =>
                                (r.status || "").toLowerCase() === "invited"
                                  ? notImplemented("Gửi lại invite")
                                  : window.alert("User không ở trạng thái invited.")
                              }
                            >
                              <Upload className="size-3.5 mr-2 opacity-70" />
                              Gửi lại invite
                            </DropdownMenuItem>
                            <DropdownMenuSeparator />
                            <DropdownMenuItem onClick={() => notImplemented("Đổi vai trò")}>
                              <Shield className="size-3.5 mr-2 opacity-70" />
                              Đổi role
                            </DropdownMenuItem>
                            <DropdownMenuItem onClick={() => notImplemented("Force logout")}>
                              <Activity className="size-3.5 mr-2 opacity-70" />
                              Force logout phiên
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
      </div>

      {drawerOpen && selected ? (
        <>
          <button
            type="button"
            className="su-drawer-overlay"
            aria-label="Đóng"
            onClick={() => setDrawerOpen(false)}
          />
          <aside className="su-drawer">
            <div className="su-drawer-head">
              <div className="flex items-start gap-3 min-w-0">
                <Avatar className="size-11 shrink-0">
                  <AvatarFallback className="text-sm font-bold bg-violet-100 text-violet-900">
                    {initialsOf(selected)}
                  </AvatarFallback>
                </Avatar>
                <div className="min-w-0">
                  <h2 className="text-base font-bold text-slate-900 leading-tight truncate">{selected.full_name}</h2>
                  <p className="text-xs text-slate-500 truncate">{selected.email}</p>
                  <p className="text-[11px] font-mono text-slate-400 mt-0.5">{selected.username}</p>
                </div>
              </div>
              <button type="button" className="su-drawer-close" onClick={() => setDrawerOpen(false)}>
                ×
              </button>
            </div>
            <div className="su-drawer-tabs">
              {(
                [
                  ["overview", "Tổng quan"],
                  ["activity", "Hoạt động"],
                  ["tenants", "Tenant"],
                  ["security", "Bảo mật"],
                  ["audit", "Audit"],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={cn("su-drawer-tab", drawerTab === key && "is-on")}
                  onClick={() => setDrawerTab(key)}
                >
                  {label}
                </button>
              ))}
            </div>
            <div className="su-drawer-body">
              {drawerTab === "overview" ? (
                <>
                  <div className="su-dl">
                    <div className="su-dl-row">
                      <span className="su-dl-k">Vai trò</span>
                      <span className="su-dl-v">
                        L{roleRank(selected.role)} · {selected.role}
                      </span>
                    </div>
                    <div className="su-dl-row">
                      <span className="su-dl-k">Trạng thái</span>
                      <span className="su-dl-v">{selected.status}</span>
                    </div>
                    <div className="su-dl-row">
                      <span className="su-dl-k">Tenant</span>
                      <span className="su-dl-v">
                        {!(selected.company_ids || "").trim()
                          ? "—"
                          : (selected.company_ids || "").split(",").map((cidRaw) => {
                              const cid = cidRaw.trim()
                              if (!cid) return null
                              return (
                                <div key={cid}>
                                  <span className="font-mono text-xs">{cid}</span>
                                  {companyNames.get(cid) ? ` · ${companyNames.get(cid)}` : ""}
                                </div>
                              )
                            })}
                      </span>
                    </div>
                    <div className="su-dl-row">
                      <span className="su-dl-k">Số tenant</span>
                      <span className="su-dl-v">
                        {(selected.company_ids || "").split(",").filter((x) => x.trim()).length || 0}
                      </span>
                    </div>
                    <div className="su-dl-row">
                      <span className="su-dl-k">Tạo lúc</span>
                      <span className="su-dl-v">{selected.created_at || "—"}</span>
                    </div>
                    {selected.invited_at ? (
                      <div className="su-dl-row">
                        <span className="su-dl-k">Mời lúc</span>
                        <span className="su-dl-v">
                          {selected.invited_at}
                          {selected.invited_by ? ` · bởi ${selected.invited_by}` : ""}
                        </span>
                      </div>
                    ) : null}
                  </div>
                  <div className="su-quick-actions">
                    <button type="button" className="su-qbtn" onClick={() => notImplemented("Đổi mật khẩu")}>
                      Đổi mật khẩu
                    </button>
                    <button type="button" className="su-qbtn su-qbtn--danger" onClick={() => notImplemented("Khóa TK")}>
                      Khóa tài khoản
                    </button>
                    <button type="button" className="su-qbtn" onClick={() => notImplemented("Resend invite")}>
                      Resend invite
                    </button>
                    <button type="button" className="su-qbtn" onClick={() => notImplemented("Force logout")}>
                      Force logout
                    </button>
                  </div>
                </>
              ) : null}
              {drawerTab === "activity" ? (
                <div className="su-dl">
                  {(() => {
                    const d = demoDerived(selected.id)
                    return (
                      <>
                        <div className="su-dl-row">
                          <span className="su-dl-k">Last active</span>
                          <span className="su-dl-v">Ước lượng ~{d.lastActiveHoursAgo} giờ trước</span>
                        </div>
                        <div className="su-dl-row">
                          <span className="su-dl-k">Failed login</span>
                          <span className="su-dl-v">{d.failedLogins} (demo)</span>
                        </div>
                        <div className="su-dl-row">
                          <span className="su-dl-k">Phiên ước lượng</span>
                          <span className="su-dl-v">{d.online ? "Có thể đang online" : "Không"}</span>
                        </div>
                        <div className="su-dl-row">
                          <span className="su-dl-k">Thiết bị</span>
                          <span className="su-dl-v">{d.online ? "Windows · Chrome (demo)" : "— (demo)"}</span>
                        </div>
                        <div className="su-dl-row">
                          <span className="su-dl-k">Invite stale</span>
                          <span className="su-dl-v">{staleInvite(selected) ? "Có — cần xử lý" : "Không"}</span>
                        </div>
                      </>
                    )
                  })()}
                </div>
              ) : null}
              {drawerTab === "tenants" ? (
                <ul className="space-y-2 text-sm">
                  {(selected.company_ids || "")
                    .split(",")
                    .map((x) => x.trim())
                    .filter(Boolean)
                    .map((cid) => (
                      <li key={cid} className="rounded-lg border border-slate-200 p-2">
                        <div className="font-mono text-xs font-bold">{cid}</div>
                        <div className="text-slate-600">{companyNames.get(cid) || "—"}</div>
                        <Link
                          to={`/platform/tenants?highlight=${encodeURIComponent(cid)}`}
                          className="text-xs text-violet-600 font-semibold mt-1 inline-block"
                        >
                          Mở tenant →
                        </Link>
                      </li>
                    ))}
                  {!(selected.company_ids || "").trim() ? (
                    <li className="text-slate-500 text-sm">Không gán tenant (ví dụ SuperAdmin).</li>
                  ) : null}
                </ul>
              ) : null}
              {drawerTab === "security" ? (
                <div className="su-dl">
                  {(() => {
                    const d = demoDerived(selected.id)
                    const sh = securityHealth(selected, d)
                    return (
                      <>
                        <div className="su-dl-row">
                          <span className="su-dl-k">Tổng quan</span>
                          <span className="su-dl-v">{sh.label}</span>
                        </div>
                        <div className="su-dl-row">
                          <span className="su-dl-k">MFA</span>
                          <span className="su-dl-v flex items-center gap-1">
                            {d.mfaEnabled ? (
                              <>
                                <ShieldCheck className="size-3.5 text-emerald-600" /> Bật (demo)
                              </>
                            ) : (
                              <>
                                <AlertTriangle className="size-3.5 text-amber-600" /> Tắt — nên bật với admin
                              </>
                            )}
                          </span>
                        </div>
                        <div className="su-dl-row">
                          <span className="su-dl-k">Khóa</span>
                          <span className="su-dl-v">
                            {(selected.status || "").toLowerCase() === "inactive" ? "Đang khóa" : "Không"}
                          </span>
                        </div>
                        <div className="su-dl-row">
                          <span className="su-dl-k">Đăng nhập lỗi</span>
                          <span className="su-dl-v">{d.failedLogins} (giả lập)</span>
                        </div>
                      </>
                    )
                  })()}
                </div>
              ) : null}
              {drawerTab === "audit" ? (
                auditQ.isPending ? (
                  <p className="text-slate-500 text-sm">Đang tải audit…</p>
                ) : auditForUser.length === 0 ? (
                  <p className="text-slate-500 text-sm">Không có dòng audit khớp email/username gần đây.</p>
                ) : (
                  <ul className="su-audit-list">
                    {auditForUser.map((ev) => (
                      <li key={ev.id} className="su-audit-item">
                        <div className="font-semibold text-slate-800">{ev.action || "—"}</div>
                        <div className="text-slate-500 text-[11px] mt-0.5">{ev.created_at || ""}</div>
                        {ev.detail ? <div className="text-slate-600 mt-1">{ev.detail}</div> : null}
                      </li>
                    ))}
                  </ul>
                )
              ) : null}
            </div>
          </aside>
        </>
      ) : null}
    </ErpWorkbenchShell>
  )
}
