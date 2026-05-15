import { useMemo } from "react"
import { Link } from "react-router-dom"
import {
  Sparkles,
  CheckCircle2,
  Clock,
  Database,
  GitBranch,
  Building2,
  Server,
  Bot,
  HardDrive,
  Loader2,
  ArrowRight,
  Activity,
  Shield,
  MailCheck,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import {
  usePlatformDashboard,
  useTenantsDirectory,
  usePipelineJobs,
  usePlatformControlPanel,
} from "@/hooks/useSuperAdmin"
import type { SystemHealthRow } from "@/services/systemAdmin.service"

// ── helpers ──────────────────────────────────────────────────────────────────

function formatBytes(n: number) {
  if (!n || n <= 0) return "0 B"
  const u = ["B", "KB", "MB", "GB", "TB"]
  let i = 0
  let v = n
  while (v >= 1024 && i < u.length - 1) {
    v /= 1024
    i++
  }
  return `${v.toFixed(i > 1 ? 1 : 0)} ${u[i]}`
}

// ── insight type ──────────────────────────────────────────────────────────────

type InsightSeverity = "critical" | "warn" | "info" | "ok"

type InsightItem = {
  key: string
  severity: InsightSeverity
  title: string
  detail: string
  action?: string
  actionLabel?: string
}

// ── sub-components ────────────────────────────────────────────────────────────

const INSIGHT_STYLES: Record<
  InsightSeverity,
  { wrap: string; dot: string; title: string; link: string }
> = {
  critical: {
    wrap: "bg-red-50 border-red-100",
    dot: "bg-red-500",
    title: "text-red-800",
    link: "text-red-600 hover:text-red-800",
  },
  warn: {
    wrap: "bg-amber-50 border-amber-100",
    dot: "bg-amber-400",
    title: "text-amber-800",
    link: "text-amber-700 hover:text-amber-900",
  },
  info: {
    wrap: "bg-blue-50 border-blue-100",
    dot: "bg-blue-400",
    title: "text-blue-800",
    link: "text-blue-600 hover:text-blue-800",
  },
  ok: {
    wrap: "bg-emerald-50 border-emerald-100",
    dot: "bg-emerald-500",
    title: "text-emerald-800",
    link: "text-emerald-700 hover:text-emerald-900",
  },
}

function InsightCard({ item }: { item: InsightItem }) {
  const s = INSIGHT_STYLES[item.severity]
  return (
    <div className={`rounded-xl border p-4 ${s.wrap}`}>
      <div className="flex items-start gap-3">
        <span className={`mt-1.5 w-2 h-2 rounded-full shrink-0 ${s.dot}`} />
        <div className="min-w-0 flex-1">
          <div className={`text-sm font-semibold leading-snug ${s.title}`}>{item.title}</div>
          <div className="text-xs text-gray-600 mt-1 leading-relaxed">{item.detail}</div>
          {item.action && (
            <Link
              to={item.action}
              className={`inline-flex items-center gap-1 text-xs font-semibold mt-2 ${s.link}`}
            >
              {item.actionLabel ?? "Xem chi tiết"}
              <ArrowRight className="w-3 h-3" />
            </Link>
          )}
        </div>
      </div>
    </div>
  )
}

function HealthRow({ row }: { row: SystemHealthRow }) {
  const iconMap: Record<string, React.ReactNode> = {
    api:      <Server   className="w-4 h-4" />,
    database: <Database className="w-4 h-4" />,
    smtp:     <MailCheck className="w-4 h-4" />,
    storage:  <HardDrive className="w-4 h-4" />,
    ai:       <Bot      className="w-4 h-4" />,
  }
  const isOk    = row.state === "ok" || row.state === "demo"
  const isWarn  = row.state === "warn"
  const isError = row.state === "error"

  return (
    <div className="flex items-center justify-between py-2.5 border-b border-gray-100 last:border-0">
      <div className="flex items-center gap-2.5 text-sm text-gray-700">
        <span className="text-gray-400">{iconMap[row.id] ?? <Activity className="w-4 h-4" />}</span>
        {row.label}
      </div>
      <div className="flex items-center gap-2">
        <span
          className={`text-xs font-medium px-2 py-0.5 rounded-full ${
            isOk
              ? "bg-emerald-50 text-emerald-700"
              : isWarn
                ? "bg-amber-50 text-amber-700"
                : isError
                  ? "bg-red-50 text-red-700"
                  : "bg-gray-100 text-gray-500"
          }`}
        >
          {row.detail}
        </span>
        <span
          className={`w-1.5 h-1.5 rounded-full shrink-0 ${
            isOk ? "bg-emerald-500" : isWarn ? "bg-amber-400" : isError ? "bg-red-500" : "bg-gray-400"
          }`}
        />
      </div>
    </div>
  )
}

function SectionCard({
  icon,
  title,
  badge,
  children,
}: {
  icon: React.ReactNode
  title: string
  badge?: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <div className="bg-white rounded-xl border border-gray-200 shadow-sm overflow-hidden">
      <div className="flex items-center gap-2.5 px-4 py-3 border-b border-gray-100">
        <span className="text-gray-400">{icon}</span>
        <span className="text-sm font-semibold text-gray-800 flex-1">{title}</span>
        {badge}
      </div>
      {children}
    </div>
  )
}

// ── page ──────────────────────────────────────────────────────────────────────

export default function SuperAdminAiPage() {
  const { data: dashboard, isPending: dashPending } = usePlatformDashboard()
  const { data: tenants,   isPending: tenantsPending } = useTenantsDirectory()
  const { data: pipelineJobs } = usePipelineJobs()
  const { data: controlPanel } = usePlatformControlPanel()

  const isPending = dashPending || tenantsPending

  // ── compute insights from real data (no mocks) ────────────────────────────
  const insights = useMemo<InsightItem[]>(() => {
    const items: InsightItem[] = []
    const tenantList = tenants ?? []
    const jobs       = pipelineJobs ?? []

    // Failed pipelines
    const failedJobs = jobs.filter((j) => (j.status ?? "").toLowerCase() === "failed")
    if (failedJobs.length > 0) {
      const names = failedJobs
        .slice(0, 2)
        .map((j) => j.tenant_name || j.tenant_id)
        .join(", ")
      items.push({
        key: "failed_pipelines",
        severity: "critical",
        title: `${failedJobs.length} pipeline thất bại`,
        detail: `Cần kiểm tra: ${names}${failedJobs.length > 2 ? ` và ${failedJobs.length - 2} khác` : ""}`,
        action: "/platform/pipeline",
        actionLabel: "Xem pipeline",
      })
    }

    // Pending tenant approvals
    const pendingList = tenantList.filter(
      (t) => (t.db_status ?? "").toLowerCase() === "pending",
    )
    if (pendingList.length > 0) {
      const names = pendingList
        .slice(0, 2)
        .map((t) => t.name || t.company_id)
        .join(", ")
      items.push({
        key: "pending_approvals",
        severity: "warn",
        title: `${pendingList.length} tenant chờ duyệt`,
        detail: `Đăng ký mới chưa xử lý: ${names}`,
        action: "/platform/tenants?filter=pending_only",
        actionLabel: "Duyệt ngay",
      })
    }

    // Critical-health tenants
    const criticalTenants = tenantList.filter(
      (t) => (t.health ?? "").toLowerCase() === "critical",
    )
    if (criticalTenants.length > 0) {
      items.push({
        key: "critical_tenants",
        severity: "critical",
        title: `${criticalTenants.length} tenant ở trạng thái critical`,
        detail: criticalTenants
          .slice(0, 2)
          .map((t) => t.name || t.company_id)
          .join(", "),
        action: "/platform/tenants",
        actionLabel: "Xem tenant",
      })
    }

    // Running but no mart yet (onboarding / inactive_data)
    const inactiveTenants = tenantList.filter(
      (t) =>
        ["inactive_data", "onboarding"].includes((t.ui_status ?? "").toLowerCase()) &&
        (t.db_status ?? "").toLowerCase() === "active",
    )
    if (inactiveTenants.length > 0) {
      items.push({
        key: "inactive_tenants",
        severity: "info",
        title: `${inactiveTenants.length} tenant chưa kích hoạt dữ liệu`,
        detail: "Chưa upload dữ liệu hoặc đang onboarding — cần hỗ trợ",
        action: "/platform/tenants",
        actionLabel: "Xem danh sách",
      })
    }

    // ML / mart readiness
    const activeTenants  = tenantList.filter((t) => (t.db_status ?? "").toLowerCase() === "active")
    const martReady      = activeTenants.filter((t) => (t.mart_count ?? 0) > 0)
    const notMartReady   = activeTenants.filter((t) => (t.mart_count ?? 0) === 0)
    if (notMartReady.length > 0) {
      items.push({
        key: "ml_readiness",
        severity: "info",
        title: `${martReady.length}/${activeTenants.length} tenant sẵn sàng ML`,
        detail: `${notMartReady.length} tenant active chưa có mart — cần chạy ETL pipeline`,
        action: "/platform/pipeline",
        actionLabel: "Xem pipeline",
      })
    }

    // Storage summary (only when there is something to report)
    const totalStorage = tenantList.reduce((s, t) => s + (t.storage_bytes ?? 0), 0)
    if (totalStorage > 0) {
      items.push({
        key: "storage_usage",
        severity: "ok",
        title: `Tổng dung lượng: ${formatBytes(totalStorage)}`,
        detail: `${tenantList.length} tenant · bình quân ${formatBytes(
          Math.round(totalStorage / Math.max(tenantList.length, 1)),
        )}`,
        action: "/platform/config/backup",
        actionLabel: "Xem sao lưu",
      })
    }

    // All-clear state
    if (items.length === 0 && !isPending) {
      items.push({
        key: "all_ok",
        severity: "ok",
        title: "Hệ thống hoạt động ổn định",
        detail: `Không phát hiện vấn đề nào từ ${tenantList.length} tenant đang giám sát`,
      })
    }

    return items
  }, [tenants, pipelineJobs, isPending])

  const systemHealth = dashboard?.system_health   ?? []
  const attention    = dashboard?.tenants_attention ?? []
  const recentAudit  = dashboard?.recent_audit     ?? []
  const kpiCards     = dashboard?.kpi_cards        ?? []

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Hệ thống" }, { label: "Platform Intelligence" }]}
      title="Platform Intelligence"
      subtitle="Phân tích hệ thống từ dữ liệu thật — tenant health, pipeline, ETL status và khuyến nghị vận hành."
      shellHome={{ to: "/platform/overview", label: "Platform" }}
    >
      {/* ── KPI strip ──────────────────────────────────────────── */}
      {kpiCards.length > 0 && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 mb-5">
          {kpiCards.map((card) => (
            <div
              key={card.key}
              className="bg-white rounded-xl border border-gray-200 px-4 py-3 shadow-sm"
            >
              <div className="text-[10px] font-semibold text-gray-400 uppercase tracking-wide truncate">
                {card.title}
              </div>
              <div className="text-xl font-bold text-gray-900 mt-1">
                {isPending
                  ? "—"
                  : card.value_bytes != null
                    ? formatBytes(card.value_bytes)
                    : String(card.value ?? "—")}
              </div>
              <div className="text-[11px] text-gray-400 mt-0.5 truncate">{card.subtitle}</div>
            </div>
          ))}
        </div>
      )}

      {/* ── Row 1: System health + Insights ───────────────────── */}
      <div className="grid gap-4 lg:grid-cols-3">
        {/* System Health */}
        <SectionCard
          icon={<Shield className="w-4 h-4 text-violet-500" />}
          title="Tình trạng hệ thống"
        >
          <div className="px-4">
            {isPending ? (
              <div className="flex justify-center py-8">
                <Loader2 className="w-5 h-5 animate-spin text-gray-300" />
              </div>
            ) : systemHealth.length === 0 ? (
              <div className="py-6 text-sm text-center text-gray-400">Không có dữ liệu</div>
            ) : (
              systemHealth.map((row) => <HealthRow key={row.id} row={row} />)
            )}

            {controlPanel && (
              <div className="pb-3 pt-2 text-[11px] text-gray-400 space-y-0.5">
                <div>
                  DB ping:{" "}
                  {controlPanel.api.db_ping_ms != null
                    ? `${controlPanel.api.db_ping_ms} ms`
                    : "—"}
                </div>
                <div>
                  Disk free:{" "}
                  {controlPanel.storage.disk_free_gb != null
                    ? `${controlPanel.storage.disk_free_gb.toFixed(1)} GB`
                    : "—"}
                  {" · "}
                  Đã dùng:{" "}
                  {controlPanel.storage.disk_used_pct != null
                    ? `${controlPanel.storage.disk_used_pct.toFixed(0)}%`
                    : "—"}
                </div>
              </div>
            )}
          </div>
        </SectionCard>

        {/* Operational Insights — 2 columns */}
        <SectionCard
          icon={<Sparkles className="w-4 h-4 text-violet-500" />}
          title="Insights vận hành"
          badge={
            <span className="text-[10px] text-gray-400 font-medium">Sinh từ dữ liệu thật</span>
          }
        >
          <div className="p-4">
            {isPending ? (
              <div className="flex justify-center py-8">
                <Loader2 className="w-5 h-5 animate-spin text-gray-300" />
              </div>
            ) : (
              <div className="grid sm:grid-cols-2 gap-3">
                {insights.map((item) => (
                  <InsightCard key={item.key} item={item} />
                ))}
              </div>
            )}
          </div>
        </SectionCard>
      </div>

      {/* ── Row 2: Recommended actions + Recent activity ───────── */}
      <div className="grid gap-4 lg:grid-cols-2 mt-4">
        {/* Recommended Actions (from tenants_attention — real) */}
        <SectionCard
          icon={<GitBranch className="w-4 h-4 text-indigo-500" />}
          title="Khuyến nghị hành động"
        >
          {isPending ? (
            <div className="flex justify-center py-8">
              <Loader2 className="w-5 h-5 animate-spin text-gray-300" />
            </div>
          ) : attention.length === 0 ? (
            <div className="px-4 py-8 text-center">
              <CheckCircle2 className="w-8 h-8 text-emerald-400 mx-auto mb-2" />
              <div className="text-sm font-medium text-gray-600">
                Không có tenant cần can thiệp
              </div>
            </div>
          ) : (
            <>
              <div className="divide-y divide-gray-50">
                {attention.map((row) => (
                  <div
                    key={row.tenant_id}
                    className="flex items-center justify-between px-4 py-3 gap-3"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div className="w-6 h-6 rounded-lg bg-indigo-50 flex items-center justify-center shrink-0">
                        <Building2 className="w-3 h-3 text-indigo-500" />
                      </div>
                      <div className="min-w-0">
                        <div className="text-sm font-medium text-gray-900 truncate">
                          {row.tenant_name}
                        </div>
                        <div className="text-xs text-gray-500 truncate">{row.issue}</div>
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span
                        className={`text-[10px] font-semibold px-1.5 py-0.5 rounded-full ${
                          row.severity === "high"
                            ? "bg-red-50 text-red-700"
                            : row.severity === "medium"
                              ? "bg-amber-50 text-amber-700"
                              : "bg-blue-50 text-blue-700"
                        }`}
                      >
                        {row.severity === "high"
                          ? "Cao"
                          : row.severity === "medium"
                            ? "TB"
                            : "Thấp"}
                      </span>
                      <Link
                        to={row.action_path}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-800"
                      >
                        {row.action_label}
                        <ArrowRight className="w-3 h-3" />
                      </Link>
                    </div>
                  </div>
                ))}
              </div>
              <div className="px-4 py-2.5 border-t border-gray-100">
                <Link
                  to="/platform/tenants"
                  className="text-xs font-medium text-indigo-600 hover:text-indigo-800"
                >
                  Xem tất cả tenant →
                </Link>
              </div>
            </>
          )}
        </SectionCard>

        {/* Recent Platform Activity (from recent_audit — real) */}
        <SectionCard
          icon={<Clock className="w-4 h-4 text-slate-400" />}
          title="Hoạt động gần đây"
        >
          {isPending ? (
            <div className="flex justify-center py-8">
              <Loader2 className="w-5 h-5 animate-spin text-gray-300" />
            </div>
          ) : recentAudit.length === 0 ? (
            <div className="px-4 py-8 text-sm text-center text-gray-400">
              Chưa có nhật ký audit
            </div>
          ) : (
            <>
              <div className="divide-y divide-gray-50 max-h-72 overflow-y-auto">
                {recentAudit.map((a) => (
                  <div key={a.id} className="px-4 py-3">
                    <div className="flex items-start justify-between gap-3">
                      <div className="text-xs font-semibold text-gray-800 leading-snug">
                        {a.action || "—"}
                      </div>
                      <div className="text-[10px] text-gray-400 shrink-0 mt-0.5">
                        {a.created_at || ""}
                      </div>
                    </div>
                    <div className="text-[11px] text-gray-500 mt-0.5">{a.username || "system"}</div>
                    {a.detail && (
                      <div className="text-[11px] text-gray-400 mt-0.5 line-clamp-1">
                        {a.detail}
                      </div>
                    )}
                  </div>
                ))}
              </div>
              <div className="px-4 py-2.5 border-t border-gray-100">
                <Link
                  to="/platform/audit"
                  className="text-xs font-medium text-indigo-600 hover:text-indigo-800"
                >
                  Xem nhật ký đầy đủ →
                </Link>
              </div>
            </>
          )}
        </SectionCard>
      </div>

      {/* ── AI / system status footer strip ─────────────────────── */}
      {controlPanel && (
        <div className="mt-4 bg-white rounded-xl border border-gray-200 shadow-sm px-4 py-3">
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 text-xs text-gray-500">
            <div className="flex items-center gap-1.5 font-semibold text-gray-700">
              <Bot className="w-3.5 h-3.5 text-violet-400" />
              AI/System Status
            </div>
            <div>
              AI mode:{" "}
              <span className="font-medium text-gray-700">{controlPanel.ai.mode}</span>
            </div>
            <div>
              Provider:{" "}
              <span className="font-medium text-gray-700">
                {controlPanel.ai.provider} / {controlPanel.ai.model}
              </span>
            </div>
            <div>
              Jobs hôm nay:{" "}
              <span className="font-medium text-gray-700">
                {controlPanel.ai.usage_jobs_today}
              </span>
            </div>
            <div>
              Pipeline running:{" "}
              <span className="font-medium text-gray-700">
                {controlPanel.pipeline.running_jobs}
              </span>
            </div>
            <div>
              Env:{" "}
              <span className="font-medium text-gray-700">{controlPanel.runtime.environment}</span>
            </div>
            <div className="ml-auto">
              <Link to="/platform/settings" className="text-indigo-500 hover:text-indigo-700 font-medium">
                Xem cấu hình đầy đủ →
              </Link>
            </div>
          </div>
        </div>
      )}
    </ErpWorkbenchShell>
  )
}
