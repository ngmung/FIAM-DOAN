import { AreaChart, Area, ResponsiveContainer } from "recharts"
import { ArrowUp, ArrowDown } from "lucide-react"
import { cn } from "@/lib/utils"

type KPICardProps = {
  icon: React.ComponentType<{ className?: string }>
  iconColor: "emerald" | "violet" | "amber" | "rose" | "sky"
  label: string
  value: string
  trendValue: number
  trendLabel?: string
  trendMode?: "percent" | "count_delta" | "ppt"
  countDelta?: number
  trendSubtext?: string
  sparklineData: number[]
  positiveIsGood?: boolean
}

const colorMap = {
  emerald: {
    iconBg: "bg-emerald-500",
    accentBar: "bg-emerald-500",
    stroke: "#10b981",
    stopColor: "#10b981",
    gradId: "kpi-emerald",
  },
  violet: {
    iconBg: "bg-violet-500",
    accentBar: "bg-violet-500",
    stroke: "#8b5cf6",
    stopColor: "#8b5cf6",
    gradId: "kpi-violet",
  },
  amber: {
    iconBg: "bg-amber-500",
    accentBar: "bg-amber-500",
    stroke: "#f59e0b",
    stopColor: "#f59e0b",
    gradId: "kpi-amber",
  },
  rose: {
    iconBg: "bg-rose-500",
    accentBar: "bg-rose-500",
    stroke: "#f43f5e",
    stopColor: "#f43f5e",
    gradId: "kpi-rose",
  },
  sky: {
    iconBg: "bg-sky-500",
    accentBar: "bg-sky-500",
    stroke: "#0ea5e9",
    stopColor: "#0ea5e9",
    gradId: "kpi-sky",
  },
}

export default function KPICard({
  icon: Icon,
  iconColor,
  label,
  value,
  trendValue,
  trendLabel = "so với tháng trước",
  trendMode = "percent",
  countDelta = 0,
  trendSubtext,
  sparklineData,
  positiveIsGood = true,
}: KPICardProps) {
  const colors = colorMap[iconColor]

  const trendNumericUp =
    trendMode === "count_delta"
      ? countDelta > 0
      : trendMode === "ppt"
        ? trendValue > 0
        : trendValue >= 0

  const trendFavorable = positiveIsGood ? trendNumericUp : !trendNumericUp

  const TrendIcon =
    trendMode === "count_delta"
      ? countDelta >= 0 ? ArrowUp : ArrowDown
      : trendValue >= 0 ? ArrowUp : ArrowDown

  const trendText =
    trendMode === "count_delta"
      ? `${countDelta > 0 ? "+" : ""}${countDelta} KH`
      : trendMode === "ppt"
        ? `${Math.abs(trendValue).toFixed(1)} đ.%`
        : `${Math.abs(trendValue).toFixed(1)}%`

  const chartData = sparklineData.map((v, i) => ({ i, v }))

  return (
    <div className="group relative bg-white rounded-2xl border border-gray-100 shadow-sm hover:shadow-xl hover:-translate-y-1 transition-all duration-200 overflow-hidden">
      {/* Accent top bar */}
      <div className={cn("absolute top-0 inset-x-0 h-0.5", colors.accentBar)} />

      <div className="pt-4 pb-3 px-4 sm:px-5">
        {/* Header row */}
        <div className="flex items-start justify-between mb-4">
          <div className={cn("w-10 h-10 rounded-xl flex items-center justify-center shadow-sm shrink-0", colors.iconBg)}>
            <Icon className="w-5 h-5 text-white" />
          </div>
          <span className="text-[10px] font-bold uppercase tracking-widest text-gray-400 text-right max-w-[130px] leading-tight mt-0.5">
            {label}
          </span>
        </div>

        {/* Value */}
        <div className="text-[27px] font-extrabold text-gray-900 tracking-tight leading-none mb-2.5">
          {value}
        </div>

        {/* Trend */}
        {trendSubtext ? (
          <p className="text-[11px] text-gray-500 mb-3 leading-snug line-clamp-2">{trendSubtext}</p>
        ) : (
          <div className="flex items-center gap-1.5 mb-3 flex-wrap">
            <span
              className={cn(
                "inline-flex items-center gap-0.5 text-[11px] font-bold px-1.5 py-0.5 rounded-md",
                trendFavorable
                  ? "text-emerald-700 bg-emerald-50"
                  : "text-rose-700 bg-rose-50"
              )}
            >
              <TrendIcon className="w-3 h-3" />
              {trendText}
            </span>
            <span className="text-[11px] text-gray-400 leading-tight">{trendLabel}</span>
          </div>
        )}

        {/* Sparkline */}
        <div className="h-10 -mx-1">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={chartData} margin={{ top: 0, right: 0, left: 0, bottom: 0 }}>
              <defs>
                <linearGradient id={colors.gradId} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={colors.stopColor} stopOpacity={0.25} />
                  <stop offset="95%" stopColor={colors.stopColor} stopOpacity={0} />
                </linearGradient>
              </defs>
              <Area
                type="monotone"
                dataKey="v"
                stroke={colors.stroke}
                strokeWidth={2}
                fill={`url(#${colors.gradId})`}
                dot={false}
                isAnimationActive={false}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  )
}
