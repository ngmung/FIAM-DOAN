import { Link, Navigate, useNavigate } from "react-router-dom"
import { useCallback, useEffect, useMemo, useState } from "react"
import {
  AlertTriangle,
  Building2,
  Check,
  ChevronRight,
  Crown,
  ExternalLink,
  KeyRound,
  Loader2,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Shield,
  UserCog,
  Users,
} from "lucide-react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import { cn } from "@/lib/utils"
import {
  FIAM_PERMISSION_GROUPS,
  ALL_FIAM_PERMISSION_KEYS,
  type FiamPermissionKey,
} from "@/pages/admin/AdminPermissionsPage"
import { companyAdminService } from "@/services/companyAdmin.service"
import type { SystemUserRow } from "@/services/systemAdmin.service"
import { useSystemAuditLog, useSystemUsers, useTenantsDirectory } from "@/hooks/useSuperAdmin"
import "./SuperAdminPermissionsHubPage.css"

function demoLastActiveHours(userId: number): number {
  return (((userId * 2654435761) >>> 0) % 168) + 1
}

function userInitials(u: SystemUserRow): string {
  const p = (u.full_name || u.username || "?").trim().split(/\s+/)
  if (p.length >= 2) return (p[0][0] + p[p.length - 1][0]).toUpperCase()
  return (p[0]?.slice(0, 2) || "?").toUpperCase()
}

function PermissionToggleBtn({
  allowed,
  onChange,
  label,
}: {
  allowed: boolean
  onChange: (v: boolean) => void
  label: string
}) {
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={allowed}
      title={label}
      aria-label={label}
      onClick={() => onChange(!allowed)}
      className={cn("ph-toggle", allowed && "on")}
    >
      {allowed ? <Check className="size-3.5 stroke-[2.5]" /> : null}
    </button>
  )
}

export default function SuperAdminPermissionsHubPage() {
  const role = useAuthStore((s) => s.user?.role)
  const navigate = useNavigate()
  const qc = useQueryClient()

  const [tenantPickQuery, setTenantPickQuery] = useState("")
  const [selectedTenantId, setSelectedTenantId] = useState("")
  const [userSearch, setUserSearch] = useState("")
  const [ufRole, setUfRole] = useState("all")
  const [ufStatus, setUfStatus] = useState("all")

  const [grants, setGrants] = useState<Record<string, Record<FiamPermissionKey, boolean>>>({})
  const [baselineGrants, setBaselineGrants] = useState<
    Record<string, Record<FiamPermissionKey, boolean>>
  >({})

  const usersQ = useSystemUsers()
  const tenantsQ = useTenantsDirectory()
  const auditQ = useSystemAuditLog()

  const allUsers = usersQ.data ?? []
  const tenants = tenantsQ.data ?? []

  const matrixQ = useQuery({
    queryKey: ["superadmin", "permission-matrix", selectedTenantId],
    queryFn: async () => {
      const res = await companyAdminService.getPermissions(selectedTenantId.trim())
      if (!res) throw new Error("Không tải được ma trận quyền.")
      return res
    },
    enabled: role === "SuperAdmin" && selectedTenantId.trim().length > 0,
  })

  useEffect(() => {
    const d = matrixQ.data
    if (!d?.grants) return
    const g = d.grants as Record<string, Record<FiamPermissionKey, boolean>>
    const copy = JSON.parse(JSON.stringify(g)) as typeof grants
    setGrants(copy)
    setBaselineGrants(JSON.parse(JSON.stringify(g)))
  }, [matrixQ.data])

  const flatPermRows = useMemo(
    () => FIAM_PERMISSION_GROUPS.flatMap((g) => g.items.map((item) => ({ group: g.group, ...item }))),
    []
  )

  const filteredTenants = useMemo(() => {
    const q = tenantPickQuery.trim().toLowerCase()
    let list = tenants
    if (q) {
      list = list.filter(
        (t) =>
          (t.company_id || "").toLowerCase().includes(q) ||
          (t.name || "").toLowerCase().includes(q)
      )
    }
    return list.slice(0, 80)
  }, [tenants, tenantPickQuery])

  const selectedTenantRow = useMemo(
    () => tenants.find((t) => t.company_id === selectedTenantId) ?? null,
    [tenants, selectedTenantId]
  )

  const tenantsWithCompanyAdmin = useMemo(() => {
    const s = new Set<string>()
    for (const u of allUsers) {
      if (u.role !== "CompanyAdmin") continue
      for (const cid of (u.company_ids || "").split(",").map((x) => x.trim()).filter(Boolean)) {
        s.add(cid)
      }
    }
    return s
  }, [allUsers])

  const kpis = useMemo(() => {
    let companyAdmins = 0
    let accountants = 0
    let pending = 0
    let inactive = 0
    for (const u of allUsers) {
      const st = (u.status || "").toLowerCase()
      if (st === "invited" || st === "pending") pending++
      if (st === "inactive") inactive++
      if (u.role === "CompanyAdmin") companyAdmins++
      if (u.role === "Accountant") accountants++
    }
    const missingAdmin = tenants.filter((t) => !tenantsWithCompanyAdmin.has(t.company_id)).length
    return { companyAdmins, accountants, pending, inactive, missingAdmin, total: allUsers.length }
  }, [allUsers, tenants, tenantsWithCompanyAdmin])

  const permissionAudit = useMemo(() => {
    const rows = auditQ.data?.data ?? []
    const cutoff = Date.now() - 7 * 86400_000
    return rows
      .filter((r) => {
        const cat = (r.event_category || "").toLowerCase()
        const act = (r.action || "").toLowerCase()
        const d = (r.detail || "").toLowerCase()
        if (cat === "permission" || cat === "security") return true
        if (act.includes("permission") || d.includes("quyền") || d.includes("permission")) return true
        return false
      })
      .filter((r) => {
        const t = r.created_at ? new Date(r.created_at).getTime() : 0
        return !Number.isFinite(t) || t >= cutoff
      })
      .slice(0, 24)
  }, [auditQ.data?.data])

  const suspiciousAudit = useMemo(
    () => permissionAudit.filter((r) => (r.severity || "").toLowerCase() === "critical").length,
    [permissionAudit]
  )

  const tenantUsers = useMemo(() => {
    if (!selectedTenantId.trim()) return []
    const tid = selectedTenantId.trim()
    return allUsers.filter((u) =>
      (u.company_ids || "")
        .split(",")
        .map((x) => x.trim())
        .includes(tid)
    )
  }, [allUsers, selectedTenantId])

  const filteredTenantUsers = useMemo(() => {
    const q = userSearch.trim().toLowerCase()
    return tenantUsers.filter((u) => {
      if (q) {
        const blob = `${u.full_name} ${u.email} ${u.username}`.toLowerCase()
        if (!blob.includes(q)) return false
      }
      if (ufRole !== "all" && u.role !== ufRole) return false
      if (ufStatus !== "all" && (u.status || "").toLowerCase() !== ufStatus) return false
      return true
    })
  }, [tenantUsers, userSearch, ufRole, ufStatus])

  const matrixUsers = matrixQ.data?.users ?? []

  const setCell = useCallback((userId: string, key: FiamPermissionKey, value: boolean) => {
    setGrants((prev) => ({
      ...prev,
      [userId]: { ...prev[userId], [key]: value },
    }))
  }, [])

  const resetDraft = () => {
    setGrants(JSON.parse(JSON.stringify(baselineGrants)))
  }

  const saveMut = useMutation({
    mutationFn: async () => {
      const tid = selectedTenantId.trim()
      if (!tid) throw new Error("Chọn tenant.")
      const payload: Record<string, Record<string, boolean>> = {}
      for (const u of matrixUsers) {
        const row = grants[u.id]
        if (!row) continue
        payload[u.id] = {}
        for (const k of ALL_FIAM_PERMISSION_KEYS) {
          payload[u.id][k] = Boolean(row[k])
        }
      }
      const res = await companyAdminService.savePermissions(payload, tid)
      if (!res.ok) throw new Error(res.message || "Lưu thất bại")
      return res
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["superadmin", "permission-matrix", selectedTenantId] })
      void qc.invalidateQueries({ queryKey: ["system", "audit"] })
      window.alert("Đã lưu ma trận quyền.")
    },
    onError: (e) => window.alert(e instanceof Error ? e.message : "Lỗi"),
  })

  const openFullMatrix = () => {
    if (!selectedTenantId.trim()) {
      window.alert("Chọn tenant trước.")
      return
    }
    navigate(`/admin/permissions?company_id=${encodeURIComponent(selectedTenantId.trim())}`)
  }

  const notImplemented = (a: string) =>
    window.alert(`${a}: cần API bổ sung (RBAC nâng cao).`)

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  const matrixReady =
    selectedTenantId.trim() && !matrixQ.isLoading && matrixUsers.length > 0 && Object.keys(grants).length > 0

  return (
    <ErpWorkbenchShell
      className="ph-shell"
      breadcrumbs={[{ label: "SuperAdmin" }, { label: "Phân quyền" }]}
      title="IAM / RBAC — Phân quyền đa tenant"
      subtitle="Kiểm soát quyền theo user trong từng công ty (user_fiam_permissions + GET/PUT /api/company/permissions). Chọn tenant để chỉnh ma trận trực tiếp tại đây."
      actions={
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" className="text-xs" asChild>
            <Link to="/platform/system/users">Người dùng hệ thống</Link>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="text-xs gap-1"
            onClick={openFullMatrix}
          >
            <ExternalLink className="size-3.5" />
            Mở trang phân quyền đầy đủ
          </Button>
        </div>
      }
    >
      <div className="ph-page">
        {/* SECTION 1 — Access overview */}
        <div className="ph-kpi-grid" aria-label="Tổng quan quyền">
          <div className="ph-kpi">
            <p className="ph-kpi-lbl">Tổng user</p>
            <p className="ph-kpi-val">{usersQ.isPending ? "…" : kpis.total}</p>
            <p className="ph-kpi-sub">Toàn hệ thống</p>
          </div>
          <div className="ph-kpi">
            <p className="ph-kpi-lbl">Company Admin</p>
            <p className="ph-kpi-val">{usersQ.isPending ? "…" : kpis.companyAdmins}</p>
            <p className="ph-kpi-sub">Quản trị tenant</p>
          </div>
          <div className="ph-kpi">
            <p className="ph-kpi-lbl">Accountant</p>
            <p className="ph-kpi-val">{usersQ.isPending ? "…" : kpis.accountants}</p>
            <p className="ph-kpi-sub">Nghiệp vụ / AI</p>
          </div>
          <div className="ph-kpi">
            <p className="ph-kpi-lbl">Pending / invite</p>
            <p className="ph-kpi-val">{usersQ.isPending ? "…" : kpis.pending}</p>
            <p className="ph-kpi-sub">Chưa kích hoạt</p>
          </div>
          <div className="ph-kpi">
            <p className="ph-kpi-lbl">Inactive</p>
            <p className="ph-kpi-val">{usersQ.isPending ? "…" : kpis.inactive}</p>
            <p className="ph-kpi-sub">Khóa / tạm dừng</p>
          </div>
          <div className="ph-kpi">
            <p className="ph-kpi-lbl">Tenant thiếu admin</p>
            <p className="ph-kpi-val">{tenantsQ.isPending ? "…" : kpis.missingAdmin}</p>
            <p className="ph-kpi-sub">Không có CompanyAdmin</p>
          </div>
          <div className="ph-kpi">
            <p className="ph-kpi-lbl">Audit nghiêm trọng</p>
            <p className="ph-kpi-val">{auditQ.isPending ? "…" : suspiciousAudit}</p>
            <p className="ph-kpi-sub">7 ngày · permission/security</p>
          </div>
        </div>

        {/* Role hierarchy */}
        <div className="ph-hierarchy" aria-label="Phân cấp FIAM">
          <Crown className="size-3.5 text-violet-600 shrink-0" />
          <span className="ph-hier-step font-extrabold text-violet-900">SuperAdmin</span>
          <ChevronRight className="size-3.5 text-slate-400 ph-hier-sep" />
          <span className="ph-hier-step text-blue-900">CompanyAdmin</span>
          <ChevronRight className="size-3.5 text-slate-400 ph-hier-sep" />
          <span className="ph-hier-step text-sky-900">Manager</span>
          <ChevronRight className="size-3.5 text-slate-400 ph-hier-sep" />
          <span className="ph-hier-step text-slate-700">Accountant</span>
        </div>

        {/* SECTION 2 — Tenant selector */}
        <div className="ph-panel">
          <div className="ph-panel-head flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-2">
              <Building2 className="size-3.5" />
              Chọn tenant (IAM scope)
            </span>
            {selectedTenantId ? (
              <Button type="button" variant="outline" size="sm" className="text-xs h-7" onClick={openFullMatrix}>
                Cài đặt mặc định quyền →
              </Button>
            ) : null}
          </div>
          <div className="p-3 space-y-2 border-b border-slate-100">
            <div className="relative">
              <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 size-3.5 text-slate-400" />
              <input
                className="ph-search w-full pl-8"
                placeholder="Tìm tenant theo mã hoặc tên…"
                value={tenantPickQuery}
                onChange={(e) => setTenantPickQuery(e.target.value)}
              />
            </div>
            <div className="flex flex-wrap gap-1 max-h-28 overflow-y-auto">
              {filteredTenants.length === 0 ? (
                <span className="text-xs text-slate-500">Không có tenant khớp.</span>
              ) : (
                filteredTenants.map((t) => (
                  <button
                    key={t.company_id}
                    type="button"
                    className={cn(
                      "rounded-lg border px-2 py-1 text-[11px] font-semibold transition-colors",
                      selectedTenantId === t.company_id
                        ? "border-violet-500 bg-violet-50 text-violet-900"
                        : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
                    )}
                    onClick={() => setSelectedTenantId(t.company_id)}
                  >
                    <span className="font-mono">{t.company_id}</span>
                    {t.name ? <span className="text-slate-500 font-normal"> — {t.name}</span> : null}
                  </button>
                ))
              )}
            </div>
          </div>

          {selectedTenantRow ? (
            <dl className="ph-tenant-meta">
              <div>
                <dt>Tenant ID</dt>
                <dd className="font-mono">{selectedTenantRow.company_id}</dd>
              </div>
              <div>
                <dt>Tên</dt>
                <dd>{selectedTenantRow.name || "—"}</dd>
              </div>
              <div>
                <dt>Gói</dt>
                <dd>{(selectedTenantRow.plan_code || "starter").toUpperCase()}</dd>
              </div>
              <div>
                <dt>User (dir)</dt>
                <dd>{selectedTenantRow.user_count ?? "—"}</dd>
              </div>
              <div>
                <dt>Admin email</dt>
                <dd className="text-xs font-normal break-all">{selectedTenantRow.admin_email || "—"}</dd>
              </div>
            </dl>
          ) : selectedTenantId ? (
            <p className="px-4 py-2 text-xs text-amber-800 bg-amber-50">Tenant không có trong directory snapshot.</p>
          ) : null}
        </div>

        {/* SECTION 3 — User access table */}
        {selectedTenantId ? (
          <div className="ph-panel">
            <div className="ph-panel-head flex items-center gap-2">
              <Users className="size-3.5" />
              User access — {selectedTenantId}
            </div>
            <div className="ph-control">
              <input
                className="ph-search"
                placeholder="Tìm user trong tenant…"
                value={userSearch}
                onChange={(e) => setUserSearch(e.target.value)}
              />
              <select className="ph-select" value={ufRole} onChange={(e) => setUfRole(e.target.value)}>
                <option value="all">Vai trò: tất cả</option>
                <option value="CompanyAdmin">CompanyAdmin</option>
                <option value="Manager">Manager</option>
                <option value="Accountant">Accountant</option>
                <option value="SuperAdmin">SuperAdmin</option>
              </select>
              <select className="ph-select" value={ufStatus} onChange={(e) => setUfStatus(e.target.value)}>
                <option value="all">Trạng thái: tất cả</option>
                <option value="active">active</option>
                <option value="inactive">inactive</option>
                <option value="invited">invited</option>
                <option value="pending">pending</option>
              </select>
            </div>
            <div className="overflow-x-auto">
              <table className="ph-user-table">
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Vai trò</th>
                    <th>Trạng thái</th>
                    <th>Last active*</th>
                    <th>Quyền (bật)</th>
                    <th>Thao tác</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredTenantUsers.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="text-center py-8 text-slate-500 text-xs">
                        Khóm user khớp (hoặc chưa gán vào user_companies).
                      </td>
                    </tr>
                  ) : (
                    filteredTenantUsers.map((u) => {
                      const g = grants[String(u.id)]
                      const onCount = g
                        ? ALL_FIAM_PERMISSION_KEYS.filter((k) => g[k]).length
                        : 0
                      return (
                        <tr key={u.id}>
                          <td>
                            <div className="flex items-center gap-2 min-w-0">
                              <Avatar className="size-7 shrink-0">
                                <AvatarFallback className="text-[10px] font-bold bg-violet-100 text-violet-900">
                                  {userInitials(u)}
                                </AvatarFallback>
                              </Avatar>
                              <div className="min-w-0">
                                <div className="font-semibold text-slate-900 truncate">{u.full_name}</div>
                                <div className="text-[10px] text-slate-500 truncate">{u.email}</div>
                              </div>
                            </div>
                          </td>
                          <td>
                            <span
                              className={cn(
                                "text-[10px] font-bold px-1.5 py-0.5 rounded",
                                u.role === "SuperAdmin" && "bg-violet-100 text-violet-900",
                                u.role === "CompanyAdmin" && "bg-blue-100 text-blue-900",
                                u.role === "Manager" && "bg-sky-100 text-sky-900",
                                u.role === "Accountant" && "bg-slate-100 text-slate-800"
                              )}
                            >
                              {u.role}
                            </span>
                          </td>
                          <td className="text-[11px]">{u.status}</td>
                          <td className="text-[11px] text-slate-600 whitespace-nowrap">
                            ~{demoLastActiveHours(u.id)}h*
                          </td>
                          <td className="text-[11px] tabular-nums">
                            {matrixQ.isLoading ? "…" : `${onCount}/${ALL_FIAM_PERMISSION_KEYS.length}`}
                          </td>
                          <td>
                            <div className="ph-actions">
                              <button type="button" className="ph-act" onClick={() => notImplemented("Gán role")}>
                                Gán role
                              </button>
                              <button type="button" className="ph-act" onClick={() => notImplemented("Clone quyền")}>
                                Clone
                              </button>
                              <button type="button" className="ph-act ph-act--d" onClick={() => notImplemented("Suspend")}>
                                Suspend
                              </button>
                            </div>
                          </td>
                        </tr>
                      )
                    })
                  )}
                </tbody>
              </table>
            </div>
            <p className="px-3 pb-2 text-[10px] text-slate-400">* Last active = demo fingerprint (chưa có cột DB).</p>
          </div>
        ) : null}

        {/* SECTION 4 — Permission matrix */}
        {selectedTenantId ? (
          <div className="ph-panel">
            <div className="ph-panel-head flex flex-wrap items-center justify-between gap-2">
              <span className="flex items-center gap-2">
                <KeyRound className="size-3.5 text-violet-600" />
                Ma trận quyền theo user
              </span>
              <div className="flex flex-wrap gap-1">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-7 text-xs"
                  disabled={matrixQ.isFetching || saveMut.isPending}
                  onClick={() => void matrixQ.refetch()}
                >
                  <RefreshCw className={cn("size-3", matrixQ.isFetching && "animate-spin")} />
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-7 text-xs"
                  disabled={!matrixReady || saveMut.isPending}
                  onClick={resetDraft}
                >
                  <RotateCcw className="size-3" />
                  Rollback nháp
                </Button>
                <Button
                  type="button"
                  size="sm"
                  className="h-7 text-xs bg-violet-600 hover:bg-violet-700"
                  disabled={!matrixReady || saveMut.isPending}
                  onClick={() => saveMut.mutate()}
                >
                  {saveMut.isPending ? (
                    <Loader2 className="size-3 animate-spin" />
                  ) : (
                    <Save className="size-3" />
                  )}
                  Lưu
                </Button>
              </div>
            </div>
            {matrixQ.isLoading ? (
              <div className="p-8 text-center text-slate-500 text-sm">
                <Loader2 className="inline size-5 animate-spin mr-2 align-middle" />
                Đang tải ma trận…
              </div>
            ) : matrixQ.isError ? (
              <p className="p-4 text-sm text-red-700">{matrixQ.error instanceof Error ? matrixQ.error.message : "Lỗi"}</p>
            ) : matrixUsers.length === 0 ? (
              <div className="p-6 text-sm text-slate-600">
                Chưa có user trong tenant để gán quyền.{" "}
                <Link to="/admin/users" className="text-violet-600 font-semibold">
                  Mời nhân viên
                </Link>
              </div>
            ) : (
              <div className="ph-perm-wrap">
                <table className="ph-perm-table">
                  <thead>
                    <tr>
                      <th className="ph-sticky-l">Module / quyền</th>
                      {matrixUsers.map((u) => (
                        <th key={u.id} className="max-w-[76px]">
                          <div className="flex flex-col items-center gap-0.5">
                            <span className="text-[10px] font-bold leading-tight text-center line-clamp-2">{u.name}</span>
                            <span className="text-[9px] font-normal text-slate-500">{u.role}</span>
                          </div>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {flatPermRows.map((row) => (
                      <tr key={row.key}>
                        <td className="ph-sticky-l">
                          <div className="text-[10px] font-bold text-slate-500">{row.group}</div>
                          <div className="text-[11px] text-slate-800">{row.label}</div>
                          <code className="text-[9px] text-slate-400">{row.key}</code>
                        </td>
                        {matrixUsers.map((u) => {
                          const allowed = Boolean(grants[u.id]?.[row.key])
                          return (
                            <td key={`${u.id}-${row.key}`}>
                              <PermissionToggleBtn
                                allowed={allowed}
                                onChange={(v) => setCell(u.id, row.key, v)}
                                label={`${u.name} · ${row.label}`}
                              />
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-slate-200 bg-slate-50/80 px-4 py-8 text-center text-sm text-slate-600">
            <Shield className="size-10 mx-auto mb-3 text-slate-400" />
            Chọn một <strong>tenant</strong> ở trên để tải user access và ma trận quyền (RBAC trong công ty).
          </div>
        )}

        {/* SECTION 5 — Security activity */}
        <div className="ph-panel">
          <div className="ph-panel-head flex items-center gap-2">
            <AlertTriangle className="size-3.5 text-amber-600" />
            Nhật ký thay đổi quyền (7 ngày)
          </div>
          <div className="ph-audit">
            {auditQ.isPending ? (
              <p className="text-xs text-slate-500">Đang tải audit…</p>
            ) : permissionAudit.length === 0 ? (
              <p className="text-xs text-slate-500">Chưa có sự kiện permission gần đây.</p>
            ) : (
              permissionAudit.map((ev) => (
                <div key={ev.id} className="ph-audit-item">
                  <div className="font-semibold text-slate-900 flex flex-wrap gap-2 items-center">
                    {ev.username || "—"}
                    {ev.severity ? (
                      <span
                        className={cn(
                          "text-[10px] px-1.5 py-0.5 rounded",
                          ev.severity === "critical" && "bg-red-100 text-red-800",
                          ev.severity === "warning" && "bg-amber-100 text-amber-900",
                          ev.severity === "info" && "bg-slate-100 text-slate-700"
                        )}
                      >
                        {ev.severity}
                      </span>
                    ) : null}
                  </div>
                  <div className="text-[11px] text-violet-700 font-medium mt-0.5">{ev.action}</div>
                  <div className="text-[10px] text-slate-500 mt-0.5">{ev.created_at}</div>
                  {ev.detail ? <div className="text-[11px] text-slate-600 mt-1">{ev.detail}</div> : null}
                  {ev.tenant_id ? (
                    <div className="text-[10px] text-slate-500 mt-1">Tenant: {ev.tenant_id}</div>
                  ) : null}
                </div>
              ))
            )}
          </div>
        </div>

        <div className="flex flex-wrap gap-2 justify-end">
          <Button type="button" variant="outline" size="sm" className="text-xs gap-1" asChild>
            <Link to="/platform/audit">
              <UserCog className="size-3.5" />
              Mở audit toàn hệ thống
            </Link>
          </Button>
        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
