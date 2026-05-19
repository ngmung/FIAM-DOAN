import {
  Shield,
  TrendingUp,
  Loader2,
  DollarSign,
  Activity,
  Download,
} from "lucide-react"
import { isAxiosError } from "axios"
import { useMemo } from "react"
import { Navigate } from "react-router-dom"
import { AreaChart, Area, ResponsiveContainer } from "recharts"
import TopRiskCustomers from "@/components/dashboard/TopRiskCustomers"
import TasksPanel from "@/components/dashboard/TasksPanel"
import DebtDistribution from "@/components/dashboard/DebtDistribution"
import AICopilotBox from "@/components/dashboard/AICopilotBox"
import AlertHistory from "@/components/dashboard/AlertHistory"
import RevenueForecastWidget from "@/components/dashboard/RevenueForecastWidget"
import AiInsightFeed from "@/components/dashboard/AiInsightFeed"
import AIInsightCard from "@/components/dashboard/AIInsightCard"
import {
  useRevenueForecast,
  useKPI,
  useMartMeta,
  useTopRisk,
  useAIInsight,
  useExportSummaryXlsx,
} from "@/hooks/useDashboard"
import { useTenantStatus } from "@/hooks/useTenantStatus"
import TenantActivationEmptyState from "@/components/dashboard/TenantActivationEmptyState"
import { Button } from "@/components/ui/button"
import { useAuthStore } from "@/stores/authStore"
import { useSelectedCompanyStore } from "@/stores/selectedCompanyStore"
import { DASHBOARD_PRIMARY_YEAR } from "@/config/dashboardDataScope"
import { cn } from "@/lib/utils"

import type { User } from "@/stores/authStore"

// ─── HeroKPICard ────────────────────────────────────────────────────────────
type HeroKPICardProps = {
  icon: React.ComponentType<{ className?: string }>
  gradientFrom: string
  gradientTo: string
  stroke: string
  label: string
  value: string
  /** Semantic context — AI insight, data source, confidence level. Never delta/comparison. */
  contextText?: string
  sparklineData?: number[]
  progressValue?: number
  progressLabel?: string
}

function HeroKPICard({
  icon: Icon,
  gradientFrom,
  gradientTo,
  stroke,
  label,
  value,
  contextText,
  sparklineData = [],
  progressValue,
  progressLabel,
}: HeroKPICardProps) {
  const chartData = sparklineData.map((v, i) => ({ i, v }))
  const hasSparkline = chartData.length > 1 && progressValue === undefined

  return (
    <div className="relative rounded-2xl border border-white/10 bg-white/8 backdrop-blur-sm p-4 overflow-hidden hover:bg-white/12 transition-colors">
      {/* Icon + label */}
      <div className="flex items-start justify-between mb-3">
        <div
          className={cn(
            "w-9 h-9 rounded-xl flex items-center justify-center shadow-md shrink-0",
            `bg-gradient-to-br ${gradientFrom} ${gradientTo}`
          )}
        >
          <Icon className="w-4.5 h-4.5 text-white" />
        </div>
        <span className="text-[10px] font-semibold uppercase tracking-widest text-slate-400 text-right max-w-[110px] leading-tight">
          {label}
        </span>
      </div>

      {/* Value */}
      <div className="text-2xl font-extrabold text-white tracking-tight leading-none mb-2">
        {value}
      </div>

      {/* Semantic context */}
      {contextText && (
        <p className="text-[11px] text-slate-400 mb-2 leading-snug">
          {contextText}
        </p>
      )}

      {/* Progress bar (AI Risk Score card) */}
      {progressValue !== undefined && (
        <div className="mt-1">
          <div className="h-1.5 bg-white/10 rounded-full overflow-hidden">
            <div
              className={cn(
                "h-full rounded-full transition-all",
                progressValue >= 75
                  ? "bg-rose-400"
                  : progressValue >= 50
                    ? "bg-amber-400"
                    : "bg-emerald-400"
              )}
              style={{ width: `${progressValue}%` }}
            />
          </div>
          {progressLabel && (
            <p className="text-[10px] text-slate-400 mt-1">{progressLabel}</p>
          )}
        </div>
      )}

      {/* Sparkline */}
      {hasSparkline && (
        <div className="h-10 -mx-1 mt-1">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={chartData} margin={{ top: 0, right: 0, left: 0, bottom: 0 }}>
              <defs>
                <linearGradient id={`hkpi-${stroke.replace("#", "")}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={stroke} stopOpacity={0.35} />
                  <stop offset="95%" stopColor={stroke} stopOpacity={0} />
                </linearGradient>
              </defs>
              <Area
                type="monotone"
                dataKey="v"
                stroke={stroke}
                strokeWidth={1.5}
                fill={`url(#hkpi-${stroke.replace("#", "")})`}
                dot={false}
                isAnimationActive={false}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  )
}

// ─── Shell ───────────────────────────────────────────────────────────────────
type DashboardShellProps = {
  user: User | null | undefined
  isSuperAdmin: boolean
}

function AdminDashboardShell({ user, isSuperAdmin }: DashboardShellProps) {
  const selectedCompanyId = useSelectedCompanyStore((s) => s.selectedCompanyId)
  const selectedCompanyName = useSelectedCompanyStore((s) => s.selectedCompanyName)
  const tenantQuery = useTenantStatus(!isSuperAdmin)

  const { data: kpi, isLoading, isPending, isError, error, refetch, isFetching } = useKPI()
  const { data: forecast } = useRevenueForecast()
  const { data: martMeta } = useMartMeta()
  const { data: topRisk10 } = useTopRisk(10)
  const { data: insight } = useAIInsight()
  const exportXlsx = useExportSummaryXlsx()

  const avgRiskScore = useMemo(() => {
    if (!topRisk10 || topRisk10.length === 0) return null
    const top5 = topRisk10.slice(0, 5)
    return Math.round(top5.reduce((s, c) => s + c.risk_score, 0) / top5.length)
  }, [topRisk10])

  if (!isSuperAdmin) {
    if (tenantQuery.isLoading) {
      return (
        <TenantActivationEmptyState tenant={undefined} isLoading companyName={user?.company} companyId={user?.company_id} />
      )
    }
    const t = tenantQuery.data
    if (tenantQuery.isError || !t || t.tenant_status !== "ACTIVE") {
      return (
        <TenantActivationEmptyState tenant={t ?? undefined} isLoading={false} companyName={user?.company} companyId={user?.company_id} />
      )
    }
  }

  return (
    <div className="space-y-4">
      {user?.role === "SuperAdmin" ? (
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
          <strong>SuperAdmin:</strong> đang xem mart mẫu (
          <code className="font-mono">FIAM_DEFAULT_COMPANY_ID</code>). Đăng nhập tài khoản công ty để xem đúng tenant.
        </div>
      ) : null}

      {/* ══════════════════════════════════════════
          HERO — dark gradient với 4 KPI glass cards
      ══════════════════════════════════════════ */}
      <div className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-indigo-950 via-violet-900 to-slate-900 shadow-xl">
        {/* Glow overlays */}
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_left,rgba(139,92,246,0.28),transparent_55%)]" />
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_bottom_right,rgba(99,102,241,0.2),transparent_60%)]" />
        <div className="pointer-events-none absolute bottom-0 right-0 w-64 h-64 rounded-full bg-violet-600/10 blur-3xl" />

        <div className="relative z-10 px-5 py-3 sm:px-8 sm:py-4">
          {/* Title row */}
          <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2 mb-3">
            <div>
              <div className="flex items-center gap-2 mb-1.5">
                <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-400/30 bg-emerald-400/10 px-2.5 py-0.5 text-[10px] font-black uppercase tracking-widest text-emerald-300">
                  AI Engine · Dữ liệu năm {DASHBOARD_PRIMARY_YEAR}
                </span>
                <span className="text-[10px] font-medium text-slate-500 uppercase tracking-wider">
                  {selectedCompanyName ?? `Năm tài chính ${DASHBOARD_PRIMARY_YEAR}`}
                  {martMeta?.using_demo_mart ? " · Dữ liệu mẫu" : ""}
                </span>
              </div>
              <h1 className="text-xl font-black leading-tight tracking-tight text-white sm:text-2xl">
                AI Phân Tích Rủi Ro &{" "}
                <span className="bg-gradient-to-r from-violet-300 to-indigo-300 bg-clip-text text-transparent">
                  Dự Báo Doanh Thu
                </span>
              </h1>
              <p className="mt-1 text-xs text-slate-400 max-w-lg">
                Phân tích khách hàng, doanh thu và rủi ro bằng AI
              </p>
            </div>
            {/* Nút xuất báo cáo */}
            <button
              type="button"
              disabled={exportXlsx.isPending}
              onClick={() => exportXlsx.mutate()}
              className="self-start inline-flex items-center gap-2 rounded-xl border border-white/20 bg-white/10 hover:bg-white/18 px-4 py-2 text-sm font-semibold text-white transition-colors shrink-0 disabled:opacity-50"
            >
              {exportXlsx.isPending ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Download className="w-4 h-4" />
              )}
              Xuất báo cáo
            </button>
          </div>

          {/* 4 KPI glass cards */}
          {isLoading || isPending ? (
            <div className="flex items-center justify-center h-20">
              <Loader2 className="w-5 h-5 text-white/60 animate-spin" />
              <span className="ml-2 text-sm text-slate-400">Đang tải dữ liệu...</span>
            </div>
          ) : isError || !kpi ? (
            <div className="rounded-xl border border-rose-400/30 bg-rose-400/10 p-4 text-sm text-rose-300 space-y-2">
              <p className="font-medium">Không thể tải dữ liệu KPI.</p>
              {isAxiosError(error) && error.code === "ERR_NETWORK" && (
                <p className="text-xs opacity-80">Không kết nối được backend — kiểm tra Flask API cổng 5000.</p>
              )}
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="border-rose-400/40 text-rose-200 hover:bg-rose-400/10"
                disabled={isFetching}
                onClick={() => void refetch()}
              >
                {isFetching ? "Đang thử lại..." : "Tải lại"}
              </Button>
            </div>
          ) : (
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
              {/* Card 1 — Doanh thu dự báo */}
              <HeroKPICard
                icon={TrendingUp}
                gradientFrom="from-violet-500"
                gradientTo="to-indigo-600"
                stroke="#8b5cf6"
                label="Doanh thu dự báo 30 ngày"
                value={
                  forecast?.total_billion != null
                    ? `${forecast.total_billion.toFixed(2)} tỷ`
                    : "—"
                }
                contextText={
                  forecast?.confidence != null
                    ? `Độ tin cậy dự báo: ${forecast.confidence}% · Hình dạng dự báo 30 ngày`
                    : "Dự báo từ dữ liệu doanh thu gần nhất"
                }
                sparklineData={forecast?.points?.map((p: { value_billion: number }) => p.value_billion) ?? []}
              />

              {/* Card 2 — Dư nợ nhóm rủi ro */}
              <HeroKPICard
                icon={DollarSign}
                gradientFrom="from-rose-500"
                gradientTo="to-pink-600"
                stroke="#f43f5e"
                label="Dư nợ nhóm rủi ro"
                value={String(
                  kpi.expected_loss?.value != null ? kpi.expected_loss.value : kpi.debt.value
                )}
                contextText="Tổng dư nợ của nhóm khách hàng rủi ro cao"
                sparklineData={kpi.expected_loss?.sparkline ?? kpi.debt.sparkline}
              />

              {/* Card 3 — Khách hàng rủi ro cao */}
              <HeroKPICard
                icon={Shield}
                gradientFrom="from-amber-500"
                gradientTo="to-orange-600"
                stroke="#f59e0b"
                label="Khách hàng rủi ro cao"
                value={String(kpi.high_risk_count.value)}
                contextText="Khách hàng có AI Risk Score ≥ 80 / 100"
                sparklineData={kpi.high_risk_count.sparkline}
              />

              {/* Card 4 — AI Risk Score */}
              <HeroKPICard
                icon={Activity}
                gradientFrom="from-emerald-500"
                gradientTo="to-teal-600"
                stroke="#10b981"
                label="AI Risk Score (top 5 KH)"
                value={avgRiskScore != null ? `${avgRiskScore} /100` : "—"}
                progressValue={avgRiskScore ?? 0}
                progressLabel={
                  avgRiskScore != null
                    ? avgRiskScore >= 75
                      ? "Ngưỡng cảnh báo — cần hành động"
                      : avgRiskScore >= 50
                        ? "Mức trung bình — theo dõi chặt"
                        : "Mức an toàn — tiếp tục giám sát"
                    : undefined
                }
              />
            </div>
          )}

        </div>
      </div>

      {/* ── AI signal strip ── */}
      <AiInsightFeed compact />

      {/* ══════════════════════════════════════════
          HÀNG 2: Dự báo doanh thu | Phân bổ rủi ro
      ══════════════════════════════════════════ */}
      <div className="grid grid-cols-1 lg:grid-cols-[3fr_2fr] gap-4">
        {/* Dự báo doanh thu — chart lớn */}
        <RevenueForecastWidget variant="card" chartHeightClass="h-72" />

        {/* Phân bổ mức độ rủi ro — donut */}
        <DebtDistribution insight={insight} />
      </div>

      {/* ══════════════════════════════════════════
          HÀNG 3: KH rủi ro cao | Phân tích AI | Trợ lý AI
      ══════════════════════════════════════════ */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Top 5 khách hàng rủi ro cao */}
        <TopRiskCustomers limit={5} />

        {/* Phân tích AI nổi bật */}
        <AIInsightCard topRisk={topRisk10} forecast={forecast} insight={insight} />

        {/* Trợ lý AI Copilot */}
        <AICopilotBox
          dashboardYear={DASHBOARD_PRIMARY_YEAR}
          highRiskCount={kpi ? Number(kpi.high_risk_count.value) : undefined}
          debtTrendPct={kpi?.debt.trend}
          showContextBar={false}
          mode="admin"
          useLLM={true}
          companyIds={selectedCompanyId ? [selectedCompanyId] : undefined}
        />
      </div>

      {/* ══════════════════════════════════════════
          HÀNG 4: Lịch sử cảnh báo | Nhiệm vụ
      ══════════════════════════════════════════ */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <AlertHistory />
        <TasksPanel />
      </div>
    </div>
  )
}

// ─── Guard ───────────────────────────────────────────────────────────────────
export default function AdminDashboard() {
  const user = useAuthStore((s) => s.user)
  const selectedCompanyId = useSelectedCompanyStore((s) => s.selectedCompanyId)
  const isSuperAdmin = user?.role === "SuperAdmin"

  if (!isSuperAdmin) {
    const hasAnyCompany = (user?.company_ids?.length ?? 0) > 0 || !!user?.company_id
    if (!hasAnyCompany) {
      return (
        <TenantActivationEmptyState
          tenant={undefined}
          isLoading={false}
          companyName={user?.company}
          companyId={user?.company_id}
          missingCompany
        />
      )
    }
    if (!selectedCompanyId) {
      return <Navigate to="/admin/companies" replace />
    }
  }

  return <AdminDashboardShell user={user} isSuperAdmin={!!isSuperAdmin} />
}
