import { Link, Navigate } from "react-router-dom"
import { useMemo, useState } from "react"
import {
  Loader2,
  MoreHorizontal,
  RefreshCw,
  Activity,
  AlertCircle,
  CheckCircle2,
  CircleDot,
  XCircle,
} from "lucide-react"
import {
  ResponsiveContainer,
  LineChart,
  Line,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
} from "recharts"
import { ErpWorkbenchShell, ErpContentCard } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import { usePipelineJobs } from "@/hooks/useSuperAdmin"
import { cn } from "@/lib/utils"
import type { PipelineJobRow } from "@/services/systemAdmin.service"
import "./SuperAdminPipelinePage.css"

const STAGE_KEYS = ["Upload", "Validation", "Landing", "Transform", "Mart", "Dashboard"] as const

function passedStage(r: PipelineJobRow, k: number): boolean {
  const st = (r.status || "").toLowerCase()
  const idx = Math.min(Math.max(Number(r.stage_index ?? 0), 0), 5)
  if (st === "success") return true
  if (st === "failed") return k < idx
  if (st === "running") return k < idx
  return k < idx
}

function tenantInitials(name: string | undefined, id: string) {
  const n = String(name || id || "?").trim()
  const parts = n.split(/\s+/).filter(Boolean)
  if (parts.length >= 2) return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
  return n.slice(0, 2).toUpperCase() || "?"
}

function parseTs(s: string | null | undefined): number | null {
  if (!s) return null
  const t = new Date(s).getTime()
  return Number.isNaN(t) ? null : t
}

function startOfTodayMs() {
  const d = new Date()
  d.setHours(0, 0, 0, 0)
  return d.getTime()
}

function JobStatusBadge({ s }: { s: string }) {
  const k = s.toLowerCase()
  const cls =
    k === "running"
      ? "pip-badge pip-badge--run"
      : k === "success"
        ? "pip-badge pip-badge--ok"
        : k === "failed"
          ? "pip-badge pip-badge--fail"
          : k === "cancelled"
            ? "pip-badge pip-badge--muted"
            : "pip-badge pip-badge--queue"
  return <span className={cls}>{s.toUpperCase()}</span>
}

function PipelineTimeline({ row }: { row: PipelineJobRow }) {
  const st = (row.status || "").toLowerCase()
  const cur = Math.min(Math.max(Number(row.stage_index ?? 0), 0), 5)

  return (
    <div className="pip-pipe-track">
      {STAGE_KEYS.map((label, i) => {
        let kind: "done" | "run" | "fail" | "queue" | "todo" = "todo"
        if (st === "success") kind = "done"
        else if (st === "failed") {
          if (i < cur) kind = "done"
          else if (i === cur) kind = "fail"
          else kind = "todo"
        } else if (st === "running") {
          if (i < cur) kind = "done"
          else if (i === cur) kind = "run"
          else kind = "todo"
        } else {
          if (i < cur) kind = "done"
          else if (i === cur) kind = "queue"
          else kind = "todo"
        }

        const icon =
          kind === "done" ? (
            <CheckCircle2 className="pip-node-icon pip-node--ok" />
          ) : kind === "fail" ? (
            <XCircle className="pip-node-icon pip-node--fail" />
          ) : kind === "run" ? (
            <CircleDot className="pip-node-icon pip-node--run pip-node--pulse" />
          ) : kind === "queue" ? (
            <CircleDot className="pip-node-icon pip-node--queue pip-node--pulse-soft" />
          ) : (
            <span className="pip-node-ring" />
          )

        return (
          <div key={`${row.id}-${label}`} className="pip-pipe-cell" title={label}>
            {icon}
            {i < STAGE_KEYS.length - 1 ? <span className="pip-pipe-connector" /> : null}
          </div>
        )
      })}
    </div>
  )
}

export default function SuperAdminPipelinePage() {
  const role = useAuthStore((s) => s.user?.role)
  const { data, isPending, isFetching, refetch, dataUpdatedAt } = usePipelineJobs()
  const [q, setQ] = useState("")
  const [statusFilter, setStatusFilter] = useState<string>("all")
  const [range, setRange] = useState<"today" | "all">("today")

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  const rows = data ?? []

  const filtered = useMemo(() => {
    const qq = q.trim().toLowerCase()
    const t0 = startOfTodayMs()
    return rows.filter((r) => {
      if (statusFilter !== "all" && (r.status || "").toLowerCase() !== statusFilter) return false
      if (range === "today") {
        const ts = parseTs(r.updated_at || r.started_at)
        if (ts != null && ts < t0) return false
      }
      if (!qq) return true
      const id = (r.tenant_id || "").toLowerCase()
      const name = (r.tenant_name || "").toLowerCase()
      const job = (r.job_type || "").toLowerCase()
      const dk = (r.data_kind || "").toLowerCase()
      return id.includes(qq) || name.includes(qq) || job.includes(qq) || dk.includes(qq)
    })
  }, [rows, q, statusFilter, range])

  const kpis = useMemo(() => {
    const total = filtered.length
    const running = filtered.filter((r) => (r.status || "").toLowerCase() === "running").length
    const failed = filtered.filter((r) => (r.status || "").toLowerCase() === "failed").length
    const success = filtered.filter((r) => (r.status || "").toLowerCase() === "success").length
    const queued = filtered.filter((r) => (r.status || "").toLowerCase() === "queued").length
    const denom = Math.max(total - queued, success + failed + running) || Math.max(total, 1)
    const successRate = Math.round((success / denom) * 1000) / 10
    const durations = filtered
      .filter((r) => (r.status || "").toLowerCase() === "success" && r.duration_sec != null)
      .map((r) => Number(r.duration_sec))
    const avgEtl =
      durations.length > 0 ? Math.round(durations.reduce((a, b) => a + b, 0) / durations.length) : null

    let latestMs = 0
    for (const r of filtered) {
      const t = parseTs(r.updated_at || r.started_at)
      if (t != null && t > latestMs) latestMs = t
    }
    return {
      total,
      running,
      failed,
      success,
      queued,
      successRate: Number.isFinite(successRate) ? successRate : 0,
      avgEtl,
      latestMs,
    }
  }, [filtered])

  const funnelChartData = useMemo(() => {
    const t = Math.max(filtered.length, 1)
    return STAGE_KEYS.map((name, k) => {
      const passed = filtered.filter((r) => passedStage(r, k)).length
      return {
        step: name,
        passed,
        pct: Math.round((passed / t) * 100),
      }
    })
  }, [filtered])

  const statusBarData = useMemo(() => {
    const snap = ["success", "running", "failed", "queued"] as const
    return snap.map((k) => ({
      kind: k,
      n: filtered.filter((r) => (r.status || "").toLowerCase() === k).length,
    }))
  }, [filtered])

  const liveFeed = useMemo(() => {
    const rank = (s: string) => {
      const k = s.toLowerCase()
      if (k === "running") return 0
      if (k === "queued") return 1
      if (k === "failed") return 2
      return 3
    }
    return [...filtered]
      .sort((a, b) => {
        const dr = rank(a.status) - rank(b.status)
        if (dr !== 0) return dr
        const ta = parseTs(a.updated_at || a.started_at) ?? 0
        const tb = parseTs(b.updated_at || b.started_at) ?? 0
        return tb - ta
      })
      .slice(0, 8)
  }, [filtered])

  const failedRows = useMemo(
    () => filtered.filter((r) => (r.status || "").toLowerCase() === "failed" && r.error_message),
    [filtered]
  )

  const failedTenantList = useMemo(() => {
    return rows
      .filter((r) => (r.status || "").toLowerCase() === "failed")
      .map((r) => ({
        id: r.tenant_id,
        name: r.tenant_name || r.tenant_id,
        err: r.error_message ? String(r.error_message).slice(0, 160) : "",
      }))
      .slice(0, 8)
  }, [rows])

  const opsOk = kpis.failed === 0

  return (
    <ErpWorkbenchShell
      className="pip-shell"
      breadcrumbs={[{ label: "SuperAdmin" }, { label: "Pipeline & dữ liệu" }]}
      title="Pipeline & dữ liệu"
      subtitle="Giám sát trạng thái ETL theo từng tenant: GET /api/system/pipeline-jobs đọc snapshot từ workspace (sync_tenant_record_from_disk / tenant record), một dòng = một công ty — không phải lịch sử job queue. Tự làm mới ~20s."
      actions={
        <div className="pip-actions">
          <span
            className={cn("pip-system-pill", opsOk ? "pip-system-pill--ok" : "pip-system-pill--bad")}
          >
            <Activity className="size-3.5 shrink-0" />
            {opsOk ? "All systems operational" : "Cần xử lý lỗi pipeline"}
          </span>
          <Button type="button" variant="outline" size="sm" className="pip-btn-outline text-xs" asChild>
            <Link to="/platform/overview">Tổng quan</Link>
          </Button>
          <Button
            type="button"
            size="sm"
            className="pip-btn-primary text-xs gap-1.5"
            disabled={isPending}
            onClick={() => void refetch()}
          >
            {isFetching ? <Loader2 className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />}
            Làm mới
          </Button>
        </div>
      }
    >
      <div className="pip-page">
        <div className="pip-updated">
          <span className={cn("pip-live", isFetching && "pip-live--fetch")}>
            <span className="pip-live-dot" />
            LIVE
          </span>
          <span className="pip-updated-meta">
            Cập nhật lần cuối:{" "}
            {dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleString("vi-VN") : "—"}
          </span>
        </div>

        <section className="pip-kpis">
          <div className="pip-kpi">
            <div className="pip-kpi-label">Jobs trong lọc</div>
            <div className="pip-kpi-value">{kpis.total}</div>
            <div className="pip-kpi-sub">
              1 snapshot / tenant · queued {kpis.queued} · không phải lịch sử job
            </div>
          </div>
          <div className="pip-kpi">
            <div className="pip-kpi-label">Đang chạy</div>
            <div className="pip-kpi-value pip-kpi-value--amber">{kpis.running}</div>
            <div className="pip-kpi-sub">
              {kpis.total > 0 ? `${((kpis.running / kpis.total) * 100).toFixed(1)}% tổng` : "—"}
            </div>
          </div>
          <div className="pip-kpi">
            <div className="pip-kpi-label">Thất bại</div>
            <div className="pip-kpi-value pip-kpi-value--red">{kpis.failed}</div>
            <div className="pip-kpi-sub">Ưu tiên Error center</div>
          </div>
          <div className="pip-kpi">
            <div className="pip-kpi-label">Tỷ lệ thành công</div>
            <div className="pip-kpi-value pip-kpi-value--green">{kpis.successRate}%</div>
            <div className="pip-kpi-sub">Trên nhóm đã chạy (không tính queued)</div>
          </div>
          <div className="pip-kpi">
            <div className="pip-kpi-label">ETL TB (success)</div>
            <div className="pip-kpi-value">{kpis.avgEtl != null ? `${kpis.avgEtl}s` : "—"}</div>
            <div className="pip-kpi-sub">
              Job gần nhất:{" "}
              {kpis.latestMs ? new Date(kpis.latestMs).toLocaleString("vi-VN") : "—"}
            </div>
          </div>
        </section>

        <div className="pip-controls">
          <Input
            className="pip-search"
            placeholder="Tìm kiếm tenant, job, loại dữ liệu…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <select
            className="pip-select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Trạng thái"
          >
            <option value="all">Trạng thái: Tất cả</option>
            <option value="running">Running</option>
            <option value="queued">Queued</option>
            <option value="success">Success</option>
            <option value="failed">Failed</option>
          </select>
          <select
            className="pip-select"
            value={range}
            onChange={(e) => setRange(e.target.value as "today" | "all")}
            aria-label="Khoảng thời gian"
          >
            <option value="today">Hôm nay (theo mốc cập nhật)</option>
            <option value="all">Tất cả</option>
          </select>
        </div>

        <div className="pip-main-grid">
          <ErpContentCard className="pip-card pip-card--table" title="Danh sách jobs">
            <p className="pip-table-hint">
              Pipeline: Upload → Validation → Landing → Transform → Mart → Dashboard (từ trái qua phải).
            </p>
            <div className="pip-table-wrap">
              <table className="pip-table">
                <thead>
                  <tr>
                    <th>Tenant</th>
                    <th>Job</th>
                    <th>Loại dữ liệu</th>
                    <th>Pipeline</th>
                    <th>Trạng thái</th>
                    <th>Tiến trình</th>
                    <th>Thời gian</th>
                    <th>Cập nhật</th>
                    <th className="pip-th-actions" />
                  </tr>
                </thead>
                <tbody>
                  {isPending && rows.length === 0 ? (
                    <tr>
                      <td colSpan={9} className="pip-empty">
                        <Loader2 className="size-5 animate-spin inline mr-2 align-middle" /> Đang tải…
                      </td>
                    </tr>
                  ) : filtered.length === 0 ? (
                    <tr>
                      <td colSpan={9} className="pip-empty">
                        Không có job khớp bộ lọc.
                      </td>
                    </tr>
                  ) : (
                    filtered.map((r) => {
                      const pct = Math.min(100, Math.max(0, Number(r.progress_pct ?? 0)))
                      const label = r.tenant_name || r.tenant_id
                      return (
                        <tr key={r.id} className="pip-tr">
                          <td>
                            <div className="pip-tenant">
                              <span className="pip-avatar">{tenantInitials(r.tenant_name, r.tenant_id)}</span>
                              <div className="pip-tenant-text">
                                <div className="pip-tenant-name">{label}</div>
                                <div className="pip-tenant-id">{r.tenant_id}</div>
                              </div>
                            </div>
                          </td>
                          <td className="pip-mono">{r.job_type}</td>
                          <td className="pip-dim">{r.data_kind}</td>
                          <td>
                            <PipelineTimeline row={r} />
                          </td>
                          <td>
                            <JobStatusBadge s={r.status} />
                          </td>
                          <td>
                            <div className="pip-prog-meta">
                              <span>{pct}%</span>
                              <span className="pip-dim">{r.current_step}</span>
                            </div>
                            <div className="pip-prog-bar">
                              <div
                                className={cn(
                                  "pip-prog-fill",
                                  (r.status || "").toLowerCase() === "failed" && "pip-prog-fill--fail"
                                )}
                                style={{ width: `${pct}%` }}
                              />
                            </div>
                          </td>
                          <td className="pip-mono pip-dim">
                            {r.duration_sec != null ? `${r.duration_sec}s` : "—"}
                          </td>
                          <td className="pip-mono pip-dim text-[11px]">
                            {r.updated_at
                              ? new Date(r.updated_at).toLocaleString("vi-VN")
                              : r.started_at
                                ? new Date(r.started_at).toLocaleString("vi-VN")
                                : "—"}
                          </td>
                          <td className="pip-actions-cell">
                            <DropdownMenu>
                              <DropdownMenuTrigger asChild>
                                <Button variant="ghost" size="sm" className="pip-icon-btn" aria-label="Thao tác">
                                  <MoreHorizontal className="size-4" />
                                </Button>
                              </DropdownMenuTrigger>
                              <DropdownMenuContent align="end" className="pip-menu">
                                <DropdownMenuItem asChild>
                                  <Link to={`/platform/tenants?highlight=${encodeURIComponent(r.tenant_id)}`}>
                                    Mở tenant
                                  </Link>
                                </DropdownMenuItem>
                                <DropdownMenuItem asChild>
                                  <Link to="/platform/audit">Nhật ký hệ thống</Link>
                                </DropdownMenuItem>
                                <DropdownMenuSeparator />
                                <DropdownMenuItem disabled title="Cần endpoint retry pipeline">
                                  Retry pipeline
                                </DropdownMenuItem>
                                <DropdownMenuItem disabled title="Cần API vận hành">
                                  Tạm dừng tenant
                                </DropdownMenuItem>
                                <DropdownMenuItem disabled title="Cần API rebuild mart">
                                  Rebuild mart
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
          </ErpContentCard>

          <aside className="pip-side">
            <ErpContentCard className="pip-card" title="Hoạt động trực tiếp">
              <ul className="pip-live-list">
                {liveFeed.map((r) => {
                  const pct = Math.min(100, Math.max(0, Number(r.progress_pct ?? 0)))
                  const st = (r.status || "").toLowerCase()
                  const msg =
                    st === "running"
                      ? `Đang chạy · ${r.current_step} (${pct}%)`
                      : st === "queued"
                        ? `Queued · ${r.current_step}`
                        : st === "failed"
                          ? "Lỗi — xem Error center"
                          : "Hoàn tất pipeline"
                  return (
                    <li key={`live-${r.id}`} className="pip-live-item">
                      <div className="pip-live-top">
                        <span className="pip-live-tenant">{r.tenant_name || r.tenant_id}</span>
                        <span className="pip-live-time">
                          {r.updated_at
                            ? new Date(r.updated_at).toLocaleTimeString("vi-VN")
                            : r.started_at
                              ? new Date(r.started_at).toLocaleTimeString("vi-VN")
                              : "—"}
                        </span>
                      </div>
                      <div className="pip-live-msg">{msg}</div>
                      {st === "running" ? (
                        <div className="pip-live-bar">
                          <div className="pip-live-bar-fill" style={{ width: `${pct}%` }} />
                        </div>
                      ) : null}
                    </li>
                  )
                })}
              </ul>
              <Link className="pip-side-link" to="/platform/tenants">
                Xem tất cả tenant →
              </Link>
            </ErpContentCard>

            {failedTenantList.length > 0 ? (
              <ErpContentCard className="pip-card" title="Tenant đang lỗi (toàn hệ thống)">
                <ul className="pip-err-leader">
                  {failedTenantList.map((e) => (
                    <li key={e.id}>
                      <Link className="pip-err-leader-link" to={`/platform/tenants?highlight=${encodeURIComponent(e.id)}`}>
                        {e.name}
                      </Link>
                      {e.err ? <span className="pip-err-snippet">{e.err}</span> : null}
                    </li>
                  ))}
                </ul>
              </ErpContentCard>
            ) : null}
          </aside>
        </div>

        <section className="pip-bottom">
          <ErpContentCard className="pip-card" title="Tổng quan pipeline (snapshot)">
            <p className="pip-chart-note">
              Con số theo bước = số tenant đã hoàn thành bước đó (suy từ trạng thái hiện tại), không phải lịch
              sử thực.
            </p>
            <div className="pip-chart-tall">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={funnelChartData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                  <XAxis dataKey="step" tick={{ fontSize: 10 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 10 }} width={28} />
                  <Tooltip />
                  <Line type="monotone" dataKey="passed" stroke="#0066b3" strokeWidth={2} dot={{ r: 3 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
            <div className="pip-funnel-inline">
              {funnelChartData.map((s, i) => (
                <div key={s.step} className="pip-funnel-chip">
                  <div className="pip-funnel-chip-n">{s.passed}</div>
                  <div className="pip-funnel-chip-l">{s.step}</div>
                  <div className="pip-funnel-chip-p">{s.pct}%</div>
                  {i < funnelChartData.length - 1 ? <span className="pip-funnel-chip-a">→</span> : null}
                </div>
              ))}
            </div>
          </ErpContentCard>

          <ErpContentCard className="pip-card" title="Phân bổ trạng thái">
            <div className="pip-chart-mid">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={statusBarData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                  <XAxis dataKey="kind" tick={{ fontSize: 10 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 10 }} width={28} />
                  <Tooltip />
                  <Bar dataKey="n" fill="#0d9488" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </ErpContentCard>

          <ErpContentCard className="pip-card pip-card--errors" title="Lỗi gần nhất">
            {failedRows.length === 0 ? (
              <div className="pip-no-err">
                <CheckCircle2 className="size-8 text-emerald-500 opacity-80" />
                <p>Không có lỗi trong tập đang lọc.</p>
              </div>
            ) : (
              <ul className="pip-err-list">
                {failedRows.slice(0, 6).map((r) => (
                  <li key={`err-${r.id}`} className="pip-err-row">
                    <div className="pip-err-icon">
                      <AlertCircle className="size-5 text-red-500" />
                    </div>
                    <div className="pip-err-body">
                      <div className="pip-err-title">
                        {r.tenant_name || r.tenant_id}
                        <span className="pip-err-step">Bước: {r.current_step}</span>
                      </div>
                      <div className="pip-err-msg">{String(r.error_message)}</div>
                      <div className="pip-err-actions">
                        <Button variant="outline" size="sm" className="text-xs h-7" asChild>
                          <Link to={`/platform/tenants?highlight=${encodeURIComponent(r.tenant_id)}`}>
                            Xem chi tiết
                          </Link>
                        </Button>
                        <Button variant="outline" size="sm" className="text-xs h-7" disabled title="Cần API retry">
                          Retry
                        </Button>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </ErpContentCard>
        </section>
      </div>
    </ErpWorkbenchShell>
  )
}
