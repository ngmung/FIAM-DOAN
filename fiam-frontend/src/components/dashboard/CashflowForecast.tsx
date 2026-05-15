import {
  ComposedChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
} from "recharts"
import { Loader2 } from "lucide-react"
import { useCashflowForecast } from "@/hooks/useDashboard"

type ChartRow = {
  name: string
  actual: number | null
  forecast: number | null
  upper: number | null
  lower: number | null
  baseline: number | null
}

type Props = {
  variant?: "card" | "embedded"
  /** Chiều cao vùng biểu đồ, mặc định h-36 hoặc h-44 khi embedded */
  chartHeightClass?: string
}

function buildChartRows(
  historical: { day: string; value_billion: number; day_index?: number }[],
  forecast: {
    day: string
    value_billion: number
    upper_billion?: number
    lower_billion?: number
    day_index?: number
  }[],
  baselineDailyB?: number
): ChartRow[] {
  const bDaily = baselineDailyB ?? 0
  const left: ChartRow[] = historical.map((h) => ({
    name: h.day,
    actual: h.value_billion,
    forecast: null,
    upper: null,
    lower: null,
    baseline: null,
  }))
  const right: ChartRow[] = forecast.map((p) => {
    const d = p.day_index ?? 1
    return {
      name: p.day,
      actual: null,
      forecast: p.value_billion,
      upper: p.upper_billion ?? null,
      lower: p.lower_billion ?? null,
      baseline: bDaily > 0 ? Math.round(d * bDaily * 100) / 100 : null,
    }
  })
  return [...left, ...right]
}

export default function CashflowForecast({
  variant = "card",
  chartHeightClass,
}: Props) {
  const { data: forecast, isLoading, isPending, isError } = useCashflowForecast()
  const isEmb = variant === "embedded"
  const hChart = chartHeightClass ?? (isEmb ? "h-44" : "h-36")

  if (isLoading || isPending) {
    return (
      <div className={isEmb ? "h-full" : "bg-white rounded-xl border border-gray-200 p-5 h-full"}>
        <div className={isEmb ? "mb-2" : "mb-3"}>
          {!isEmb ? (
            <>
              <h3 className="text-base font-semibold text-gray-900">
                Dự báo ngắn hạn 30 ngày tới
              </h3>
              <p className="text-xs text-gray-500 mt-1">
                Thực tế (tháng liền trước) so với dự báo và dải tin cậy.
              </p>
            </>
          ) : (
            <h3 className="text-xs font-semibold text-gray-800 uppercase tracking-wide">
              Dự báo dòng tiền 30 ngày
            </h3>
          )}
        </div>
        <div className={`flex items-center justify-center ${hChart}`}>
          <Loader2 className="w-5 h-5 text-violet-600 animate-spin" />
          <span className="ml-2 text-sm text-gray-500">Đang dự báo...</span>
        </div>
      </div>
    )
  }

  if (isError || !forecast) {
    return (
      <div className={isEmb ? "" : "bg-white rounded-xl border border-gray-200 p-5 h-full"}>
        <div className={isEmb ? "mb-2" : "mb-3"}>
          <h3
            className={
              isEmb ? "text-xs font-semibold text-gray-800 uppercase tracking-wide" : "text-base font-semibold text-gray-900"
            }
          >
            Dự báo dòng tiền
          </h3>
        </div>
        <div className={`flex items-center justify-center ${hChart} text-sm text-rose-500`}>
          Không thể tải dữ liệu dự báo
        </div>
      </div>
    )
  }

  const points = forecast.points || []
  const historical = forecast.historical_points ?? []
  const totalBillion = forecast.total_billion || 0
  const confidence = forecast.confidence || 0
  const baselineDaily = forecast.baseline_daily_billion ?? 0
  const chartData = buildChartRows(historical, points, baselineDaily)

  const getConfidenceColor = (conf: number) => {
    if (conf >= 80) return "bg-emerald-100 text-emerald-700"
    if (conf >= 70) return "bg-amber-100 text-amber-700"
    return "bg-rose-100 text-rose-700"
  }

  const wrapCls = isEmb ? "" : "bg-white rounded-xl border border-gray-200 p-5 h-full"

  return (
    <div className={wrapCls}>
      <div className={`flex items-center justify-between flex-wrap gap-2 ${isEmb ? "mb-2" : "mb-3"}`}>
        <div>
          {isEmb ? (
            <h3 className="text-xs font-semibold text-gray-800 uppercase tracking-wide">
              Dự báo dòng tiền 30 ngày
            </h3>
          ) : (
            <>
              <h3 className="text-base font-semibold text-gray-900">Dự báo ngắn hạn 30 ngày tới</h3>
              <p className="text-xs text-gray-500 mt-1 max-w-md">
                Đường xanh: cộng dồn ước lượng từ tháng liền trước. Tím: dự báo; vùng mờ: phạm vi tin
                cậy; nét gạch: baseline tuyến tính theo trung bình ngày.
              </p>
            </>
          )}
        </div>
        <span
          className={`text-[10px] font-medium px-2 py-0.5 rounded-full shrink-0 ${getConfidenceColor(confidence)}`}
        >
          Độ tin cậy: {confidence}%
        </span>
      </div>

      {!isEmb ? (
        <div className="mb-3">
          <div className="text-xs text-gray-500 mb-1">Dòng tiền dự kiến (cả giai đoạn)</div>
          <div className="text-2xl font-bold text-gray-900">{totalBillion.toFixed(2)} tỷ</div>
          {forecast.baseline_monthly_billion != null && forecast.baseline_monthly_billion > 0 ? (
            <p className="text-[11px] text-gray-500 mt-1">
              Quy mô tham chiếu ~{forecast.baseline_monthly_billion.toFixed(2)} tỷ / tháng (trung bình các tháng gần
              nhất).
            </p>
          ) : null}
        </div>
      ) : (
        <div className="flex items-baseline gap-2 mb-2">
          <span className="text-lg font-bold text-gray-900">{totalBillion.toFixed(2)} tỷ</span>
          <span className="text-[11px] text-gray-500">tổng dự kiến</span>
        </div>
      )}

      {chartData.length > 0 ? (
        <div className={`-mx-1 ${hChart}`}>
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={chartData} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" vertical={false} />
              <XAxis
                dataKey="name"
                tick={{ fontSize: 9, fill: "#94a3b8" }}
                axisLine={false}
                tickLine={false}
                interval={0}
                angle={-35}
                textAnchor="end"
                height={52}
              />
              <YAxis
                tick={{ fontSize: 10, fill: "#94a3b8" }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(v) => `${v}`}
                width={36}
              />
              <Tooltip
                contentStyle={{
                  fontSize: 11,
                  borderRadius: 8,
                  border: "1px solid #e2e8f0",
                }}
                formatter={(value, name) => {
                  if (value == null || value === "") return ["—", String(name)]
                  const n = typeof value === "number" ? value : Number(value)
                  if (Number.isNaN(n)) return ["—", String(name)]
                  return [`${n} tỷ`, String(name)]
                }}
              />
              {/* Không dùng formatter trả về JSX — Recharts + R19 dễ gây vòng cập nhật vô hạn */}
              <Legend wrapperStyle={{ fontSize: 10, color: "#475569" }} />
              <Line
                type="monotone"
                dataKey="actual"
                name="Thực tế (ước lượng)"
                stroke="#0ea5e9"
                strokeWidth={2}
                dot={{ r: 2 }}
                connectNulls
              />
              <Line
                type="monotone"
                dataKey="forecast"
                name="Dự báo"
                stroke="#7c3aed"
                strokeWidth={2}
                dot={{ r: 2 }}
                connectNulls
              />
              <Line
                type="monotone"
                dataKey="upper"
                name="Trên (dải tin cậy)"
                stroke="#c4b5fd"
                strokeWidth={1}
                dot={false}
                connectNulls
                strokeDasharray="2 2"
              />
              <Line
                type="monotone"
                dataKey="lower"
                name="Dưới (dải tin cậy)"
                stroke="#c4b5fd"
                strokeWidth={1}
                dot={false}
                connectNulls
                strokeDasharray="2 2"
              />
              <Line
                type="monotone"
                dataKey="baseline"
                name="Baseline (tuyến tính)"
                stroke="#94a3b8"
                strokeWidth={1}
                dot={false}
                connectNulls
                strokeDasharray="4 4"
              />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <div className={`${hChart} flex items-center justify-center text-sm text-gray-400`}>
          Chưa đủ dữ liệu để hiển thị
        </div>
      )}

      {forecast.message ? (
        <p className={`text-[10px] text-gray-400 mt-2 italic ${isEmb ? "line-clamp-2" : ""}`}>
          {forecast.message}
        </p>
      ) : null}
    </div>
  )
}
