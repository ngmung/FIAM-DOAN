import { useMemo, useState } from "react"
import { Link } from "react-router-dom"
import {
  TrendingUp,
  Wallet,
  AlertTriangle,
  Star,
  Users,
  BarChart3,
  ArrowRight,
  CalendarDays,
  Database,
} from "lucide-react"
import DebtTrendChart from "@/components/dashboard/DebtTrendChart"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { AnalysisStepTitle } from "@/components/analytics/AnalysisStepTitle"
import { AnalysisToolbar } from "@/components/analytics/AnalysisToolbar"
import { periodToMonths, type AnalysisPeriodLabel } from "@/components/analytics/analysisPeriod"
import { AnalyticsKpiTile } from "@/components/analytics/AnalyticsKpiTile"
import { AnalyticsAiStrip } from "@/components/analytics/AnalyticsAiStrip"
import { Button } from "@/components/ui/button"
import { useDebtTrend, useKPI, useAIInsight, useTopRisk } from "@/hooks/useDashboard"
import type { DebtTrendPoint } from "@/types/dashboard"

function formatMonthRangeVn(monthLabels: string[]): string {
  if (!monthLabels.length) return "—"
  const parse = (s: string) => {
    const [y, m] = s.split("-").map((x) => parseInt(x, 10))
    if (!y || !m) return null
    return new Date(y, m - 1, 1)
  }
  const d0 = parse(monthLabels[0])
  const dLast = parse(monthLabels[monthLabels.length - 1])
  if (!d0 || !dLast) return "—"
  const end = new Date(dLast.getFullYear(), dLast.getMonth() + 1, 0)
  const f = (d: Date) =>
    d.toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" })
  return `${f(d0)} – ${f(end)}`
}

function scaleHalfCompare(trend: DebtTrendPoint[]): number | null {
  if (trend.length < 2) return null
  const n = trend.length
  const mid = Math.floor(n / 2)
  if (mid < 1 || n - mid < 1) return null
  const a = trend.slice(0, mid).reduce((s, p) => s + p.total_debt, 0) / mid
  const b = trend.slice(mid).reduce((s, p) => s + p.total_debt, 0) / (n - mid)
  if (a <= 0) return null
  return ((b - a) / a) * 100
}

function overdueVsEarlyHalf(trend: DebtTrendPoint[]): { last: number; deltaVsEarlyAvg: number } | null {
  if (trend.length < 2) return null
  const mid = Math.floor(trend.length / 2)
  const early = trend.slice(0, mid).reduce((s, p) => s + p.overdue_rate, 0) / Math.max(1, mid)
  const last = trend[trend.length - 1]?.overdue_rate ?? 0
  return { last, deltaVsEarlyAvg: last - early }
}

type ActionCardProps = {
  icon: React.ComponentType<{ className?: string }>
  iconClass: string
  title: string
  desc: string
  href: string
}

function ActionCard({ icon: Icon, iconClass, title, desc, href }: ActionCardProps) {
  return (
    <Link
      to={href}
      className="group flex items-center gap-3 rounded-xl border border-gray-200 bg-white p-4 shadow-sm transition-shadow hover:shadow-md"
    >
      <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${iconClass}`}>
        <Icon className="h-4 w-4" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-gray-900 transition-colors group-hover:text-violet-700">
          {title}
        </p>
        <p className="mt-0.5 text-xs leading-snug text-gray-500">{desc}</p>
      </div>
      <ArrowRight className="h-4 w-4 shrink-0 text-gray-400 transition-colors group-hover:text-gray-600" />
    </Link>
  )
}

export default function RevenueAnalysisPage() {
  const [period, setPeriod] = useState<AnalysisPeriodLabel>("6 tháng gần nhất")
  const months = periodToMonths(period)

  const syncMonthsFromChart = (m: number) => {
    const label =
      m >= 12 ? "12 tháng gần nhất" : m <= 3 ? "3 tháng gần nhất" : "6 tháng gần nhất"
    setPeriod(label as AnalysisPeriodLabel)
  }

  const { data: kpi, isLoading: kpiLoad } = useKPI()
  const { data: trend } = useDebtTrend(months)
  const { data: insight } = useAIInsight()
  const { data: topRisk } = useTopRisk(5)

  const dateRangeLabel = useMemo(
    () => (trend?.length ? formatMonthRangeVn(trend.map((p) => p.month)) : "—"),
    [trend]
  )

  const scaleDeltaPct = useMemo(() => (trend?.length ? scaleHalfCompare(trend) : null), [trend])

  const avgMonthlyStr = useMemo(() => {
    if (!trend?.length) return "—"
    const sum = trend.reduce((s, p) => s + p.total_debt, 0)
    return `${(sum / trend.length).toFixed(1)} tỷ`
  }, [trend])

  const avgMonthlyTrendPct = useMemo(
    () => (trend?.length ? scaleHalfCompare(trend) : null),
    [trend]
  )

  const overdueInfo = useMemo(
    () => (trend?.length ? overdueVsEarlyHalf(trend) : null),
    [trend]
  )

  const ytdDisplay = useMemo(() => {
    if (kpiLoad) return "…"
    if (kpi?.revenue.value != null && String(kpi.revenue.value).trim() !== "") {
      return String(kpi.revenue.value)
    }
    if (trend?.length) {
      const sum = trend.reduce((s, p) => s + p.total_debt, 0)
      return `${sum.toFixed(1)} tỷ`
    }
    return "—"
  }, [kpi, kpiLoad, trend])

  const ytdTrendLine = useMemo(() => {
    if (scaleDeltaPct != null) {
      const sign = scaleDeltaPct >= 0 ? "↑" : "↓"
      return `${sign} ${Math.abs(scaleDeltaPct).toFixed(1)}% so với 6 tháng trước`
    }
    if (kpi) return `↑ ${Math.abs(kpi.revenue.trend).toFixed(1)}% so với kỳ trước`
    return undefined
  }, [kpi, scaleDeltaPct])

  const avgTrendLine = useMemo(() => {
    if (avgMonthlyTrendPct != null) {
      const sign = avgMonthlyTrendPct >= 0 ? "↑" : "↓"
      return `${sign} ${Math.abs(avgMonthlyTrendPct).toFixed(1)}% so với 6 tháng trước`
    }
    if (kpi) return `↑ ${Math.abs(kpi.debt.trend).toFixed(1)}% so với kỳ trước (proxy)`
    return undefined
  }, [kpi, avgMonthlyTrendPct])

  const overdueTrendLine = useMemo(() => {
    if (overdueInfo) {
      const d = overdueInfo.deltaVsEarlyAvg
      const sign = d >= 0 ? "↑" : "↓"
      return `${sign} ${Math.abs(d).toFixed(1)} điểm % so với 6 tháng trước`
    }
    return undefined
  }, [overdueInfo])

  const topShare = useMemo(() => {
    const top = topRisk?.[0]
    const last = trend?.length ? trend[trend.length - 1] : undefined
    const lastB = last?.total_debt ?? 0
    if (!top || lastB <= 0) return { pct: null as string | null, name: top?.name ?? null }
    const pct = Math.min(95, Math.round((top.total_debt / 1e9 / lastB) * 100))
    return { pct: `${pct}%`, name: top.name }
  }, [topRisk, trend])

  const momRevPct = useMemo(() => {
    if (!trend || trend.length < 2) return null
    const a = trend[trend.length - 2].total_debt
    const b = trend[trend.length - 1].total_debt
    if (a <= 0) return null
    return ((b - a) / a) * 100
  }, [trend])

  const insightLine = useMemo(() => {
    if (
      momRevPct != null &&
      overdueInfo != null &&
      Number.isFinite(momRevPct) &&
      Number.isFinite(overdueInfo.last)
    ) {
      const up = momRevPct >= 0
      const lateUp = overdueInfo.deltaVsEarlyAvg > 0.5
      return `Doanh thu ${up ? "tăng" : "giảm"} mạnh trong tháng mới nhất (~${Math.abs(momRevPct).toFixed(0)}% MoM) nhưng tỷ lệ nợ quá hạn ${lateUp ? "cũng tăng lên " : "ở mức "}${overdueInfo.last.toFixed(0)}%. Cần theo dõi nhóm khách hàng nhóm C.`
    }
    return (
      insight?.root_cause ||
      insight?.main_message ||
      (overdueInfo != null
        ? `Tỷ lệ quá hạn ~${overdueInfo.last.toFixed(1)}% trên chuỗi ${months} tháng — ưu tiên giám sát nhóm C.`
        : "Đồng bộ mart để nhận insight định kỳ từ API.")
    )
  }, [momRevPct, overdueInfo, insight, months])

  const aiPanelBullets = useMemo(() => {
    const lines: string[] = []
    if (momRevPct != null && Number.isFinite(momRevPct)) {
      lines.push(
        `Doanh thu tháng gần nhất ${momRevPct >= 0 ? "tăng" : "giảm"} ${Math.abs(momRevPct).toFixed(1)}% MoM.`
      )
    }
    if (overdueInfo) {
      const dir = overdueInfo.deltaVsEarlyAvg > 0 ? "tăng" : "giảm"
      lines.push(`Tỷ lệ quá hạn ${overdueInfo.last.toFixed(1)}% — ${dir} so với nửa đầu kỳ.`)
    }
    if (topShare.name && topShare.pct) {
      lines.push(`${topShare.name} chiếm ${topShare.pct} doanh thu — cần theo dõi ưu tiên.`)
    }
    return lines
  }, [momRevPct, overdueInfo, topShare])

  const tooltipCustomers = topRisk?.map((c) => ({ name: c.name, total_debt: c.total_debt })) ?? []

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Phân tích" }, { label: "Doanh thu" }]}
      title={
        <AnalysisStepTitle
          step={1}
          title="Phân tích doanh thu"
          badgeVariant="square"
          emphaticTitle
        />
      }
      subtitle="Biểu đồ xu hướng theo tháng — cùng nguồn mart với dashboard."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <AnalysisToolbar
            period={period}
            onPeriodChange={setPeriod}
            dateRangeLabel={dateRangeLabel}
          />
          <Button variant="outline" size="sm" className="h-8 text-xs" asChild>
            <Link to="/admin">AI Command Center</Link>
          </Button>
        </div>
      }
      constrainPage="max-w-[1600px]"
    >
      <div className="space-y-6">

        {/* ── Row 1: KPI grid ── */}
        <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
          <AnalyticsKpiTile
            label="Doanh thu YTD"
            value={ytdDisplay}
            trend={ytdTrendLine}
            trendTone={scaleDeltaPct == null ? "neutral" : scaleDeltaPct >= 0 ? "up-good" : "up-bad"}
            icon={TrendingUp}
            iconColor="violet"
            iconSide="left"
          />
          <AnalyticsKpiTile
            label="Doanh thu TB / tháng"
            value={avgMonthlyStr}
            trend={avgTrendLine}
            trendTone={avgMonthlyTrendPct == null ? "neutral" : avgMonthlyTrendPct >= 0 ? "up-good" : "up-bad"}
            icon={Wallet}
            iconColor="sky"
            iconSide="left"
          />
          <AnalyticsKpiTile
            label="Tỷ lệ quá hạn"
            value={overdueInfo != null ? `${overdueInfo.last.toFixed(1)}%` : "—"}
            trend={overdueTrendLine}
            trendTone="up-bad"
            icon={AlertTriangle}
            iconColor="rose"
            iconSide="left"
          />
          <AnalyticsKpiTile
            label="Top KH đóng góp"
            value={topShare.pct ?? "—"}
            footnote={topShare.name ?? undefined}
            icon={Star}
            iconColor="amber"
            iconSide="left"
          />
        </div>

        {/* ── Row 2: Chart (2fr) + AI Insight panel (420px) ── */}
        <div className="grid grid-cols-[minmax(0,2fr)_420px] gap-6 items-start">

          {/* Chart card */}
          <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
            <DebtTrendChart
              months={months}
              onMonthsChange={syncMonthsFromChart}
              chartTitle="Xu hướng doanh thu & tỷ lệ nợ quá hạn"
              seriesNames={{
                primaryBars: "Doanh thu (tỷ)",
                overdueBars: "Nợ quá hạn (tỷ)",
                line: "% Quá hạn",
              }}
              showPeriodDropdown={false}
              topRiskForTooltip={tooltipCustomers}
            />
          </div>

          {/* AI Insight panel */}
          <AnalyticsAiStrip
            variant="panel"
            actionLabel="Xem phân tích chi tiết →"
            actionTo="/admin/ai/copilot"
            bullets={aiPanelBullets}
          >
            {insightLine}
          </AnalyticsAiStrip>
        </div>

        {/* ── Row 3: Action cards (left) + Data overview (right) ── */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">

          {/* Hành động đề xuất */}
          <div>
            <p className="mb-3 text-[11px] font-bold uppercase tracking-wide text-gray-400">
              Hành động đề xuất
            </p>
            <div className="space-y-2">
              <ActionCard
                icon={Users}
                iconClass="bg-violet-50 text-violet-600"
                title="Top KH đóng góp doanh thu"
                desc="Xem danh sách khách hàng đóng góp doanh thu cao nhất theo kỳ."
                href="/admin/analytics/segment"
              />
              <ActionCard
                icon={AlertTriangle}
                iconClass="bg-rose-50 text-rose-600"
                title="KH nợ quá hạn cao"
                desc="Theo dõi nhóm khách hàng có tỷ lệ nợ quá hạn tăng cao."
                href="/admin/risk-customers"
              />
              <ActionCard
                icon={BarChart3}
                iconClass="bg-sky-50 text-sky-600"
                title="Phân tích nhóm khách hàng"
                desc="Phân khúc khách hàng theo doanh thu và mức độ rủi ro."
                href="/admin/analytics/segment"
              />
            </div>
          </div>

          {/* Tổng quan dữ liệu */}
          <div>
            <p className="mb-3 text-[11px] font-bold uppercase tracking-wide text-gray-400">
              Tổng quan dữ liệu
            </p>
            <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm space-y-4">
              <div className="flex items-start gap-3">
                <CalendarDays className="mt-0.5 h-4 w-4 shrink-0 text-gray-400" />
                <div className="min-w-0">
                  <p className="text-[10px] font-bold uppercase tracking-wide text-gray-400">Kỳ dữ liệu</p>
                  <p className="mt-0.5 text-sm font-semibold text-gray-800 truncate">{dateRangeLabel}</p>
                </div>
              </div>
              <div className="flex items-start gap-3">
                <Database className="mt-0.5 h-4 w-4 shrink-0 text-gray-400" />
                <div className="min-w-0">
                  <p className="text-[10px] font-bold uppercase tracking-wide text-gray-400">Số điểm dữ liệu</p>
                  <p className="mt-0.5 text-sm font-semibold text-gray-800">
                    {trend?.length ?? 0} tháng (nguồn mart công ty)
                  </p>
                </div>
              </div>
              <div className="border-t border-gray-100 pt-1">
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-lg bg-gray-50 px-3 py-2.5 text-center">
                    <p className="text-[10px] font-bold uppercase tracking-wide text-gray-400">
                      Trung bình / tháng
                    </p>
                    <p className="mt-1 text-lg font-bold tabular-nums text-gray-800">{avgMonthlyStr}</p>
                  </div>
                  <div className="rounded-lg bg-rose-50 px-3 py-2.5 text-center">
                    <p className="text-[10px] font-bold uppercase tracking-wide text-rose-400">
                      Quá hạn hiện tại
                    </p>
                    <p className="mt-1 text-lg font-bold tabular-nums text-rose-600">
                      {overdueInfo != null ? `${overdueInfo.last.toFixed(1)}%` : "—"}
                    </p>
                  </div>
                </div>
              </div>
            </div>
          </div>

        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
