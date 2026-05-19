import { Loader2, Activity, BarChart2, Sparkles } from "lucide-react"
import {
  Area,
  Line,
  ComposedChart,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  ReferenceLine,
} from "recharts"
import { useRevenueForecast } from "@/hooks/useDashboard"
import type { CashflowPoint } from "@/types/dashboard"
import { cn } from "@/lib/utils"

// ─── Types ───────────────────────────────────────────────────────────────────

type ChartRow = {
  name: string
  actual: number | null
  forecast: number | null
  upper: number | null
  lower: number | null
}

// ─── Helpers ─────────────────────────────────────────────────────────────────

function fmtMonthTick(v: string): string {
  const m = /^(\d{4})-(\d{2})/.exec(String(v))
  if (m) return `T${parseInt(m[2])}`
  if (String(v).startsWith("h-") || String(v).startsWith("f-")) return ""
  return String(v)
}

function fmtTooltipLabel(v: string): string {
  const full = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(v))
  if (full) return `Ngày ${parseInt(full[3])}/T${parseInt(full[2])}/${full[1]}`
  const ym = /^(\d{4})-(\d{2})/.exec(String(v))
  if (ym) return `Tháng ${parseInt(ym[2])}/${ym[1]}`
  return String(v)
}

function buildRows(historical: CashflowPoint[], points: CashflowPoint[]): ChartRow[] {
  const left: ChartRow[] = historical.map((h, i) => ({
    name: h.day?.trim() ? h.day : `h-${i}`,
    actual: h.value_billion,
    forecast: null,
    upper: null,
    lower: null,
  }))
  const right: ChartRow[] = points.map((p, i) => ({
    name: p.day?.trim() ? p.day : `f-${i}`,
    actual: null,
    forecast: p.value_billion,
    upper: p.upper_billion ?? null,
    lower: p.lower_billion ?? null,
  }))
  return [...left, ...right]
}

// ─── Sub-components ──────────────────────────────────────────────────────────

function ConfidenceBadge({ value }: { value: number | null }) {
  if (value == null) return null
  const cls =
    value >= 80
      ? "bg-emerald-100 text-emerald-700 border-emerald-200"
      : value >= 70
        ? "bg-amber-100 text-amber-700 border-amber-200"
        : "bg-rose-100 text-rose-700 border-rose-200"
  return (
    <span className={cn("text-[10px] font-semibold px-2 py-0.5 rounded-full border shrink-0", cls)}>
      Độ tin cậy dự báo: {value}%
    </span>
  )
}

// ─── Component ───────────────────────────────────────────────────────────────

type Props = {
  variant?: "card" | "embedded"
  chartHeightClass?: string
}

export default function RevenueForecastWidget({ variant = "card", chartHeightClass }: Props) {
  const { data, isLoading, isPending, isError, error } = useRevenueForecast()
  const isEmb = variant === "embedded"
  const hChart = chartHeightClass ?? (isEmb ? "h-44" : "h-52")
  const wrapCls = isEmb
    ? ""
    : "bg-white rounded-2xl border border-gray-100 shadow-sm p-5 h-full"

  if (isLoading || isPending) {
    return (
      <div className={wrapCls}>
        <div className={isEmb ? "mb-2" : "mb-4"}>
          <h3 className="text-sm font-semibold text-gray-900">Dự báo doanh thu</h3>
        </div>
        <div className={cn("flex items-center justify-center", hChart)}>
          <Loader2 className="w-5 h-5 text-violet-600 animate-spin" />
          <span className="ml-2 text-sm text-gray-500">AI đang dự báo...</span>
        </div>
      </div>
    )
  }

  if (isError) {
    console.error("[revenue-forecast] error", error)
    return (
      <div className={wrapCls}>
        <div className={isEmb ? "mb-2" : "mb-4"}>
          <h3 className="text-sm font-semibold text-gray-900">Dự báo doanh thu</h3>
        </div>
        <div className={cn("flex items-center justify-center text-sm text-rose-500", hChart)}>
          Không thể tải dữ liệu dự báo
        </div>
      </div>
    )
  }

  const points = data?.points ?? []
  const historical = data?.historical_points ?? []

  if (!data || points.length === 0) {
    return (
      <div className={wrapCls}>
        <div className={isEmb ? "mb-2" : "mb-4"}>
          <h3 className="text-sm font-semibold text-gray-900">Dự báo doanh thu</h3>
        </div>
        <div className={cn("flex flex-col items-center justify-center gap-2 text-center", hChart)}>
          <BarChart2 className="w-8 h-8 text-gray-200" />
          <p className="text-sm text-gray-400">
            {data?.summary ?? data?.message ?? "Chưa đủ dữ liệu doanh thu để dự báo"}
          </p>
        </div>
      </div>
    )
  }

  // ── Data prep ──────────────────────────────────────────────────────────────

  const maxHistorical = points.length > 0 ? Math.round(points.length * (7 / 3)) : historical.length
  const trimmedHistorical = historical.slice(-maxHistorical)
  const chartData = buildRows(trimmedHistorical, points)

  // The last historical point marks the actual→forecast boundary
  const transitionX =
    trimmedHistorical.length > 0 && trimmedHistorical[trimmedHistorical.length - 1].day?.trim()
      ? trimmedHistorical[trimmedHistorical.length - 1].day
      : null

  const totalBillion = data.projected_revenue_30d ?? data.total_billion ?? 0
  const confidence = data.confidence ?? null
  const displayMsg = data.summary ?? data.message ?? ""
  const histCount = trimmedHistorical.length

  const dataContext =
    data.period_type === "monthly_snapshot"
      ? "Dựa trên dữ liệu doanh thu 12 tháng"
      : histCount > 0
        ? `Dựa trên dữ liệu doanh thu ${histCount} tháng gần nhất`
        : "Dự báo từ dữ liệu lịch sử"

  // ── Render ─────────────────────────────────────────────────────────────────

  return (
    <div className={wrapCls}>
      {/* Header */}
      <div className={cn("flex items-start justify-between flex-wrap gap-2", isEmb ? "mb-2" : "mb-3")}>
        <div className="flex items-center gap-2.5">
          {!isEmb && (
            <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-violet-500 to-indigo-600 flex items-center justify-center shadow-sm shrink-0">
              <Activity className="w-4 h-4 text-white" />
            </div>
          )}
          <div>
            <h3 className={cn("font-semibold text-gray-900", isEmb ? "text-xs uppercase tracking-wide" : "text-sm")}>
              Dự báo doanh thu
            </h3>
            {!isEmb && (
              <p className="text-[11px] text-gray-400 mt-0.5">
                Dữ liệu thực tế · Dự báo AI · Phạm vi tin cậy
              </p>
            )}
          </div>
        </div>
        <ConfidenceBadge value={confidence} />
      </div>

      {/* KPI block */}
      {!isEmb ? (
        <div className="mb-3">
          <p className="text-[11px] font-semibold text-gray-400 mb-1 uppercase tracking-wide">
            Doanh thu dự báo tháng tới
          </p>
          <span className="text-3xl font-extrabold text-gray-900 tabular-nums leading-none">
            {totalBillion.toFixed(2)} tỷ
          </span>
          <p className="text-[10px] text-gray-400 mt-1.5">{dataContext}</p>
        </div>
      ) : (
        <div className="mb-2">
          <p className="text-[10px] text-gray-400 mb-0.5">Doanh thu dự kiến tháng tới</p>
          <span className="text-lg font-bold text-gray-900 tabular-nums">
            {totalBillion.toFixed(2)} tỷ
          </span>
        </div>
      )}

      {/* AI message */}
      {!isEmb && displayMsg && (
        <div className="mb-3 flex items-start gap-2 p-2.5 rounded-xl bg-violet-50/80 border border-violet-100">
          <Sparkles className="w-3.5 h-3.5 text-violet-500 shrink-0 mt-0.5" />
          <p className="text-[11px] text-violet-800 leading-relaxed line-clamp-2">{displayMsg}</p>
        </div>
      )}

      {/* Chart */}
      <div className={hChart}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={chartData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
            <defs>
              <linearGradient id="rfActualGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#6366f1" stopOpacity={0.2} />
                <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" vertical={false} />
            <XAxis
              dataKey="name"
              tickFormatter={fmtMonthTick}
              tick={{ fontSize: 9, fill: "#94a3b8" }}
              tickLine={false}
              axisLine={false}
              interval="preserveStartEnd"
            />
            <YAxis
              tick={{ fontSize: 9, fill: "#94a3b8" }}
              tickLine={false}
              axisLine={false}
              tickFormatter={(v: number) => `${v.toFixed(1)}`}
            />
            <Tooltip
              labelFormatter={(label) => fmtTooltipLabel(String(label))}
              formatter={(v, name) => {
                const labels: Record<string, string> = {
                  actual: "Thực tế",
                  forecast: "Dự báo AI",
                  upper: "Biên trên",
                  lower: "Biên dưới",
                }
                return [
                  typeof v === "number" ? `${v.toFixed(2)} tỷ` : String(v),
                  labels[String(name)] ?? String(name),
                ]
              }}
              contentStyle={{
                fontSize: 11,
                borderRadius: 10,
                border: "1px solid #e2e8f0",
                boxShadow: "0 4px 12px rgba(0,0,0,0.08)",
              }}
            />

            {/* Vertical marker separating actual from forecast */}
            {transitionX && (
              <ReferenceLine
                x={transitionX}
                stroke="#c4b5fd"
                strokeWidth={1.5}
                strokeDasharray="4 2"
                label={{
                  value: "→ Dự báo AI",
                  position: "insideTopRight",
                  fontSize: 9,
                  fill: "#7c3aed",
                  dx: 4,
                }}
              />
            )}

            <Area
              dataKey="actual"
              stroke="#6366f1"
              strokeWidth={2}
              fill="url(#rfActualGrad)"
              dot={false}
              name="actual"
              connectNulls={false}
              type="monotone"
            />
            <Line
              dataKey="forecast"
              stroke="#8b5cf6"
              strokeWidth={2}
              strokeDasharray="6 3"
              dot={false}
              name="forecast"
              connectNulls
              type="monotone"
            />
            <Line
              dataKey="upper"
              stroke="#c4b5fd"
              strokeWidth={1}
              strokeDasharray="3 2"
              dot={false}
              name="upper"
              connectNulls
              type="monotone"
            />
            <Line
              dataKey="lower"
              stroke="#c4b5fd"
              strokeWidth={1}
              strokeDasharray="3 2"
              dot={false}
              name="lower"
              connectNulls
              type="monotone"
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {/* Legend */}
      {!isEmb && (
        <div className="flex items-center gap-5 mt-3 flex-wrap">
          <span className="inline-flex items-center gap-1.5">
            <svg width="24" height="8" aria-hidden="true">
              <line x1="0" y1="4" x2="24" y2="4" stroke="#6366f1" strokeWidth="2" />
            </svg>
            <span className="text-[10px] text-gray-500">Thực tế</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <svg width="24" height="8" aria-hidden="true">
              <line x1="0" y1="4" x2="24" y2="4" stroke="#8b5cf6" strokeWidth="2" strokeDasharray="5 3" />
            </svg>
            <span className="text-[10px] text-gray-500">Dự báo AI</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <svg width="24" height="8" aria-hidden="true">
              <line x1="0" y1="4" x2="24" y2="4" stroke="#c4b5fd" strokeWidth="1.5" strokeDasharray="3 2" />
            </svg>
            <span className="text-[10px] text-gray-500">Phạm vi tin cậy</span>
          </span>
        </div>
      )}
    </div>
  )
}
