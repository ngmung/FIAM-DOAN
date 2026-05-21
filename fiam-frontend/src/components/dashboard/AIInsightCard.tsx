import { TriangleAlert, TrendingUp, Info, ArrowRight, Zap, CheckCircle2 } from "lucide-react"
import { useMemo } from "react"
import { Link } from "react-router-dom"
import { cn } from "@/lib/utils"
import type { TopRiskCustomer, RevenueForecastData, AIInsight } from "@/types/dashboard"

// ─── Types ───────────────────────────────────────────────────────────────────

type Severity = "high" | "medium" | "low"

type InsightRow = {
  id: string
  severity: Severity
  text: string
}

type Props = {
  topRisk?: TopRiskCustomer[]
  forecast?: RevenueForecastData
  insight?: AIInsight
}

// ─── Helpers ─────────────────────────────────────────────────────────────────

function fmtB(v: number): string {
  if (v >= 1_000_000_000) return `${(v / 1_000_000_000).toFixed(1)} tỷ`
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(0)} tr`
  return v.toLocaleString("vi-VN")
}

const severityMeta: Record<Severity, {
  icon: React.ComponentType<{ className?: string }>
  iconCls: string
  cardCls: string
  labelCls: string
  label: string
}> = {
  high: {
    icon: TriangleAlert,
    iconCls: "text-rose-500",
    cardCls: "bg-rose-50/70 border-rose-100",
    labelCls: "text-rose-600 bg-rose-100/80",
    label: "Ưu tiên cao",
  },
  medium: {
    icon: Info,
    iconCls: "text-amber-500",
    cardCls: "bg-amber-50/60 border-amber-100",
    labelCls: "text-amber-600 bg-amber-100/80",
    label: "Cần theo dõi",
  },
  low: {
    icon: TrendingUp,
    iconCls: "text-emerald-500",
    cardCls: "bg-emerald-50/60 border-emerald-100",
    labelCls: "text-emerald-600 bg-emerald-100/80",
    label: "Tích cực",
  },
}

// ─── Rule engine ─────────────────────────────────────────────────────────────

function buildInsights(
  topRisk: TopRiskCustomer[] | undefined,
  forecast: RevenueForecastData | undefined,
  insight: AIInsight | undefined,
): InsightRow[] {
  const rows: InsightRow[] = []

  // 1. Count of very-high-risk customers (score ≥ 80)
  if (topRisk && topRisk.length > 0) {
    const critical = topRisk.filter((c) => c.risk_score >= 80)
    if (critical.length >= 3) {
      rows.push({
        id: "risk-count",
        severity: "high",
        text: `${critical.length} khách hàng có điểm rủi ro ≥ 80/100 — cần ưu tiên xử lý ngay`,
      })
    } else if (critical.length >= 1) {
      rows.push({
        id: "risk-count",
        severity: "medium",
        text: `${critical.length} khách hàng có điểm rủi ro ≥ 80/100 đang cần theo dõi`,
      })
    }
  }

  // 2. Top #1 customer detail (name + score + debt)
  if (topRisk && topRisk[0] && !topRisk[0].data_quality_warning && topRisk[0].total_debt > 0) {
    const top1 = topRisk[0]
    rows.push({
      id: "top-customer",
      severity: top1.risk_score >= 80 ? "high" : "medium",
      text: `${top1.name} — điểm rủi ro ${top1.risk_score}/100, dư nợ khách hàng ${fmtB(top1.total_debt)}`,
    })
  }

  // 3. Forecast trend — only when backend confirms can_compare AND provides comparison_period_label
  if (
    forecast?.delta_pct != null &&
    forecast.delta_pct !== 0 &&
    forecast.can_compare === true &&
    forecast.comparison_period_label
  ) {
    const period = forecast.comparison_period_label
    if (forecast.delta_pct < 0) {
      rows.push({
        id: "forecast-trend",
        severity: "medium",
        text: `Ước tính doanh thu tháng tới giảm ${Math.abs(forecast.delta_pct).toFixed(1)}% ${period}`,
      })
    } else {
      rows.push({
        id: "forecast-trend",
        severity: "low",
        text: `Ước tính doanh thu tháng tới tăng ${forecast.delta_pct.toFixed(1)}% ${period}`,
      })
    }
  } else if (forecast?.total_billion != null) {
    rows.push({
      id: "forecast-trend",
      severity: "low",
      text: `Ước tính doanh thu tháng tới: ~${forecast.total_billion.toFixed(2)} tỷ (dữ liệu lịch sử)`,
    })
  }

  // 4. First AI detection bullet (if slots remain)
  if (rows.length < 4 && insight?.detection_bullets && insight.detection_bullets.length > 0) {
    const sev: Severity =
      insight.severity === "Cao" ? "high" : insight.severity === "Trung bình" ? "medium" : "low"
    rows.push({ id: "ai-detect", severity: sev, text: insight.detection_bullets[0] })
  }

  // 5. Forecast confidence below threshold (fill last slot if needed)
  if (rows.length < 4 && forecast?.confidence != null && forecast.confidence < 70) {
    rows.push({
      id: "forecast-confidence",
      severity: "medium",
      text: `Độ tin cậy dự báo ở mức ${forecast.confidence.toFixed(0)}% — cần thêm dữ liệu để tăng độ chính xác`,
    })
  }

  // 6. AI insight title as last-resort fill (avoid empty card when data is minimal)
  if (rows.length < 2 && insight?.title) {
    const sev: Severity =
      insight.severity === "Cao" ? "high" : insight.severity === "Trung bình" ? "medium" : "low"
    rows.push({ id: "ai-title", severity: sev, text: insight.title })
  }

  return rows.slice(0, 4)
}

// ─── Component ───────────────────────────────────────────────────────────────

export default function AIInsightCard({ topRisk, forecast, insight }: Props) {
  const rows = useMemo(
    () => buildInsights(topRisk, forecast, insight),
    [topRisk, forecast, insight],
  )

  const highCount = rows.filter((r) => r.severity === "high").length

  return (
    <div className="bg-white rounded-2xl border border-gray-100 shadow-sm overflow-hidden h-full flex flex-col">
      {/* Dark header */}
      <div className="relative overflow-hidden bg-gradient-to-br from-slate-900 via-violet-950 to-indigo-950 px-4 py-3.5">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,rgba(139,92,246,0.25),transparent_65%)]" />
        <div className="relative flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-violet-500 to-indigo-600 flex items-center justify-center shadow-md shrink-0">
              <Zap className="w-3.5 h-3.5 text-white" />
            </div>
            <div>
              <h3 className="text-[13px] font-bold text-white leading-tight">
                Ưu tiên AI hôm nay
              </h3>
              <p className="text-[10px] text-slate-400 leading-snug">
                Tín hiệu từ dữ liệu thực
              </p>
            </div>
          </div>
          {highCount > 0 && (
            <span className="inline-flex items-center gap-1 rounded-full bg-rose-500/20 border border-rose-400/30 px-2 py-0.5 text-[10px] font-bold text-rose-300 shrink-0">
              <span className="h-1.5 w-1.5 rounded-full bg-rose-400 animate-pulse" />
              {highCount} cao
            </span>
          )}
        </div>
      </div>

      {/* Insight rows */}
      <div className="flex-1 p-4 flex flex-col gap-2">
        {rows.length === 0 ? (
          <div className="flex-1 flex flex-col items-center justify-center gap-2 py-6">
            <CheckCircle2 className="w-8 h-8 text-gray-200" />
            <p className="text-sm text-gray-400 text-center leading-relaxed px-2">
              Chưa đủ dữ liệu để tạo insight nổi bật
            </p>
          </div>
        ) : (
          rows.map((row) => {
            const meta = severityMeta[row.severity]
            const Icon = meta.icon
            return (
              <div
                key={row.id}
                className={cn(
                  "flex items-start gap-2.5 p-2.5 rounded-xl border",
                  meta.cardCls
                )}
              >
                <Icon className={cn("w-3.5 h-3.5 shrink-0 mt-0.5", meta.iconCls)} />
                <div className="flex-1 min-w-0">
                  <p className="text-[11px] text-gray-700 leading-relaxed">{row.text}</p>
                </div>
                <span
                  className={cn(
                    "text-[9px] font-bold px-1.5 py-0.5 rounded-full shrink-0 whitespace-nowrap",
                    meta.labelCls
                  )}
                >
                  {meta.label}
                </span>
              </div>
            )
          })
        )}
      </div>

      {/* Footer link */}
      <div className="px-4 pb-4">
        <Link
          to="/admin/actions/suggestions"
          className="inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-600 hover:text-indigo-700 transition-colors"
        >
          Xem tất cả phân tích <ArrowRight className="w-3 h-3" />
        </Link>
      </div>
    </div>
  )
}
