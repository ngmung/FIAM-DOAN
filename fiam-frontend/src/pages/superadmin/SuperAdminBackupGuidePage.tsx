import { Link, Navigate } from "react-router-dom"
import { useState } from "react"
import {
  Area,
  AreaChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import {
  Activity,
  ArchiveRestore,
  Cloud,
  Database,
  Download,
  FlaskConical,
  Loader2,
  RefreshCw,
  ScrollText,
  Settings2,
  ShieldCheck,
  TestTube2,
  Trash2,
  UploadCloud,
} from "lucide-react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { ErpWorkbenchShell, ErpContentCard } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import { useBackupDashboard } from "@/hooks/useSuperAdmin"
import { systemAdminService } from "@/services/systemAdmin.service"
import type { BackupSnapshotRow } from "@/services/systemAdmin.service"
import { cn } from "@/lib/utils"
import "./SuperAdminBackupDashboardPage.css"

function formatBytes(n: number): string {
  if (!Number.isFinite(n) || n < 0) return "—"
  if (n === 0) return "0 B"
  const u = ["B", "KB", "MB", "GB", "TB"]
  let v = n
  let i = 0
  while (v >= 1024 && i < u.length - 1) {
    v /= 1024
    i++
  }
  const r = i === 0 ? Math.round(v) : Math.round(v * 10) / 10
  return `${r} ${u[i]}`
}

function relativeVi(iso: string): string {
  const t = new Date(iso).getTime()
  if (!Number.isFinite(t)) return "—"
  const d = Date.now() - t
  const h = Math.floor(d / 3600000)
  if (h < 1) return "Vừa xong"
  if (h < 48) return `${h} giờ trước`
  const days = Math.floor(h / 24)
  return `${days} ngày trước`
}

function fmtDateVi(iso: string): string {
  const d = new Date(iso)
  if (!Number.isFinite(d.getTime())) return "—"
  return d.toLocaleString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })
}

function typeLabel(t: string): string {
  if (t === "auto_daily") return "Tự động (Daily)"
  if (t === "auto_weekly") return "Tự động (Weekly)"
  if (t === "manual") return "Thủ công"
  return t
}

function statusBadge(st: string): { text: string; cls: string } {
  const s = st.toLowerCase()
  if (s === "success") return { text: "Thành công", cls: "bkp-badge--ok" }
  if (s === "failed") return { text: "Thất bại", cls: "bkp-badge--bad" }
  if (s === "running") return { text: "Đang chạy", cls: "bkp-badge--run" }
  if (s === "pending") return { text: "Chờ snapshot", cls: "bkp-badge--warn" }
  return { text: st, cls: "bkp-badge--warn" }
}

function healthUi(h: string): { dot: string; label: string } {
  if (h === "ok") return { dot: "🟢", label: "Bình thường" }
  if (h === "warn") return { dot: "🟡", label: "Cần chú ý" }
  return { dot: "🔴", label: "Rủi ro DR" }
}

export default function SuperAdminBackupGuidePage() {
  const role = useAuthStore((s) => s.user?.role)
  const qc = useQueryClient()
  const q = useBackupDashboard()
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const backupMut = useMutation({
    mutationFn: async (args: { action: string; snapshot_id?: string }) => {
      const res = await systemAdminService.backupOps(args)
      if (!res.ok) throw new Error(res.message || "Từ chối thao tác")
      return res
    },
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: ["system", "backup-dashboard"] })
      void qc.invalidateQueries({ queryKey: ["system", "audit"] })
      window.alert(data.message || "OK")
    },
    onError: (e: unknown) => window.alert(e instanceof Error ? e.message : "Lỗi"),
  })

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  const d = q.data
  const loading = q.isPending
  const H = d ? healthUi(d.kpis.health) : { dot: "⚪", label: "—" }

  const pieData = d
    ? [
        { name: "Backup", value: d.storage_breakdown_pct.backup, color: "#7c3aed" },
        { name: "Dữ liệu tenant", value: d.storage_breakdown_pct.tenant_data, color: "#0ea5e9" },
        { name: "Trống (ước tính)", value: d.storage_breakdown_pct.free, color: "#cbd5e1" },
      ]
    : []

  const runOp = (action: string, snapshot_id?: string) => {
    backupMut.mutate({ action, snapshot_id })
  }

  const selectedRow: BackupSnapshotRow | null =
    d && selectedId ? (d.snapshots.find((s) => s.id === selectedId) ?? null) : null

  return (
    <ErpWorkbenchShell
      className="bkp-shell"
      breadcrumbs={[{ label: "SuperAdmin" }, { label: "Sao lưu dữ liệu" }]}
      title="Trung tâm sao lưu & phục hồi (DR)"
      subtitle="Quan sát snapshot, trạng thái job, lịch tự động và điều khiển phục hồi. Dữ liệu bảng lấy từ /api/system/backup-dashboard (minh hoạ + tham số thật từ workspace/env)."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-200/80">
            {H.dot} {d?.kpis.health === "ok" ? "Hệ thống backup ổn định" : "Kiểm tra backup / DR"}
          </span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="text-xs h-8"
            disabled={backupMut.isPending}
            onClick={() => runOp("integrity_check")}
          >
            {backupMut.isPending ? <Loader2 className="size-3.5 animate-spin" /> : <ShieldCheck className="size-3.5" />}
            Kiểm tra toàn vẹn
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="text-xs h-8"
            disabled={backupMut.isPending}
            onClick={() => runOp("save_schedule")}
          >
            <Settings2 className="size-3.5" />
            Cài đặt lịch
          </Button>
          <Button
            type="button"
            size="sm"
            className="text-xs h-8 bg-violet-600 hover:bg-violet-700"
            disabled={backupMut.isPending}
            onClick={() => runOp("create_snapshot")}
          >
            <UploadCloud className="size-3.5" />
            Tạo snapshot ngay
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="text-xs h-8"
            disabled={loading}
            onClick={() => void q.refetch()}
          >
            <RefreshCw className={cn("size-3.5", loading && "animate-spin")} />
          </Button>
        </div>
      }
    >
      <div className="bkp-page">
        {q.isError ? (
          <ErpContentCard className="mb-4 border-red-200 bg-red-50/80 max-w-xl">
            <p className="p-3 text-sm text-red-900">{q.error instanceof Error ? q.error.message : "Lỗi"}</p>
          </ErpContentCard>
        ) : null}

        {loading ? (
          <div className="flex items-center gap-2 text-sm text-slate-600 py-10">
            <Loader2 className="size-5 animate-spin" />
            Đang tải trung tâm sao lưu…
          </div>
        ) : null}

        {d ? (
          <>
            <p className="bkp-notice">{d.demo_notice}</p>

            <div className="bkp-status-strip">
              <span>
                <strong className="text-slate-800">Snapshot gần nhất thành công:</strong>{" "}
                {d.kpis.last_success_at ? (
                  <>
                    {fmtDateVi(d.kpis.last_success_at)} ({relativeVi(d.kpis.last_success_at)})
                  </>
                ) : (
                  "—"
                )}
              </span>
              <span>
                🟡 <strong>Chờ / pending:</strong> {d.kpis.pending_snapshots}
              </span>
              <span>
                🔵 <strong>Đang chạy:</strong> {d.jobs_summary.running}
              </span>
              <span>
                🔴 <strong>Thất bại (cửa sổ gần):</strong> {d.kpis.failed_recent_window}
              </span>
            </div>

            {/* SECTION 1 — Backup health KPI */}
            <div className="bkp-kpi-grid">
              <div className="bkp-kpi">
                <p className="bkp-kpi-lbl">Sức khỏe backup</p>
                <p className="bkp-kpi-val">
                  {H.dot} {H.label}
                </p>
                <p className="bkp-kpi-sub">Tổng hợp success / pending / failed</p>
              </div>
              <div className="bkp-kpi">
                <p className="bkp-kpi-lbl">Job (snapshot)</p>
                <p className="bkp-kpi-val">
                  ✓{d.jobs_summary.success} · ⌛{d.jobs_summary.pending} · ✗{d.jobs_summary.failed}
                </p>
                <p className="bkp-kpi-sub">Thành công · Chờ · Lỗi</p>
              </div>
              <div className="bkp-kpi">
                <p className="bkp-kpi-lbl">Dung lượng backup (ước tính)</p>
                <p className="bkp-kpi-val">{formatBytes(d.kpis.total_backup_compressed_bytes)}</p>
                <p className="bkp-kpi-sub">
                  Gốc ~{formatBytes(d.kpis.total_backup_raw_bytes)} · Nén ~{d.kpis.compression_pct_nominal}%
                </p>
              </div>
              <div className="bkp-kpi">
                <p className="bkp-kpi-lbl">Điểm phục hồi (30 ngày)</p>
                <p className="bkp-kpi-val">{d.kpis.recovery_points_30d}</p>
                <p className="bkp-kpi-sub">Success / chờ phù hợp DR</p>
              </div>
              <div className="bkp-kpi">
                <p className="bkp-kpi-lbl">Đồng bộ cloud</p>
                <p className="bkp-kpi-val flex items-center gap-1">
                  <Cloud className="size-4 text-violet-600" />
                  {d.kpis.cloud_sync === "synced" ? "Đã cấu hình" : "Chưa gắn bucket"}
                </p>
                <p className="bkp-kpi-sub">{d.kpis.cloud_target || "FIAM_BACKUP_CLOUD / AWS_S3_BUCKET"}</p>
              </div>
            </div>

            <div className="bkp-layout">
              <div className="min-w-0">
                {/* SECTION 2 — Snapshot history */}
                <div className="bkp-panel">
                  <div className="bkp-panel-head">
                    <span className="flex items-center gap-2">
                      <Database className="size-3.5 text-violet-600" />
                      Lịch sử snapshot
                    </span>
                    <span className="text-[10px] font-mono font-normal normal-case text-slate-500">
                      {d.generated_at}
                    </span>
                  </div>
                  <div className="bkp-table-wrap">
                    <table className="bkp-table">
                      <thead>
                        <tr>
                          <th>Snapshot ID</th>
                          <th>Thời gian</th>
                          <th>Loại</th>
                          <th>Phạm vi</th>
                          <th>Kích thước</th>
                          <th>Bảo mật</th>
                          <th>Trạng thái</th>
                          <th>Thao tác</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.snapshots.map((row) => {
                          const sb = statusBadge(row.status)
                          return (
                            <tr
                              key={row.id}
                              className={cn(selectedId === row.id && "bkp-row--sel")}
                              onClick={() => setSelectedId(row.id === selectedId ? null : row.id)}
                              role="button"
                              tabIndex={0}
                              onKeyDown={(e) => {
                                if (e.key === "Enter" || e.key === " ")
                                  setSelectedId(row.id === selectedId ? null : row.id)
                              }}
                            >
                              <td className="font-mono text-[10px] text-violet-900 font-semibold">{row.id}</td>
                              <td>
                                <div className="font-medium text-slate-800">{fmtDateVi(row.created_at)}</div>
                                <div className="text-[10px] text-slate-500">{relativeVi(row.created_at)}</div>
                              </td>
                              <td>{typeLabel(row.type)}</td>
                              <td>
                                {row.scope === "tenant" && row.tenant_id ? (
                                  <span>
                                    Tenant: <strong>{row.tenant_id}</strong>
                                  </span>
                                ) : (
                                  <span>Toàn hệ thống</span>
                                )}
                              </td>
                              <td>
                                <div className="font-medium">{formatBytes(row.compressed_bytes)}</div>
                                <div className="text-[10px] text-slate-500">
                                  gốc {formatBytes(row.size_bytes)} · {row.compression_pct}%
                                </div>
                              </td>
                              <td>
                                <div className="text-[10px] text-slate-600 leading-tight">
                                  {row.encrypted ? "🔐 Mã hóa" : "Không mã hóa"} · {row.checksum_algo}
                                  {row.signed_manifest ? " · ✍️ manifest" : ""}
                                </div>
                              </td>
                              <td>
                                <span className={cn("bkp-badge", sb.cls)}>{sb.text}</span>
                              </td>
                              <td>
                                <div className="flex flex-wrap gap-1">
                                  <button
                                    type="button"
                                    className="bkp-act-icon"
                                    title="Tải xuống"
                                    onClick={(e) => {
                                      e.stopPropagation()
                                      runOp("download", row.id)
                                    }}
                                  >
                                    <Download className="size-3.5" />
                                  </button>
                                  <button
                                    type="button"
                                    className="bkp-act-icon"
                                    title="Phục hồi"
                                    onClick={(e) => {
                                      e.stopPropagation()
                                      runOp("restore_snapshot", row.id)
                                    }}
                                  >
                                    <ArchiveRestore className="size-3.5" />
                                  </button>
                                  <button
                                    type="button"
                                    className="bkp-act-icon"
                                    title="Verify checksum"
                                    onClick={(e) => {
                                      e.stopPropagation()
                                      runOp("verify", row.id)
                                    }}
                                  >
                                    <ShieldCheck className="size-3.5" />
                                  </button>
                                  <button
                                    type="button"
                                    className="bkp-act-icon text-red-700 border-red-100 hover:bg-red-50"
                                    title="Xóa snapshot"
                                    onClick={(e) => {
                                      e.stopPropagation()
                                      if (window.confirm(`Xóa ${row.id}? (ghi audit, không xóa file thật nếu chưa có worker)`))
                                        runOp("delete", row.id)
                                    }}
                                  >
                                    <Trash2 className="size-3.5" />
                                  </button>
                                </div>
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>

                {/* SECTION 3 + 5 — Controls & DR */}
                <div className="bkp-panel">
                  <div className="bkp-panel-head">
                    <span className="flex items-center gap-2">
                      <ArchiveRestore className="size-3.5 text-violet-600" />
                      Phục hồi thảm họa (DR)
                    </span>
                  </div>
                  <div className="bkp-dr-grid">
                    <div className="bkp-dr-card">
                      <h3>Restore từ snapshot</h3>
                      <p>Toàn bộ nền tảng về một điểm thời gian — cần freeze ghi và xác nhận hai bước.</p>
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        className="text-xs w-full"
                        disabled={!selectedRow || backupMut.isPending}
                        onClick={() => selectedRow && runOp("restore_snapshot", selectedRow.id)}
                      >
                        Restore snapshot đã chọn
                      </Button>
                      {selectedRow ? (
                        <p className="mt-2 text-[10px] text-violet-700 font-mono break-all">{selectedRow.id}</p>
                      ) : (
                        <p className="mt-2 text-[10px] text-slate-500">Chọn một dòng trong bảng.</p>
                      )}
                    </div>
                    <div className="bkp-dr-card">
                      <h3>Restore tenant</h3>
                      <p>Khôi phục granular một tenant từ gói backup — ít ảnh hưởng tenant khác hơn full restore.</p>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        className="text-xs w-full"
                        disabled={!selectedRow?.tenant_id || backupMut.isPending}
                        onClick={() => selectedRow && runOp("restore_snapshot", selectedRow.id)}
                      >
                        Restore tenant trong snapshot
                      </Button>
                    </div>
                    <div className="bkp-dr-card">
                      <h3>Sandbox từ snapshot</h3>
                      <p>Tạo môi trường tạm để kiểm tra dữ liệu sau phục hồi — không ghi production.</p>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        className="text-xs w-full"
                        disabled={backupMut.isPending}
                        onClick={() => runOp("restore_sandbox", selectedRow?.id)}
                      >
                        <TestTube2 className="size-3.5 inline mr-1" />
                        Tạo sandbox
                      </Button>
                    </div>
                    <div className="bkp-dr-card">
                      <h3>Chế độ phục hồi &amp; mart</h3>
                      <p>Bật chế độ DR và rebuild mart sau khi dữ liệu đã được copy lại.</p>
                      <div className="flex flex-col gap-1">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          className="text-xs w-full"
                          disabled={backupMut.isPending}
                          onClick={() => runOp("recovery_mode")}
                        >
                          Recovery mode (ghi nhận)
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          className="text-xs w-full"
                          disabled={backupMut.isPending}
                          onClick={() => runOp("rebuild_marts")}
                        >
                          <FlaskConical className="size-3.5 inline mr-1" />
                          Rebuild mart
                        </Button>
                      </div>
                    </div>
                  </div>
                </div>

                {/* SECTION 6 — Charts */}
                <div className="bkp-panel">
                  <div className="bkp-panel-head">
                    <span className="flex items-center gap-2">
                      <Activity className="size-3.5 text-violet-600" />
                      Phân tích dung lượng
                    </span>
                  </div>
                  <div className="p-3 grid gap-4 lg:grid-cols-2">
                    <div>
                      <p className="text-xs font-bold text-slate-700 mb-2">Tăng trưởng backup theo tháng (ước tính)</p>
                      <div className="h-48 w-full">
                        <ResponsiveContainer width="100%" height="100%">
                          <AreaChart data={d.growth} margin={{ top: 6, right: 6, bottom: 0, left: 0 }}>
                            <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                            <XAxis dataKey="month" tick={{ fontSize: 10 }} />
                            <YAxis
                              tickFormatter={(v) => `${(Number(v) / 1e9).toFixed(1)}G`}
                              width={36}
                              tick={{ fontSize: 10 }}
                            />
                            <Tooltip
                              formatter={(value) =>
                                formatBytes(typeof value === "number" ? value : Number(value) || 0)
                              }
                              labelFormatter={(l) => `Tháng ${l}`}
                            />
                            <Area
                              type="monotone"
                              dataKey="backup_bytes"
                              stroke="#7c3aed"
                              fill="#7c3aed"
                              fillOpacity={0.12}
                              strokeWidth={2}
                            />
                          </AreaChart>
                        </ResponsiveContainer>
                      </div>
                      <p className="text-[10px] text-slate-500 mt-1">Đường cong minh hoạ — neo theo workspace hiện tại.</p>
                    </div>
                    <div>
                      <p className="text-xs font-bold text-slate-700 mb-2">Cơ cấu lưu trữ (ước tính %)</p>
                      <div className="flex flex-wrap items-center gap-4">
                        <div className="relative h-40 w-40 shrink-0">
                          <ResponsiveContainer width="100%" height="100%">
                            <PieChart>
                              <Pie
                                data={pieData}
                                dataKey="value"
                                cx="50%"
                                cy="50%"
                                innerRadius={46}
                                outerRadius={68}
                                paddingAngle={2}
                              >
                                {pieData.map((e, i) => (
                                  <Cell key={i} fill={e.color} />
                                ))}
                              </Pie>
                            </PieChart>
                          </ResponsiveContainer>
                          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
                            <span className="text-[9px] text-slate-500">Workspace</span>
                            <span className="text-[11px] font-bold text-slate-900 leading-tight px-1">
                              {formatBytes(d.kpis.workspace_data_bytes)}
                            </span>
                          </div>
                        </div>
                        <ul className="flex-1 space-y-2 text-xs min-w-0">
                          {pieData.map((s) => (
                            <li key={s.name} className="flex justify-between gap-2">
                              <span className="flex items-center gap-2">
                                <span className="size-2.5 rounded-full shrink-0" style={{ background: s.color }} />
                                {s.name}
                              </span>
                              <strong>{s.value}%</strong>
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              {/* Right column: scheduling + activity */}
              <aside className="min-w-0 space-y-3">
                <div className="bkp-side-card">
                  <div className="bkp-side-head flex items-center justify-between gap-2">
                    Lịch tự động
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="h-7 text-[10px]"
                      onClick={() => runOp("save_schedule")}
                    >
                      Sửa cấu hình
                    </Button>
                  </div>
                  <div className="bkp-side-body space-y-2">
                    <p>
                      <strong>Daily:</strong>{" "}
                      {d.schedule.auto_enabled
                        ? `Bật · mỗi ${d.schedule.interval_hours}h, ưu tiên ${d.schedule.daily_time_local}`
                        : "Tắt (FIAM_BACKUP_AUTO)"}
                    </p>
                    <p>
                      <strong>Weekly full:</strong> {d.schedule.weekly_full_enabled ? "Có (FIAM_BACKUP_WEEKLY_FULL)" : "Không"}
                    </p>
                    <p>
                      <strong>Retention:</strong> {d.schedule.retention_days} ngày
                    </p>
                    <p>
                      <strong>Mã hóa:</strong> {d.schedule.encryption}
                    </p>
                    <p>
                      <strong>Checksum:</strong> {d.schedule.checksum_algo} ·{" "}
                      <strong>Manifest ký:</strong> {d.schedule.signed_manifests ? "Có" : "Không"}
                    </p>
                    <Button type="button" variant="outline" size="sm" className="w-full text-xs h-8 mt-2" asChild>
                      <Link to="/platform/config/system">Mở trung tâm vận hành</Link>
                    </Button>
                  </div>
                </div>

                <div className="bkp-side-card">
                  <div className="bkp-side-head">Hoạt động gần đây</div>
                  <div className="bkp-side-body space-y-3 max-h-72 overflow-y-auto">
                    {d.recent_activity.map((a, i) => (
                      <div key={i} className="border-b border-slate-100 pb-2 last:border-0 last:pb-0">
                        <div className="text-[10px] text-slate-500">{fmtDateVi(a.at)}</div>
                        <div className="text-[11px] font-semibold text-slate-800">{a.user}</div>
                        <div className="text-[11px] text-slate-600 leading-snug">{a.text}</div>
                      </div>
                    ))}
                    <Button type="button" variant="link" className="text-xs h-auto p-0 text-violet-600" asChild>
                      <Link to="/platform/audit">
                        <ScrollText className="size-3.5 inline mr-1" />
                        Xem audit đầy đủ
                      </Link>
                    </Button>
                  </div>
                </div>
              </aside>
            </div>

            <div className="bkp-guide mt-6">
              <details>
                <summary>Hướng dẫn DBA / triển khai thật (mysqldump, object storage)</summary>
                <div className="bkp-guide-inner space-y-3">
                  <p>
                    <strong>1. MySQL:</strong> Dump định kỳ <code className="bg-white rounded px-1 border">mysqldump</code> theo{" "}
                    <code className="bg-white rounded px-1 border">DB_NAME</code>.
                  </p>
                  <p>
                    <strong>2. Tenant folders:</strong> Gói <code className="bg-white rounded px-1 border">data/companies/</code>{" "}
                    (uploads, marts) và đồng bộ lên S3-compatible storage.
                  </p>
                  <p>
                    <strong>3. Các nút trên UI</strong> hiện ghi <code className="bg-white rounded px-1 border">backup_ops</code> vào
                    audit — worker thật cần subscribe queue hoặc chạy runbook.
                  </p>
                </div>
              </details>
            </div>
          </>
        ) : null}
      </div>
    </ErpWorkbenchShell>
  )
}
