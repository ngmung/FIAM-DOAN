import { ArrowUpRight, TrendingUp, Activity, AlertTriangle } from "lucide-react"
import { useMemo } from "react"
import { Link } from "react-router-dom"
import { useAIInsight, useTopRisk, useRevenueForecast } from "@/hooks/useDashboard"
import { cn } from "@/lib/utils"

function fmtB(v: number) {
  if (v >= 1e9) return `${(v / 1e9).toFixed(1)} tỷ`
  if (v >= 1e6) return `${(v / 1e6).toFixed(0)} tr`
  return v.toLocaleString("vi-VN")
}

type HealthStatus = "CRITICAL" | "AT RISK" | "STABLE"

function getStatus(high: number): HealthStatus {
  if (high >= 3) return "CRITICAL"
  if (high >= 1) return "AT RISK"
  return "STABLE"
}

const statusStyle: Record<HealthStatus, { badge: string; dot: string; label: string }> = {
  CRITICAL: {
    badge: "border-rose-400/40 bg-rose-400/15 text-rose-300",
    dot: "bg-rose-400",
    label: "RỦI RO NGHIÊM TRỌNG",
  },
  "AT RISK": {
    badge: "border-amber-400/40 bg-amber-400/15 text-amber-300",
    dot: "bg-amber-400",
    label: "CÓ RỦI RO",
  },
  STABLE: {
    badge: "border-emerald-400/40 bg-emerald-400/15 text-emerald-300",
    dot: "bg-emerald-400",
    label: "ỔN ĐỊNH",
  },
}

type Props = {
  compact?: boolean
}

export default function AiInsightFeed({ compact = false }: Props) {
  const { data: top } = useTopRisk(8)
  const { data: insight } = useAIInsight()
  const { data: forecast } = useRevenueForecast()

  const { title, compactTitle, subtitle, revenueAtRisk, highCount, topName, status } =
    useMemo(() => {
      const high = top?.filter((c) => c.risk_score >= 80).length ?? 0
      const totalRiskDebt =
        top?.slice(0, 5).reduce((s, c) => s + (c.data_quality_warning ? 0 : (c.total_debt ?? 0)), 0) ?? 0
      const topCustomer = top?.[0]

      const title =
        high >= 3
          ? `${high} khách hàng rủi ro cao — cần ưu tiên xử lý dư nợ`
          : high >= 1
            ? `${high} khách hàng cần ưu tiên phân tích rủi ro`
            : insight?.title ?? "Danh mục khách hàng đang được giám sát"

      const subtitle =
        high >= 1
          ? `Top 5 khách hàng rủi ro cao — dư nợ cần ưu tiên theo dõi`
          : insight?.main_message ?? "Không có tín hiệu rủi ro bất thường trong kỳ hiện tại."

      // Neutral placeholder shown in compact mode when data is not yet loaded
      const compactTitle = !top
        ? "Đang tổng hợp tín hiệu rủi ro từ dữ liệu hiện có"
        : title

      return {
        title,
        compactTitle,
        subtitle,
        revenueAtRisk: totalRiskDebt > 0 ? fmtB(totalRiskDebt) : null,
        highCount: high,
        topName: topCustomer?.name ?? null,
        status: getStatus(high),
      }
    }, [top, insight])

  const st = statusStyle[status]

  // ── Compact mode ────────────────────────────────────────────────────────────
  if (compact) {
    return (
      <div className="relative overflow-hidden rounded-xl bg-gradient-to-r from-slate-900 via-slate-800 to-indigo-950 px-4 py-3">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,rgba(139,92,246,0.12),transparent_60%)]" />
        <div className="relative flex flex-wrap items-center gap-x-3 gap-y-2">
          {/* Status badge */}
          <span
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10px] font-black uppercase tracking-[0.12em] shrink-0",
              st.badge
            )}
          >
            <span className={cn("h-1.5 w-1.5 rounded-full animate-pulse", st.dot)} />
            {st.label}
          </span>

          {/* Main insight sentence */}
          <p className="text-sm font-medium text-white/85 flex-1 min-w-[160px] leading-snug">
            {compactTitle}
          </p>

          {/* Inline metrics — only rendered when real data is available */}
          <div className="flex items-center gap-3 shrink-0">
            {highCount > 0 && (
              <span className="text-[11px] font-bold text-amber-300 tabular-nums whitespace-nowrap">
                {highCount} KH rủi ro cao
              </span>
            )}
            {revenueAtRisk && (
              <span className="text-[11px] font-bold text-rose-300 tabular-nums whitespace-nowrap">
                {revenueAtRisk} có rủi ro
              </span>
            )}
            {forecast?.total_billion != null && (
              <span className="text-[11px] font-bold text-emerald-300 tabular-nums whitespace-nowrap">
                {forecast.total_billion.toFixed(1)} tỷ ước tính
              </span>
            )}
          </div>
        </div>
      </div>
    )
  }

  // ── Default mode (unchanged) ─────────────────────────────────────────────────
  return (
    <div className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-slate-900 via-slate-800 to-indigo-950 shadow-lg">
      {/* Decorative glows */}
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,rgba(139,92,246,0.15),transparent_55%)]" />
      <div className="pointer-events-none absolute bottom-0 left-0 h-32 w-32 rounded-full bg-indigo-600/10 blur-3xl" />

      <div className="relative flex flex-col gap-4 p-5 sm:p-6 lg:flex-row lg:items-center">
        {/* Left — signal */}
        <div className="flex-1 min-w-0">
          <div className="mb-3 flex flex-wrap items-center gap-2">
            <span
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10px] font-black uppercase tracking-[0.12em]",
                st.badge
              )}
            >
              <span className={cn("h-1.5 w-1.5 rounded-full animate-pulse", st.dot)} />
              {st.label}
            </span>
            <span className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider">
              Phân tích rủi ro · Dữ liệu cập nhật gần nhất
            </span>
          </div>

          <h2 className="mb-1.5 text-lg font-black leading-tight tracking-tight text-white sm:text-xl">
            {title}
          </h2>
          <p className="text-sm text-slate-400 mb-4 leading-snug">{subtitle}</p>

          {/* Key metrics */}
          <div className="mb-5 flex flex-wrap items-center gap-4">
            {revenueAtRisk && (
              <div className="flex items-baseline gap-1.5">
                <span className="text-[11px] text-slate-500">Dư nợ rủi ro cao</span>
                <span className="text-base font-bold text-rose-300 tabular-nums">
                  {revenueAtRisk}
                </span>
              </div>
            )}
            {highCount > 0 && (
              <div className="flex items-baseline gap-1.5">
                <span className="text-[11px] text-slate-500">KH rủi ro cao</span>
                <span className="text-base font-bold text-amber-300 tabular-nums">
                  {highCount}
                </span>
              </div>
            )}
            {forecast?.total_billion != null && (
              <div className="flex items-baseline gap-1.5">
                <span className="text-[11px] text-slate-500">Doanh thu dự báo</span>
                <span className="text-base font-bold text-emerald-300 tabular-nums">
                  {forecast.total_billion.toFixed(1)} tỷ
                </span>
              </div>
            )}
            {topName && (
              <div className="flex items-baseline gap-1.5">
                <span className="text-[11px] text-slate-500">Tiêu điểm</span>
                <span className="text-xs font-semibold text-slate-300 truncate max-w-[160px]">
                  {topName}
                </span>
              </div>
            )}
          </div>

          {/* CTAs */}
          <div className="flex flex-wrap gap-2">
            <Link
              to="/admin/actions/tasks"
              className="inline-flex items-center gap-1.5 rounded-xl bg-white px-3.5 py-1.5 text-sm font-bold text-slate-900 shadow-sm transition-colors hover:bg-white/90"
            >
              Trung tâm hành động
              <ArrowUpRight className="h-3.5 w-3.5" />
            </Link>
            <Link
              to="/admin/risk-customers"
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/20 bg-white/8 px-3.5 py-1.5 text-sm font-semibold text-white/90 transition-colors hover:bg-white/15"
            >
              <TrendingUp className="h-3.5 w-3.5" />
              Phân tích rủi ro
            </Link>
            <Link
              to="/admin/analytics/revenue"
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/20 bg-white/8 px-3.5 py-1.5 text-sm font-semibold text-white/90 transition-colors hover:bg-white/15"
            >
              <Activity className="h-3.5 w-3.5" />
              Dự phóng doanh thu
            </Link>
          </div>
        </div>

        {/* Right — top risk mini cards */}
        {top && top.length > 0 && (
          <div className="hidden lg:flex shrink-0 flex-col gap-2 w-52">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 mb-1 flex items-center gap-1.5">
              <AlertTriangle className="h-3 w-3" />
              Dư nợ cần ưu tiên
            </p>
            {top.slice(0, 3).map((c, i) => (
              <div
                key={c.customer_id}
                className="flex items-center gap-2.5 rounded-xl border border-white/10 bg-white/6 px-3 py-2 backdrop-blur-sm"
              >
                <span
                  className={cn(
                    "text-[10px] font-black w-4 text-center shrink-0",
                    i === 0 ? "text-rose-400" : i === 1 ? "text-amber-400" : "text-slate-400"
                  )}
                >
                  #{i + 1}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[11px] font-semibold text-white truncate">{c.name}</p>
                  <p className="text-[10px] text-slate-400 tabular-nums">
                    Rủi ro {c.risk_score}/100
                    {c.data_quality_warning
                      ? <span className="text-amber-400"> · Số liệu cần kiểm tra</span>
                      : ` · ${fmtB(c.total_debt)}`
                    }
                  </p>
                </div>
                <span
                  className={cn(
                    "text-[9px] font-bold px-1.5 py-0.5 rounded-full shrink-0",
                    c.risk_score >= 80
                      ? "bg-rose-500/20 text-rose-300"
                      : "bg-amber-500/20 text-amber-300"
                  )}
                >
                  {c.risk_score >= 80 ? "CAO" : "TB"}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
