import { AreaChart, Area, ResponsiveContainer } from "recharts"
import { cn } from "@/lib/utils"

type KPICardProps = {
  icon: React.ComponentType<{ className?: string }>
  iconColor: "emerald" | "violet" | "amber" | "rose" | "sky"
  label: string
  value: string
  /** Semantic context shown below the value — AI insight, data source, risk interpretation. Never delta/comparison. */
  trendSubtext?: string
  sparklineData: number[]
}

const colorMap = {
  emerald: {
    iconGradient: "from-emerald-500 to-teal-600",
    accentBar: "from-emerald-400 to-teal-500",
    stroke: "#10b981",
    stopColor: "#10b981",
    gradId: "kpi-emerald",
    ringColor: "group-hover:ring-emerald-200",
  },
  violet: {
    iconGradient: "from-violet-500 to-indigo-600",
    accentBar: "from-violet-400 to-indigo-500",
    stroke: "#8b5cf6",
    stopColor: "#8b5cf6",
    gradId: "kpi-violet",
    ringColor: "group-hover:ring-violet-200",
  },
  amber: {
    iconGradient: "from-amber-500 to-orange-600",
    accentBar: "from-amber-400 to-orange-500",
    stroke: "#f59e0b",
    stopColor: "#f59e0b",
    gradId: "kpi-amber",
    ringColor: "group-hover:ring-amber-200",
  },
  rose: {
    iconGradient: "from-rose-500 to-pink-600",
    accentBar: "from-rose-400 to-pink-500",
    stroke: "#f43f5e",
    stopColor: "#f43f5e",
    gradId: "kpi-rose",
    ringColor: "group-hover:ring-rose-200",
  },
  sky: {
    iconGradient: "from-sky-500 to-blue-600",
    accentBar: "from-sky-400 to-blue-500",
    stroke: "#0ea5e9",
    stopColor: "#0ea5e9",
    gradId: "kpi-sky",
    ringColor: "group-hover:ring-sky-200",
  },
}

export default function KPICard({
  icon: Icon,
  iconColor,
  label,
  value,
  trendSubtext,
  sparklineData,
}: KPICardProps) {
  const colors = colorMap[iconColor]
  const chartData = sparklineData.map((v, i) => ({ i, v }))

  return (
    <div
      className={cn(
        "group relative bg-white rounded-2xl border border-gray-100 shadow-sm overflow-hidden",
        "hover:shadow-lg hover:-translate-y-0.5 transition-all duration-200",
        "ring-1 ring-transparent",
        colors.ringColor
      )}
    >
      {/* Gradient accent bar */}
      <div className={cn("absolute top-0 inset-x-0 h-0.5 bg-gradient-to-r", colors.accentBar)} />

      {/* Subtle gradient background glow */}
      <div
        className="absolute top-0 right-0 w-24 h-24 opacity-0 group-hover:opacity-100 transition-opacity duration-300 pointer-events-none rounded-full blur-2xl"
        style={{ background: `${colors.stopColor}18`, transform: "translate(30%, -30%)" }}
      />

      <div className="pt-4 pb-3 px-4 sm:px-5 relative z-10">
        {/* Header row */}
        <div className="flex items-start justify-between mb-4">
          <div
            className={cn(
              "w-10 h-10 rounded-xl flex items-center justify-center shadow-md shrink-0",
              "bg-gradient-to-br",
              colors.iconGradient
            )}
          >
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

        {/* Semantic context text */}
        <p className="text-[11px] text-gray-400 mb-3 leading-snug line-clamp-2">
          {trendSubtext ?? "Tổng hợp từ dữ liệu cập nhật gần nhất"}
        </p>

        {/* Sparkline */}
        <div className="h-10 -mx-1">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={chartData} margin={{ top: 0, right: 0, left: 0, bottom: 0 }}>
              <defs>
                <linearGradient id={colors.gradId} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={colors.stopColor} stopOpacity={0.3} />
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
