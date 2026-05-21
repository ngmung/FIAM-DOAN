import { Loader2, Activity, BarChart2, HelpCircle, ChevronDown, ChevronUp } from "lucide-react"
import { useState } from "react"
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
  if (m) return `T${parseInt(m[2])}/${m[1].slice(2)}`
  if (String(v).startsWith("h-") || String(v).startsWith("f-")) return ""
  return String(v)
}

function fmtTooltipLabel(v: string): string {
  const ym = /^(\d{4})-(\d{2})/.exec(String(v))
  if (ym) return `T${parseInt(ym[2])}/${ym[1]} (tháng ${parseInt(ym[2])}/${ym[1]})`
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

function forecastDayLabel(day: string): string {
  const m = /^(\d{4})-(\d{2})/.exec(day)
  if (m) return `T${parseInt(m[2])}/${m[1]}`
  return "tháng tiếp theo"
}

// ─── Sub-components ──────────────────────────────────────────────────────────

function StabilityBadge({ confidence }: { confidence: number | null }) {
  if (confidence == null) return null
  const label = confidence >= 85 ? "Cao" : confidence >= 70 ? "Trung bình" : "Thấp"
  const cls =
    confidence >= 85
      ? "bg-emerald-100 text-emerald-700 border-emerald-200"
      : confidence >= 70
        ? "bg-amber-100 text-amber-700 border-amber-200"
        : "bg-rose-100 text-rose-700 border-rose-200"
  return (
    <span className={cn("text-[10px] font-semibold px-2 py-0.5 rounded-full border shrink-0", cls)}>
      Ổn định xu hướng: {label} ({confidence}%)
    </span>
  )
}

function HelpTip({ text }: { text: string }) {
  return (
    <span className="group relative inline-flex items-center ml-1 align-middle">
      <HelpCircle className="w-3.5 h-3.5 text-gray-400 cursor-help hover:text-gray-600 transition-colors" />
      <span className="pointer-events-none absolute bottom-full left-1/2 -translate-x-1/2 mb-2 w-60 text-[10px] leading-relaxed bg-gray-800 text-white rounded-lg px-2.5 py-2 opacity-0 group-hover:opacity-100 transition-opacity z-30 shadow-lg whitespace-normal">
        {text}
      </span>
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
  const [showBasis, setShowBasis] = useState(true)
  const isEmb = variant === "embedded"
  const hChart = chartHeightClass ?? (isEmb ? "h-44" : "h-52")
  const wrapCls = isEmb
    ? ""
    : "bg-white rounded-2xl border border-gray-100 shadow-sm p-5 h-full"

  if (isLoading || isPending) {
    return (
      <div className={wrapCls}>
        <div className={isEmb ? "mb-2" : "mb-4"}>
          <h3 className="text-sm font-semibold text-gray-900">Dự phóng doanh thu</h3>
        </div>
        <div className={cn("flex items-center justify-center", hChart)}>
          <Loader2 className="w-5 h-5 text-slate-400 animate-spin" />
          <span className="ml-2 text-sm text-gray-500">Đang tải dữ liệu...</span>
        </div>
      </div>
    )
  }

  if (isError) {
    console.error("[revenue-forecast] error", error)
    return (
      <div className={wrapCls}>
        <div className={isEmb ? "mb-2" : "mb-4"}>
          <h3 className="text-sm font-semibold text-gray-900">Dự phóng doanh thu</h3>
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
          <h3 className="text-sm font-semibold text-gray-900">Dự phóng doanh thu</h3>
        </div>
        <div className={cn("flex flex-col items-center justify-center gap-2 text-center", hChart)}>
          <BarChart2 className="w-8 h-8 text-gray-200" />
          <p className="text-sm text-gray-400">
            {data?.summary ?? data?.message ?? "Chưa đủ dữ liệu doanh thu để ước tính"}
          </p>
        </div>
      </div>
    )
  }

  // ── Data prep ──────────────────────────────────────────────────────────────

  // Show up to 12 historical months for meaningful trend context
  const trimmedHistorical = historical.slice(-12)
  const chartData = buildRows(trimmedHistorical, points)

  // Last historical point marks the actual→estimate boundary
  const transitionX =
    trimmedHistorical.length > 0 && trimmedHistorical[trimmedHistorical.length - 1].day?.trim()
      ? trimmedHistorical[trimmedHistorical.length - 1].day
      : null

  const totalBillion = data.projected_revenue_30d ?? data.total_billion ?? 0
  const confidence = data.confidence ?? null
  const deltaPct = data.delta_pct ?? null

  // Uncertainty range from the single forecast point
  const forecastPt = points[0]
  const upperBillion = forecastPt?.upper_billion ?? null
  const lowerBillion = forecastPt?.lower_billion ?? null
  const forecastMonth = forecastPt?.day ? forecastDayLabel(forecastPt.day) : "tháng tiếp theo"

  const dataContext =
    trimmedHistorical.length > 0
      ? `Dựa trên ${trimmedHistorical.length} tháng dữ liệu lịch sử`
      : "Dự phóng từ dữ liệu lịch sử"

  // ── Render ─────────────────────────────────────────────────────────────────

  return (
    <div className={wrapCls}>
      {/* ── Header ── */}
      <div className={cn("flex items-start justify-between flex-wrap gap-2", isEmb ? "mb-2" : "mb-3")}>
        <div className="flex items-center gap-2.5">
          {!isEmb && (
            <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-slate-500 to-slate-700 flex items-center justify-center shadow-sm shrink-0">
              <Activity className="w-4 h-4 text-white" />
            </div>
          )}
          <div>
            <div className="flex items-center">
              <h3 className={cn("font-semibold text-gray-900", isEmb ? "text-xs uppercase tracking-wide" : "text-sm")}>
                Dự phóng doanh thu ngắn hạn
              </h3>
              {!isEmb && (
                <HelpTip text="Ước tính bằng trung bình động (rolling average) + xu hướng doanh thu lịch sử. Kết quả phản ánh xu hướng nội bộ, không phải cam kết chính xác." />
              )}
            </div>
            {!isEmb && (
              <p className="text-[11px] text-gray-400 mt-0.5">
                Ước tính từ dữ liệu lịch sử · Phạm vi không chắc chắn
              </p>
            )}
          </div>
        </div>
        <StabilityBadge confidence={confidence} />
      </div>

      {/* ── KPI block ── */}
      {!isEmb ? (
        <div className="mb-3">
          <p className="text-[11px] font-semibold text-gray-400 mb-1 uppercase tracking-wide">
            Ước tính {forecastMonth}
          </p>
          <div className="flex items-baseline gap-2.5 flex-wrap">
            <span className="text-3xl font-extrabold text-gray-900 tabular-nums leading-none">
              {totalBillion.toFixed(2)} tỷ
            </span>
            {deltaPct !== null && deltaPct !== 0 && (
              <span className={cn("text-[11px] font-medium", deltaPct > 0 ? "text-emerald-600" : "text-rose-500")}>
                {deltaPct > 0 ? "+" : ""}{deltaPct.toFixed(1)}% so với kỳ trước
              </span>
            )}
          </div>

          {/* Uncertainty range block */}
          {lowerBillion != null && upperBillion != null && (
            <div className="mt-2 inline-flex flex-col gap-0.5 px-2.5 py-1.5 rounded-lg bg-slate-50 border border-slate-100">
              <p className="text-[10px] text-slate-500 font-medium leading-none">Khoảng ước tính</p>
              <p className="text-[12px] font-semibold text-slate-700 tabular-nums">
                {lowerBillion.toFixed(1)} – {upperBillion.toFixed(1)} tỷ
                <span className="ml-1.5 text-[10px] font-normal text-slate-400">
                  (trung tâm: {totalBillion.toFixed(2)} tỷ)
                </span>
              </p>
            </div>
          )}

          <p className="text-[10px] text-gray-400 mt-1.5">{dataContext}</p>
        </div>
      ) : (
        <div className="mb-2">
          <p className="text-[10px] text-gray-400 mb-0.5">Ước tính {forecastMonth}</p>
          <span className="text-lg font-bold text-gray-900 tabular-nums">
            {totalBillion.toFixed(2)} tỷ
          </span>
          {lowerBillion != null && upperBillion != null && (
            <span className="ml-2 text-[10px] text-slate-500">
              ({lowerBillion.toFixed(1)} – {upperBillion.toFixed(1)} tỷ)
            </span>
          )}
        </div>
      )}

      {/* ── Forecast basis — collapsible ── */}
      {!isEmb && data?.basis_details && (
        <div className="mb-3 rounded-xl border border-slate-100 bg-slate-50/60 text-[11px]">
          <button
            onClick={() => setShowBasis((v) => !v)}
            className="w-full flex items-center justify-between px-3 py-2 text-slate-600 font-medium hover:bg-slate-100/60 rounded-xl transition-colors"
          >
            <span>Cơ sở ước tính</span>
            {showBasis
              ? <ChevronUp className="w-3.5 h-3.5 text-slate-400" />
              : <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
            }
          </button>
          {showBasis && (
            <div className="px-3 pb-3 space-y-1 text-slate-600 leading-relaxed">
              {data.basis_details.data_range && (
                <p>• Dữ liệu sử dụng: {data.basis_details.n_months} tháng ({data.basis_details.data_range})</p>
              )}
              {data.basis_details.rolling_avg_billion != null && (
                <p>• Trung bình {data.basis_details.rolling_n ?? 3} tháng gần nhất: {data.basis_details.rolling_avg_billion.toFixed(2)} tỷ</p>
              )}
              {deltaPct !== null && deltaPct !== 0 && (
                <p>• Xu hướng tăng trưởng: {deltaPct > 0 ? "+" : ""}{deltaPct.toFixed(1)}% so với kỳ liền trước</p>
              )}
              {data.basis_details.method && (
                <p>• Phương pháp: {data.basis_details.method}</p>
              )}
              {data.basis_details.confidence_rationale && (
                <p>• Mức độ ổn định: {data.basis_details.confidence_rationale}</p>
              )}
              {(data.basis_details.limitations ?? []).length > 0 && (
                <div className="mt-1.5 pt-1.5 border-t border-slate-200 space-y-0.5 text-slate-400">
                  <p className="font-medium text-slate-500">Lưu ý giới hạn:</p>
                  {data.basis_details.limitations!.map((lim, i) => (
                    <p key={i}>• {lim}</p>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* ── Chart ── */}
      <div className={hChart}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={chartData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
            <defs>
              <linearGradient id="rfActualGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#6366f1" stopOpacity={0.12} />
                <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="rfBandGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#a78bfa" stopOpacity={0.15} />
                <stop offset="100%" stopColor="#a78bfa" stopOpacity={0.02} />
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
                  forecast: "Ước tính",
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

            {/* Vertical divider: historical → estimate */}
            {transitionX && (
              <ReferenceLine
                x={transitionX}
                stroke="#cbd5e1"
                strokeWidth={1}
                strokeDasharray="4 3"
                label={{
                  value: "→ Ước tính",
                  position: "insideTopRight",
                  fontSize: 9,
                  fill: "#94a3b8",
                  dx: 4,
                }}
              />
            )}

            {/* Historical actual area */}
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

            {/* Uncertainty band — upper as soft filled area */}
            <Area
              dataKey="upper"
              stroke="#c4b5fd"
              strokeWidth={0.5}
              strokeDasharray="3 2"
              fill="url(#rfBandGrad)"
              dot={false}
              name="upper"
              connectNulls
              type="monotone"
            />

            {/* Uncertainty band — lower bound */}
            <Line
              dataKey="lower"
              stroke="#c4b5fd"
              strokeWidth={0.5}
              strokeDasharray="3 2"
              dot={false}
              name="lower"
              connectNulls
              type="monotone"
            />

            {/* Central estimate — subtle dashed line */}
            <Line
              dataKey="forecast"
              stroke="#64748b"
              strokeWidth={1.5}
              strokeDasharray="5 3"
              dot={false}
              name="forecast"
              connectNulls
              type="monotone"
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>

      {/* ── Legend ── */}
      {!isEmb && (
        <div className="flex items-center gap-5 mt-3 flex-wrap">
          <span className="inline-flex items-center gap-1.5">
            <svg width="24" height="8" aria-hidden="true">
              <line x1="0" y1="4" x2="24" y2="4" stroke="#6366f1" strokeWidth="2" />
            </svg>
            <span className="text-[10px] text-gray-500">Doanh thu thực tế</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <svg width="24" height="8" aria-hidden="true">
              <line x1="0" y1="4" x2="24" y2="4" stroke="#64748b" strokeWidth="1.5" strokeDasharray="5 3" />
            </svg>
            <span className="text-[10px] text-gray-500">Giá trị ước tính</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <svg width="24" height="8" aria-hidden="true">
              <rect x="0" y="1" width="24" height="6" fill="#a78bfa" fillOpacity="0.2" rx="1" />
              <line x1="0" y1="1" x2="24" y2="1" stroke="#c4b5fd" strokeWidth="0.8" strokeDasharray="3 2" />
              <line x1="0" y1="7" x2="24" y2="7" stroke="#c4b5fd" strokeWidth="0.8" strokeDasharray="3 2" />
            </svg>
            <span className="text-[10px] text-gray-500">Phạm vi không chắc chắn</span>
          </span>
        </div>
      )}
    </div>
  )
}
