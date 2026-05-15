import { useMemo, useState } from "react"
import { Link, Navigate, useSearchParams } from "react-router-dom"
import { Building2, Database, Search, Filter, MoreVertical, Loader2 } from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { useAuthStore } from "@/stores/authStore"
import { usePatchCompanyStatus, useTenantsDirectory } from "@/hooks/useSuperAdmin"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import type { TenantDirectoryRow } from "@/services/systemAdmin.service"
import "./SuperAdminTenantsPage.css"

function formatBytes(n: number) {
  if (!n || n < 0) return "0 B"
  const u = ["B", "KB", "MB", "GB", "TB"]
  let i = 0
  let v = n
  while (v >= 1024 && i < u.length - 1) {
    v /= 1024
    i++
  }
  return `${v.toFixed(i > 1 ? 1 : 0)} ${u[i]}`
}

function formatRelativeTime(iso: string | null | undefined): string {
  if (!iso) return "Vừa xong"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return "Vừa xong"
  const sec = Math.round((Date.now() - d.getTime()) / 1000)
  if (sec < 60) return "Vừa xong"
  if (sec < 3600) return `${Math.floor(sec / 60)} phút trước`
  if (sec < 86400) return `${Math.floor(sec / 3600)} giờ trước`
  return `${Math.floor(sec / 86400)} ngày trước`
}

function normalizeStatus(row: TenantDirectoryRow): "active" | "pending" | "rejected" | "inactive" {
  const db = String(row.db_status || "").toLowerCase()
  if (db === "pending" || db === "rejected" || db === "inactive") return db
  return "active"
}

function normalizePipeline(row: TenantDirectoryRow): "success" | "running" | "failed" | "idle" {
  const s = String(row.pipeline_ui_status || "").toLowerCase()
  if (s === "success" || s === "running" || s === "failed") return s
  return "idle"
}

function planLabel(planCode?: string) {
  const p = String(planCode || "starter").toLowerCase()
  if (p === "enterprise") return "Enterprise"
  if (p === "pro" || p === "growth" || p === "professional") return "Pro"
  return "Starter"
}

export default function SuperAdminTenantsPage() {
  const role = useAuthStore((s) => s.user?.role)
  const [searchParams, setSearchParams] = useSearchParams()
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "pending" | "rejected" | "inactive">("all")
  const [pipelineFilter, setPipelineFilter] = useState<"all" | "success" | "running" | "failed" | "idle">("all")
  const [search, setSearch] = useState("")
  const [page, setPage] = useState(1)
  const pageSize = 10

  const { data, isPending, refetch } = useTenantsDirectory()
  const patch = usePatchCompanyStatus()
  const rows = data ?? []

  const pendingOnly = searchParams.get("filter") === "pending_only"

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return rows
      .filter((r) => {
        if (pendingOnly && normalizeStatus(r) !== "pending") return false
        if (statusFilter !== "all" && normalizeStatus(r) !== statusFilter) return false
        if (pipelineFilter !== "all" && normalizePipeline(r) !== pipelineFilter) return false
        if (!q) return true
        const hay = [r.company_id, r.name, r.admin_email, r.admin_name]
          .map((x) => String(x || "").toLowerCase())
          .join(" ")
        return hay.includes(q)
      })
      .sort((a, b) => {
        const ad = new Date(a.created_at || 0).getTime()
        const bd = new Date(b.created_at || 0).getTime()
        return bd - ad
      })
  }, [rows, pendingOnly, statusFilter, pipelineFilter, search])

  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize))
  const safePage = Math.min(page, totalPages)
  const start = (safePage - 1) * pageSize
  const pageRows = filtered.slice(start, start + pageSize)

  const totalTenants = filtered.length
  const activeCount = filtered.filter((r) => normalizeStatus(r) === "active").length
  const failedCount = filtered.filter((r) => normalizePipeline(r) === "failed").length
  const totalStorage = filtered.reduce((sum, r) => sum + Number(r.storage_bytes || 0), 0)
  const totalQuota = filtered.reduce((sum, r) => sum + Number(r.storage_quota_bytes || 0), 0)

  const setPendingOnly = (on: boolean) => {
    setSearchParams((prev) => {
      const n = new URLSearchParams(prev)
      if (on) n.set("filter", "pending_only")
      else n.delete("filter")
      return n
    })
    setPage(1)
  }

  const handleApprove = (row: TenantDirectoryRow) => {
    patch.mutate({ companyId: row.company_id, status: "active" }, { onSuccess: () => void refetch() })
  }

  const handleReject = (row: TenantDirectoryRow) => {
    const reason = window.prompt(`Lý do từ chối "${row.name || row.company_id}"?`, "Không đủ hồ sơ")
    if (!reason || !reason.trim()) return
    patch.mutate(
      { companyId: row.company_id, status: "rejected", rejected_reason: reason.trim() },
      { onSuccess: () => void refetch() }
    )
  }

  if (role !== "SuperAdmin") return <Navigate to={getPostLoginPath(role)} replace />

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "SuperAdmin" }, { label: "Công ty / Tenant" }]}
      title="Công ty / Tenant"
      subtitle="Quản lý vòng đời, pipeline và trạng thái vận hành từng tenant"
    >
      <div className="sat-tenants">
        <div className="sat-top-actions">
          <button
            className={`sat-btn sat-btn-outline ${pendingOnly ? "sat-btn-outline-active" : ""}`}
            type="button"
            onClick={() => setPendingOnly(!pendingOnly)}
          >
            <Filter size={14} />
            {pendingOnly ? "Đang lọc chờ duyệt" : "Lọc chờ duyệt"}
          </button>
          <Link to="/platform/tenants/new" className="sat-btn sat-btn-primary">
            + Tạo công ty
          </Link>
        </div>

        <section className="sat-kpis">
          <article className="sat-kpi-card">
            <div className="sat-kpi-icon sat-kpi-icon-violet"><Building2 size={18} /></div>
            <div><p className="sat-kpi-label">Tổng tenant</p><p className="sat-kpi-value">{totalTenants}</p></div>
          </article>
          <article className="sat-kpi-card">
            <div className="sat-kpi-icon sat-kpi-icon-green">✓</div>
            <div><p className="sat-kpi-label">Đang hoạt động</p><p className="sat-kpi-value">{activeCount}</p></div>
          </article>
          <article className="sat-kpi-card">
            <div className="sat-kpi-icon sat-kpi-icon-red">!</div>
            <div><p className="sat-kpi-label">Pipeline lỗi</p><p className="sat-kpi-value">{failedCount}</p></div>
          </article>
          <article className="sat-kpi-card">
            <div className="sat-kpi-icon sat-kpi-icon-blue"><Database size={18} /></div>
            <div>
              <p className="sat-kpi-label">Tổng dung lượng</p>
              <p className="sat-kpi-value">{formatBytes(totalStorage)}</p>
              <p className="sat-kpi-sub">/ {formatBytes(totalQuota || 40 * 1024 ** 3)} pool</p>
            </div>
          </article>
        </section>

        <section className="sat-filters">
          <select className="sat-select" value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value as typeof statusFilter); setPage(1) }}>
            <option value="all">Trạng thái: Tất cả</option>
            <option value="active">Trạng thái: Active</option>
            <option value="pending">Trạng thái: Pending</option>
            <option value="rejected">Trạng thái: Rejected</option>
            <option value="inactive">Trạng thái: Inactive</option>
          </select>
          <select className="sat-select" value={pipelineFilter} onChange={(e) => { setPipelineFilter(e.target.value as typeof pipelineFilter); setPage(1) }}>
            <option value="all">Pipeline: Tất cả</option>
            <option value="success">Pipeline: Success</option>
            <option value="running">Pipeline: Đang chạy</option>
            <option value="failed">Pipeline: Lỗi</option>
            <option value="idle">Pipeline: Idle</option>
          </select>
          <label className="sat-search">
            <Search size={14} />
            <input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1) }} placeholder="Tìm theo tên công ty, email, mã tenant..." />
          </label>
        </section>

        <div className="sat-table-wrap">
          <table className="sat-table">
            <thead>
              <tr>
                <th>Công ty</th><th>Trạng thái</th><th>Pipeline</th><th>Storage</th><th>Người dùng</th><th>Sync gần nhất</th><th>Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {isPending ? (
                <tr><td colSpan={7} className="sat-empty"><Loader2 className="sat-spin" size={16} /> Đang tải dữ liệu...</td></tr>
              ) : pageRows.length === 0 ? (
                <tr><td colSpan={7} className="sat-empty">Không có tenant phù hợp bộ lọc.</td></tr>
              ) : (
                pageRows.map((r) => {
                  const dbStatus = normalizeStatus(r)
                  const pipe = normalizePipeline(r)
                  const plan = planLabel(r.plan_code)
                  const statusText = dbStatus === "active" ? "Active" : dbStatus === "pending" ? "Pending" : dbStatus === "rejected" ? "Rejected" : "Inactive"
                  const pipeText = pipe === "success" ? "Success" : pipe === "running" ? "Đang chạy" : pipe === "failed" ? "Lỗi" : "Idle"
                  const used = Number(r.storage_bytes || 0)
                  const cap = Math.max(Number(r.storage_quota_bytes || 10 * 1024 ** 3), 1)
                  const pct = Math.round((used / cap) * 100)

                  return (
                    <tr key={r.company_id}>
                      <td>
                        <div className="sat-company-name">{r.name || r.company_id}</div>
                        <div className="sat-company-sub">{r.admin_email || "—"}</div>
                        <div className="sat-company-meta"><span className="sat-code">{r.company_id}</span><span className="sat-plan">{plan}</span></div>
                      </td>
                      <td><span className={`sat-pill sat-pill-${dbStatus}`}>● {statusText}</span></td>
                      <td><span className={`sat-pill sat-pill-pipe-${pipe}`}>{pipeText}</span></td>
                      <td>
                        <div className="sat-storage-bar"><div className="sat-storage-fill" style={{ width: `${Math.min(100, pct)}%` }} /></div>
                        <div className="sat-storage-text">{formatBytes(used)} / {formatBytes(cap)}</div>
                      </td>
                      <td>{Number(r.user_count || 0)}</td>
                      <td>{formatRelativeTime(r.last_sync_at)}</td>
                      <td>
                        <div className="sat-row-actions">
                          {dbStatus === "pending" ? (
                            <>
                              <button type="button" className="sat-mini-btn sat-mini-btn-ok" onClick={() => handleApprove(r)}>Duyệt</button>
                              <button type="button" className="sat-mini-btn sat-mini-btn-bad" onClick={() => handleReject(r)}>Từ chối</button>
                            </>
                          ) : (
                            <button type="button" className="sat-more-btn" title="Chi tiết tenant"><MoreVertical size={15} /></button>
                          )}
                        </div>
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>

        <div className="sat-pagination">
          <span>Hiển thị {filtered.length === 0 ? 0 : start + 1}–{Math.min(start + pageSize, filtered.length)} trong {filtered.length} công ty</span>
          <div className="sat-page-controls">
            <button type="button" className="sat-page-btn" disabled={safePage <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>{"<"}</button>
            <span className="sat-page-current">{safePage}</span>
            <button type="button" className="sat-page-btn" disabled={safePage >= totalPages} onClick={() => setPage((p) => Math.min(totalPages, p + 1))}>{">"}</button>
          </div>
        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
