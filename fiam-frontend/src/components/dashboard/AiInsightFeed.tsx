import { AlertTriangle, ArrowUpRight, TrendingUp } from "lucide-react"
import { useMemo } from "react"
import { Link } from "react-router-dom"
import { useAIInsight, useTopRisk } from "@/hooks/useDashboard"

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

const statusStyle: Record<HealthStatus, { badge: string; dot: string }> = {
  CRITICAL: {
    badge: "border-rose-400/40 bg-rose-400/15 text-rose-300",
    dot: "bg-rose-400",
  },
  "AT RISK": {
    badge: "border-amber-400/40 bg-amber-400/15 text-amber-300",
    dot: "bg-amber-400",
  },
  STABLE: {
    badge: "border-emerald-400/40 bg-emerald-400/15 text-emerald-300",
    dot: "bg-emerald-400",
  },
}

export default function AiInsightFeed() {
  const { data: top } = useTopRisk(8)
  const { data: insight } = useAIInsight()

  const { title, subtitle, topImpact, highCount, topName, status } = useMemo(() => {
    const high = top?.filter((c) => c.risk_score >= 80).length ?? 0
    const totalDebt = top?.slice(0, 5).reduce((s, c) => s + (c.total_debt ?? 0), 0) ?? 0
    const topCustomer = top?.[0]

    const title =
      high >= 3
        ? `${high} khách hàng rủi ro cao — cần xử lý ngay`
        : high >= 1
          ? `${high} khách hàng cần ưu tiên thu hồi`
          : insight?.title ?? "Danh mục công nợ đang được theo dõi"

    const subtitle =
      high >= 1
        ? `Tổng dư nợ top 5 khách hàng rủi ro nhất`
        : insight?.main_message ?? "Không có tín hiệu rủi ro bất thường trong kỳ hiện tại."

    return {
      title,
      subtitle,
      topImpact: totalDebt > 0 ? fmtB(totalDebt) : null,
      highCount: high,
      topName: topCustomer?.name ?? null,
      status: getStatus(high),
    }
  }, [top, insight])

  const st = statusStyle[status]

  return (
    <div className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-slate-900 via-slate-800 to-blue-950 shadow-lg">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top_right,rgba(139,92,246,0.12),transparent_60%)]" />

      <div className="relative flex flex-col gap-4 p-5 sm:p-6 lg:flex-row lg:items-center">
        {/* Left — signal */}
        <div className="flex-1 min-w-0">
          <div className="mb-3 flex items-center gap-2 flex-wrap">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[10px] font-black uppercase tracking-[0.12em] ${st.badge}`}
            >
              <span className={`h-1.5 w-1.5 rounded-full ${st.dot}`} />
              {status}
            </span>
            <span className="text-[10px] font-semibold text-slate-500 uppercase tracking-wider">
              Business Health Signal
            </span>
          </div>

          <h2 className="mb-1.5 text-lg font-black leading-tight tracking-tight text-white sm:text-xl">
            {title}
          </h2>

          <p className="text-sm text-slate-400 mb-4 leading-snug">{subtitle}</p>

          {/* Key metrics row */}
          <div className="mb-5 flex flex-wrap items-center gap-4">
            {topImpact && (
              <div className="flex items-baseline gap-1.5">
                <span className="text-[11px] text-slate-500">Dư nợ top 5</span>
                <span className="text-base font-bold text-white tabular-nums">{topImpact}</span>
              </div>
            )}
            {highCount > 0 && (
              <div className="flex items-baseline gap-1.5">
                <span className="text-[11px] text-slate-500">KH rủi ro cao</span>
                <span className="text-base font-bold text-rose-300 tabular-nums">{highCount}</span>
              </div>
            )}
            {topName && (
              <div className="flex items-baseline gap-1.5">
                <span className="text-[11px] text-slate-500">Focus</span>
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
              Action Center
              <ArrowUpRight className="h-3.5 w-3.5" />
            </Link>
            <Link
              to="/admin/risk-customers"
              className="inline-flex items-center gap-1.5 rounded-xl border border-white/20 bg-white/8 px-3.5 py-1.5 text-sm font-semibold text-white/90 transition-colors hover:bg-white/15"
            >
              <TrendingUp className="h-3.5 w-3.5" />
              Phân tích rủi ro
            </Link>
          </div>
        </div>

        {/* Right — compact stat panel */}
        {top && top.length > 0 && (
          <div className="hidden lg:flex shrink-0 flex-col gap-2 w-48">
            {top.slice(0, 3).map((c, i) => (
              <div
                key={c.customer_id}
                className="flex items-center gap-2 rounded-xl border border-white/10 bg-white/6 px-3 py-2"
              >
                <span
                  className={`text-[10px] font-black w-4 text-center ${
                    i === 0 ? "text-rose-400" : i === 1 ? "text-amber-400" : "text-slate-400"
                  }`}
                >
                  {i + 1}
                </span>
                <div className="min-w-0 flex-1">
                  <p className="text-[11px] font-semibold text-white truncate">{c.name}</p>
                  <p className="text-[10px] text-slate-400 tabular-nums">
                    {fmtB(c.total_debt)} · R{c.risk_score}
                  </p>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
