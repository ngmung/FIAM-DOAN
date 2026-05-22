import { Link, Navigate } from "react-router-dom"
import type { ReactNode } from "react"
import type { LucideIcon } from "lucide-react"
import {
  Building2,
  Loader2,
  Activity,
  Database,
  AlertTriangle,
  Bot,
  TrendingUp,
  TrendingDown,
  Minus,
  Server,
  HardDrive,
  Mail,
  Layers,
  Rocket,
  Plus,
  ExternalLink,
  Wrench,
  GitBranch,
  Settings,
  Users,
} from "lucide-react"
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { useAuthStore } from "@/stores/authStore"
import { usePlatformDashboard, useAIQualitySummary } from "@/hooks/useSuperAdmin"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import type { AIQualitySummary, PlatformKpiCard } from "@/services/systemAdmin.service"
import "./SuperAdminHomePage.css"

const KPI_ICONS: Record<string, LucideIcon> = {
  total_companies: Building2,
  active: Activity,
  inactive_data: Database,
  pipeline_failed: AlertTriangle,
  data_volume: Layers,
  ai_jobs_today: Bot,
}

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

function uiStatusLabel(s: string | undefined) {
  const k = (s || "").toLowerCase()
  const map: Record<string, string> = {
    active: "Đang hoạt động",
    inactive_data: "Chưa kích hoạt dữ liệu",
    data_error: "Lỗi dữ liệu / pipeline",
    onboarding: "Đang onboarding",
    locked: "Khóa / từ chối",
  }
  return map[k] || s || "—"
}

function pipelineLabel(s: string | undefined) {
  const k = (s || "").toLowerCase()
  const map: Record<string, string> = {
    running: "Đang chạy",
    success: "Thành công",
    failed: "Lỗi",
    queued: "Chờ xử lý",
  }
  return map[k] || s || "—"
}

function MiniSparkline({ trend }: { trend: "up" | "down" | "flat" }) {
  const bars =
    trend === "up"
      ? [38, 42, 40, 52, 61, 74, 90]
      : trend === "down"
        ? [90, 78, 68, 55, 48, 42, 36]
        : [48, 52, 49, 51, 50, 52, 50]
  return (
    <div className="po-sparkline" aria-hidden>
      {bars.map((h, i) => (
        <span key={i} className="po-sparkline-bar" style={{ height: `${h}%` }} />
      ))}
    </div>
  )
}

function kpiBadgeClass(status: PlatformKpiCard["status"]) {
  if (status === "ok") return "po-kpi-badge po-kpi-badge--ok"
  if (status === "warn") return "po-kpi-badge po-kpi-badge--warn"
  if (status === "bad") return "po-kpi-badge po-kpi-badge--bad"
  return "po-kpi-badge po-kpi-badge--neutral"
}

function kpiBadgeText(status: PlatformKpiCard["status"]) {
  if (status === "ok") return "Ổn định"
  if (status === "warn") return "Cần theo dõi"
  if (status === "bad") return "Ưu tiên"
  return "Vận hành"
}

function SaasKpiCard({ card, isPending }: { card: PlatformKpiCard; isPending: boolean }) {
  const Icon = KPI_ICONS[card.key] || Building2
  const TrendIcon =
    card.trend === "up" ? TrendingUp : card.trend === "down" ? TrendingDown : Minus
  const trendCls =
    card.trend === "up"
      ? "text-emerald-600"
      : card.trend === "down"
        ? "text-rose-600"
        : "text-slate-400"

  const display =
    card.value_bytes != null
      ? formatBytes(card.value_bytes)
      : card.value != null
        ? String(card.value)
        : "—"

  return (
    <div className="po-kpi" data-kpi={card.key} data-trend={card.trend}>
      <div className="po-kpi-top">
        <div className="min-w-0">
          <p className="po-kpi-label">{card.title}</p>
          <div className="po-kpi-value">{isPending ? "…" : display}</div>
          <div className="po-kpi-sub">
            <TrendIcon className={`size-3.5 shrink-0 mt-0.5 ${trendCls}`} />
            <span>{card.subtitle}</span>
          </div>
          <span className={kpiBadgeClass(card.status)}>{kpiBadgeText(card.status)}</span>
        </div>
        <div className="po-kpi-icon-wrap">
          <Icon className="size-[1.15rem]" strokeWidth={2.2} />
        </div>
      </div>
      <MiniSparkline trend={card.trend} />
    </div>
  )
}

function healthPillClass(state: string) {
  if (state === "ok") return "po-health-pill po-health-pill--ok"
  if (state === "error") return "po-health-pill po-health-pill--error"
  if (state === "warn") return "po-health-pill po-health-pill--warn"
  if (state === "demo") return "po-health-pill po-health-pill--demo"
  return "po-health-pill po-health-pill--warn"
}

function SeverityPill({ sev }: { sev: string }) {
  if (sev === "high") return <span className="po-pill-high">Cao</span>
  if (sev === "medium") return <span className="po-pill-mid">Trung bình</span>
  return <span className="po-pill-low">Thấp</span>
}

function PoPanel({
  title,
  description,
  children,
  className,
  bodyClassName,
}: {
  title: string
  description?: ReactNode
  children: ReactNode
  className?: string
  bodyClassName?: string
}) {
  return (
    <section className={`po-panel ${className ?? ""}`.trim()}>
      <header className="po-panel-header">
        <h3 className="po-panel-title">{title}</h3>
        {description ? <p className="po-panel-desc">{description}</p> : null}
      </header>
      <div className={`po-panel-body ${bodyClassName ?? ""}`.trim()}>{children}</div>
    </section>
  )
}

function AIQualityCard({
  summary,
  isPending,
}: {
  summary: AIQualitySummary | null
  isPending: boolean
}) {
  if (isPending) {
    return (
      <div className="flex justify-center py-10">
        <Loader2 className="size-5 animate-spin text-slate-400" />
      </div>
    )
  }

  if (!summary || summary.total_scored === 0) {
    return (
      <div className="flex flex-col items-center py-8 text-center gap-2">
        <Bot className="size-10 text-slate-300" strokeWidth={1.25} />
        <p className="text-sm font-semibold text-slate-700 m-0">Chưa có đủ dữ liệu benchmark</p>
        <p className="text-xs text-slate-500 m-0">
          Chấm điểm trong <code>manual_eval_sheet_v1.csv</code> rồi chạy{" "}
          <code>summarize_eval.py</code>
        </p>
      </div>
    )
  }

  const pct = (r: number | undefined) =>
    r != null ? `${(r * 100).toFixed(0)}%` : "—"
  const fmt = (n: number | undefined) => (n != null ? n.toFixed(2) : "—")

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 gap-x-6 gap-y-4">
      <div className="flex flex-col gap-0.5">
        <span className="text-[11px] font-extrabold uppercase tracking-wider text-slate-500">
          Câu đã chấm
        </span>
        <span className="text-2xl font-extrabold text-slate-900 tabular-nums">
          {summary.total_scored}
        </span>
      </div>
      <div className="flex flex-col gap-0.5">
        <span className="text-[11px] font-extrabold uppercase tracking-wider text-slate-500">
          Base avg
        </span>
        <span className="text-2xl font-extrabold text-slate-600 tabular-nums">
          {fmt(summary.base_avg)}
        </span>
        <span className="text-[11px] text-slate-400">/ 5</span>
      </div>
      <div className="flex flex-col gap-0.5">
        <span className="text-[11px] font-extrabold uppercase tracking-wider text-indigo-500">
          LoRA avg
        </span>
        <span className="text-2xl font-extrabold text-indigo-700 tabular-nums">
          {fmt(summary.lora_avg)}
        </span>
        <span className="text-[11px] text-slate-400">/ 5</span>
      </div>
      <div className="flex flex-col gap-0.5">
        <span className="text-[11px] font-extrabold uppercase tracking-wider text-emerald-600">
          LoRA thắng
        </span>
        <span className="text-lg font-bold text-emerald-700 tabular-nums">
          {summary.lora_wins ?? 0}{" "}
          <span className="text-sm font-medium text-emerald-500">({pct(summary.lora_win_rate)})</span>
        </span>
      </div>
      <div className="flex flex-col gap-0.5">
        <span className="text-[11px] font-extrabold uppercase tracking-wider text-amber-600">
          Base thắng
        </span>
        <span className="text-lg font-bold text-amber-700 tabular-nums">
          {summary.base_wins ?? 0}{" "}
          <span className="text-sm font-medium text-amber-500">({pct(summary.base_win_rate)})</span>
        </span>
      </div>
      <div className="flex flex-col gap-0.5">
        <span className="text-[11px] font-extrabold uppercase tracking-wider text-slate-500">Hòa</span>
        <span className="text-lg font-bold text-slate-600 tabular-nums">
          {summary.ties ?? 0}{" "}
          <span className="text-sm font-medium text-slate-400">({pct(summary.tie_rate)})</span>
        </span>
      </div>
    </div>
  )
}

export default function SuperAdminHomePage() {
  const role = useAuthStore((s) => s.user?.role)
  const user = useAuthStore((s) => s.user)
  const { data, isPending, isError, error, refetch } = usePlatformDashboard()
  const { data: aiSummary, isPending: aiSummaryPending } = useAIQualitySummary()

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  const kpiCards = data?.kpi_cards ?? []
  const tm = data?.charts?.tenants_by_month ?? []
  const tt = data?.tenants_trend
  const health = data?.system_health ?? []
  const attention = data?.tenants_attention ?? []
  const audit = data?.recent_audit ?? []
  const running = data?.running_pipelines ?? []
  const mini = data?.tenant_mini_table ?? []
  const recentCo = data?.recent_companies ?? []

  const cards =
    kpiCards.length > 0
      ? kpiCards
      : [
          {
            key: "total_companies",
            title: "Tổng công ty",
            value: data?.kpis.total_companies ?? 0,
            subtitle: "—",
            trend: "flat" as const,
            status: "neutral" as const,
          },
        ]

  return (
    <ErpWorkbenchShell
      className="po-shell"
      breadcrumbs={[{ label: "SuperAdmin" }, { label: "Tổng quan hệ thống" }]}
      title="Tổng quan hệ thống"
      subtitle={
        <>
          Trung tâm điều hành{" "}
          <strong className="text-slate-800">FIAM Platform</strong>. Theo dõi tenant, pipeline và
          tài nguyên theo thời gian thực — chào{" "}
          <span className="font-semibold text-slate-800">
            {user?.name || user?.username || "SuperAdmin"}
          </span>
          .
        </>
      }
      actions={
        <div className="po-toolbar">
          <button
            type="button"
            className="po-btn-ghost"
            disabled={isPending}
            onClick={() => void refetch()}
          >
            {isPending ? <Loader2 className="size-3.5 animate-spin" /> : null}
            Tải lại
          </button>
          <Link to="/platform/tenants/new" className="po-btn-primary">
            <Plus className="size-3.5" />
            Tạo công ty
          </Link>
        </div>
      }
    >
      <div className="po-page-max">
        {isError ? (
          <div className="po-error-banner">
            <p className="text-sm text-red-900 m-0">
              {error instanceof Error ? error.message : "Lỗi tải dữ liệu."}
            </p>
          </div>
        ) : null}

        <div className="po-kpi-grid">
          {cards.map((c) => (
            <SaasKpiCard key={c.key} card={c as PlatformKpiCard} isPending={isPending} />
          ))}
        </div>

        <div className="mt-8 mb-3 po-page-max">
          <h4 className="po-actions-title m-0">Thao tác nhanh</h4>
        </div>

        <div className="po-quick-grid po-page-max">
          <Link to="/platform/tenants/new" className="po-quick-tile">
            <div className="po-quick-icon">
              <Plus className="size-4" strokeWidth={2.5} />
            </div>
            <div>
              <strong>Tạo công ty</strong>
              <span>Tạo tenant mới &amp; admin (wizard)</span>
            </div>
          </Link>
          <Link to="/platform/settings" className="po-quick-tile">
            <div className="po-quick-icon">
              <Mail className="size-4" strokeWidth={2.5} />
            </div>
            <div>
              <strong>Kiểm tra SMTP</strong>
              <span>Xem biến môi trường &amp; cấu hình gửi mail</span>
            </div>
          </Link>
          <Link to="/platform/pipeline" className="po-quick-tile">
            <div className="po-quick-icon">
              <GitBranch className="size-4" strokeWidth={2.5} />
            </div>
            <div>
              <strong>Xem pipeline</strong>
              <span>ETL &amp; trạng thái theo từng công ty</span>
            </div>
          </Link>
          <Link to="/platform/config/backup" className="po-quick-tile">
            <div className="po-quick-icon">
              <Database className="size-4" strokeWidth={2.5} />
            </div>
            <div>
              <strong>Sao lưu dữ liệu</strong>
              <span>Hướng dẫn &amp; kiểm tra backup</span>
            </div>
          </Link>
          <Link to="/platform/system/users" className="po-quick-tile">
            <div className="po-quick-icon">
              <Users className="size-4" strokeWidth={2.5} />
            </div>
            <div>
              <strong>Người dùng hệ thống</strong>
              <span>Quản trị user toàn nền tảng</span>
            </div>
          </Link>
          <Link to="/platform/settings" className="po-quick-tile">
            <div className="po-quick-icon">
              <Settings className="size-4" strokeWidth={2.5} />
            </div>
            <div>
              <strong>Cấu hình nền tảng</strong>
              <span>Tham số chung &amp; tích hợp</span>
            </div>
          </Link>
        </div>

        <div className="mt-6 grid gap-4 lg:grid-cols-2 po-page-max">
          <PoPanel
            title="Tình trạng hệ thống"
            description="Probe thời gian thực: database, SMTP_HOST / MAIL_SERVER, thư mục data/companies, chế độ AI."
          >
            {isPending ? (
              <div className="flex justify-center py-12">
                <Loader2 className="size-6 animate-spin text-slate-400" />
              </div>
            ) : (
              <>
                {health.map((h) => (
                  <div key={h.id} className="po-health-row">
                    <div className="po-health-label">
                      {h.id === "api" ? (
                        <Server className="size-4 shrink-0 text-slate-500" />
                      ) : h.id === "database" ? (
                        <Database className="size-4 shrink-0 text-slate-500" />
                      ) : h.id === "smtp" ? (
                        <Mail className="size-4 shrink-0 text-slate-500" />
                      ) : h.id === "storage" ? (
                        <HardDrive className="size-4 shrink-0 text-slate-500" />
                      ) : (
                        <Bot className="size-4 shrink-0 text-slate-500" />
                      )}
                      <span className="truncate">{h.label}</span>
                    </div>
                    <span className={healthPillClass(h.state)}>{h.detail}</span>
                  </div>
                ))}
                <div className="po-health-foot">
                  <Link to="/platform/settings" className="po-link-soft">
                    Xem chi tiết cấu hình →
                  </Link>
                </div>
              </>
            )}
          </PoPanel>

          <PoPanel
            title="Pipeline đang chạy"
            description="Theo dõi job ETL đang active (tenant workspace)."
          >
            {isPending ? (
              <div className="flex justify-center py-14">
                <Loader2 className="size-6 animate-spin text-slate-400" />
              </div>
            ) : running.length === 0 ? (
              <div className="po-empty-pipe">
                <Rocket className="size-12 text-indigo-400 mb-2" strokeWidth={1.25} />
                <p className="text-sm font-semibold text-slate-800 m-0">Không có pipeline đang chạy</p>
                <p className="text-sm text-slate-600 mt-2 mb-4 max-w-sm mx-auto leading-relaxed">
                  Hệ thống đang ổn định hoặc chưa có tenant bật ETL. Mở trang pipeline để xem lịch sử
                  &amp; lỗi.
                </p>
                <Link to="/platform/pipeline" className="po-btn-primary text-xs">
                  Xem tất cả pipeline
                </Link>
              </div>
            ) : (
              <ul className="space-y-2 list-none m-0 p-0">
                {running.map((j) => (
                  <li
                    key={j.id}
                    className="flex items-center justify-between gap-2 rounded-[10px] border border-slate-100 bg-white px-3 py-2.5 shadow-sm"
                  >
                    <div className="min-w-0">
                      <div className="text-sm font-bold text-slate-900">Tenant {j.tenant_id}</div>
                      <div className="text-xs text-slate-500">
                        {j.current_step || "—"} · {j.job_type}
                      </div>
                    </div>
                    <span className="po-health-pill po-health-pill--demo">Running</span>
                  </li>
                ))}
              </ul>
            )}
          </PoPanel>
        </div>

        <div className="mt-4 grid gap-4 lg:grid-cols-2 po-page-max">
          <PoPanel
            title="Tenant cần chú ý"
            description="Sinh từ ui_status (disk + pipeline) — không dữ liệu giả."
          >
            <div className="po-panel-body--flush-top -mx-1">
              {isPending ? (
                <Loader2 className="size-5 animate-spin text-slate-400 m-4" />
              ) : attention.length === 0 ? (
                <p className="text-sm text-slate-600 py-2 m-0">Không có tenant cần can thiệp.</p>
              ) : (
                <div className="po-table-wrap">
                  <table className="po-table min-w-[520px]">
                    <thead>
                      <tr>
                        <th>Tenant</th>
                        <th>Vấn đề</th>
                        <th>Mức độ</th>
                        <th>Hành động</th>
                      </tr>
                    </thead>
                    <tbody>
                      {attention.map((row) => (
                        <tr key={row.tenant_id}>
                          <td className="font-semibold">{row.tenant_name}</td>
                          <td className="text-slate-600">{row.issue}</td>
                          <td>
                            <SeverityPill sev={row.severity} />
                          </td>
                          <td>
                            <Link
                              to={row.action_path}
                              className="inline-flex items-center gap-1 text-xs font-bold text-blue-600 hover:underline"
                            >
                              {row.action_label}
                              <ExternalLink className="size-3" />
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </PoPanel>

          <PoPanel title="Hoạt động gần đây" description="Nhật ký audit (12 bản ghi mới nhất).">
            <div className="max-h-80 overflow-y-auto po-panel-body--flush-top pr-1">
              {isPending ? (
                <Loader2 className="size-5 animate-spin text-slate-400 m-4" />
              ) : audit.length === 0 ? (
                <p className="text-sm text-slate-600 py-2 m-0">
                  Chưa có nhật ký audit hoặc bảng trống.
                </p>
              ) : (
                audit.map((a) => (
                  <div key={a.id} className="po-timeline-item">
                    <div className="font-semibold text-slate-900 text-sm">{a.action || "—"}</div>
                    <div className="text-xs text-slate-500 mt-0.5">
                      {a.username || "?"} · {a.created_at || ""}
                    </div>
                    {a.detail ? (
                      <div className="text-xs text-slate-600 mt-1 line-clamp-2">{a.detail}</div>
                    ) : null}
                  </div>
                ))
              )}
              <div className="pt-3 mt-1 border-t border-slate-100">
                <Link to="/platform/audit" className="po-link-soft">
                  Xem nhật ký đầy đủ →
                </Link>
              </div>
            </div>
          </PoPanel>
        </div>

        <PoPanel
          className="mt-4"
          title="AI Quality"
          description="Benchmark LoRA vs Base model — đánh giá thủ công thang 1–5."
        >
          <AIQualityCard summary={aiSummary ?? null} isPending={aiSummaryPending} />
        </PoPanel>

        <PoPanel
          className="mt-4"
          title="Xu hướng tenant &amp; danh sách rút gọn"
          description={
            tt?.eligible
              ? "Đủ từ 2 tháng trở lên (created_at) để hiển thị biểu đồ."
              : tt?.hint ||
                "Hệ thống cần tối thiểu 2 tháng dữ liệu tenant để vẽ xu hướng đáng tin."
          }
        >
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="min-h-[240px]">
              {isPending ? (
                <div className="flex h-full items-center justify-center py-12">
                  <Loader2 className="size-6 animate-spin text-slate-400" />
                </div>
              ) : tt?.eligible ? (
                <div className="po-chart-box h-[260px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={tm} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                      <XAxis dataKey="month" tick={{ fontSize: 11, fill: "#64748b" }} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#64748b" }} />
                      <Tooltip
                        contentStyle={{
                          borderRadius: 8,
                          border: "1px solid #e2e8f0",
                          fontSize: 12,
                        }}
                      />
                      <Bar dataKey="count" name="Tenant mới" fill="#4f46e8" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="po-trend-placeholder">
                  <p className="text-base font-bold text-slate-900 m-0">{tt?.title}</p>
                  <p className="text-sm text-slate-600 mt-2 mb-0 max-w-md leading-relaxed">
                    {tt?.hint ||
                      "Hệ thống cần tối thiểu 2 tháng dữ liệu tenant (created_at khác tháng) để vẽ biểu đồ."}
                  </p>
                </div>
              )}
            </div>
            <div>
              <div className="text-[11px] font-extrabold uppercase tracking-wider text-slate-500 mb-2">
                Mini bảng tenant
              </div>
              <div className="po-table-wrap">
                <table className="po-table min-w-[320px]">
                  <thead>
                    <tr>
                      <th>Tenant</th>
                      <th>Trạng thái</th>
                      <th>Mart</th>
                    </tr>
                  </thead>
                  <tbody>
                    {mini.length === 0 ? (
                      <tr>
                        <td colSpan={3} className="text-center text-slate-500 py-8">
                          Chưa có tenant.
                        </td>
                      </tr>
                    ) : (
                      mini.map((t) => (
                        <tr key={t.company_id}>
                          <td className="font-semibold">{t.name}</td>
                          <td className="text-slate-600 text-xs">{uiStatusLabel(t.ui_status)}</td>
                          <td>
                            {t.has_data ? (
                              <span className="po-health-pill po-health-pill--ok">Có</span>
                            ) : (
                              <span className="po-health-pill po-health-pill--warn">Chưa</span>
                            )}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </PoPanel>

        <PoPanel className="mt-4" title="Danh sách công ty (tenant) gần đây">
          <div className="po-panel-body--flush-top -mx-1">
            {isPending ? (
              <Loader2 className="size-5 animate-spin text-slate-400 m-4" />
            ) : (
              <div className="po-table-wrap">
                <table className="po-table min-w-[900px]">
                  <thead>
                    <tr>
                      <th>Công ty</th>
                      <th>Trạng thái</th>
                      <th>Admin</th>
                      <th>Gói</th>
                      <th>Dung lượng</th>
                      <th>Mart</th>
                      <th>Pipeline</th>
                      <th>Đồng bộ</th>
                      <th>Thao tác</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recentCo.length === 0 ? (
                      <tr>
                        <td colSpan={9} className="text-center text-slate-500 py-10">
                          Chưa có dữ liệu.
                        </td>
                      </tr>
                    ) : (
                      recentCo.map((c) => (
                        <tr key={c.company_id}>
                          <td className="font-semibold text-slate-900">{c.name}</td>
                          <td>
                            <span className="po-health-pill po-health-pill--ok text-[10px]">
                              {uiStatusLabel(c.ui_status)}
                            </span>
                          </td>
                          <td className="text-slate-600">{c.admin_name || "—"}</td>
                          <td>
                            <span className="po-pill-plan uppercase">
                              {(c.plan_code || "starter").toUpperCase()}
                            </span>
                          </td>
                          <td className="tabular-nums text-slate-600">
                            {formatBytes(c.storage_bytes ?? 0)}
                          </td>
                          <td>
                            {c.mart_ok ? (
                              <span className="text-emerald-600 font-bold text-xs">OK</span>
                            ) : (
                              <span className="text-amber-700 font-bold text-xs">Thiếu</span>
                            )}
                          </td>
                          <td className="text-xs">{pipelineLabel(c.pipeline_status)}</td>
                          <td className="text-xs text-slate-500">{c.last_sync_at || "—"}</td>
                          <td>
                            <Link
                              to={`/platform/tenants?highlight=${encodeURIComponent(c.company_id)}`}
                              className="inline-flex items-center gap-1 text-xs font-bold text-blue-600 hover:underline"
                            >
                              <Wrench className="size-3.5" />
                              Mở
                            </Link>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </PoPanel>

        {(data?.alerts?.length ?? 0) > 0 ? (
          <PoPanel className="mt-4" title="Cảnh báo pipeline">
            <ul className="space-y-2 list-none m-0 p-0">
              {data!.alerts.map((a, i) => (
                <li key={`${a.title}-${i}`} className="po-alert-card">
                  <div className="font-bold text-red-950 text-sm">{a.title}</div>
                  <div className="text-xs text-red-900/90 mt-1">{a.detail}</div>
                </li>
              ))}
            </ul>
          </PoPanel>
        ) : null}
      </div>
    </ErpWorkbenchShell>
  )
}
