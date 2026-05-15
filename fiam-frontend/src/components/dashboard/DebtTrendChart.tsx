import { useState } from "react"
import {
  ComposedChart,
  Bar,
  Line,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from "recharts"
import { ChevronDown } from "lucide-react"
import { useDebtTrend } from "@/hooks/useDashboard"
import { RevenueTrendTooltip } from "@/components/dashboard/revenueChartTooltip"

const periodMap: Record<string, number> = {
  "3 tháng gần nhất": 3,
  "6 tháng gần nhất": 6,
  "12 tháng gần nhất": 12,
}
const periodOptions = Object.keys(periodMap)

const labelByMonths = (m: number) =>
  periodOptions.find((k) => periodMap[k] === m) ?? `${m} tháng gần nhất`

function CustomTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean
  label?: string
  payload?: Array<{ name?: string; value?: number; dataKey?: string; color?: string }>
}) {
  if (!active || !payload || !payload.length) return null

  return (
    <div className="bg-white border border-gray-200 rounded-lg shadow-lg p-3">
      <p className="text-xs font-semibold text-gray-900 mb-2">{label}</p>
      {payload.map((entry) => (
        <div key={String(entry.name)} className="flex items-center gap-2 text-xs">
          <span
            className="w-2 h-2 rounded-full"
            style={{ backgroundColor: entry.color }}
          />
          <span className="text-gray-600">{entry.name}:</span>
          <span className="font-semibold text-gray-900">
            {entry.dataKey === "overdueRate"
              ? `${entry.value}%`
              : `${entry.value} tỷ`}
          </span>
        </div>
      ))}
    </div>
  )
}

type Props = {
  months?: number
  onMonthsChange?: (months: number) => void
  /** Tiêu đề biểu đồ — mặc định ngắn gọn */
  chartTitle?: string
  /** Nhãn chuỗi series — đồng bộ mock phân tích doanh thu */
  seriesNames?: {
    primaryBars?: string
    overdueBars?: string
    line?: string
  }
  /** Ẩn dropdown kỳ (khi đã có toolbar ngoài) */
  showPeriodDropdown?: boolean
  /** Tooltip kiểu phân tích doanh thu (top contributors) — cần danh sách KH từ top-risk */
  topRiskForTooltip?: { name: string; total_debt: number }[]
}

export default function DebtTrendChart({
  months: controlledMonths,
  onMonthsChange,
  chartTitle = "Xu hướng công nợ phải thu",
  seriesNames,
  showPeriodDropdown = true,
  topRiskForTooltip,
}: Props) {
  const [period, setPeriod] = useState("6 tháng gần nhất")
  const [isOpen, setIsOpen] = useState(false)

  const controlled = controlledMonths != null && onMonthsChange != null
  const months = controlled ? controlledMonths : periodMap[period]

  const { data: apiData, isLoading, isPending, isError } = useDebtTrend(months)

  const chartData = (apiData ?? []).map((p) => ({
    month: p.month,
    totalDebt: p.total_debt,
    overdueDebt: p.overdue_debt,
    overdueRate: p.overdue_rate,
  }))

  const displayLabel = controlled ? labelByMonths(months) : period

  const applyMonths = (m: number, labelKey?: string) => {
    if (controlled) {
      onMonthsChange!(m)
    } else if (labelKey) {
      setPeriod(labelKey)
    }
    setIsOpen(false)
  }

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-5">
      <div className="flex items-center justify-between mb-4 gap-2">
        <h3 className="text-base font-semibold text-gray-900">
          {chartTitle}
        </h3>

        {showPeriodDropdown ? (
          <div className="relative">
            <button
              type="button"
              onClick={() => setIsOpen(!isOpen)}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-gray-700 bg-gray-50 hover:bg-gray-100 border border-gray-200 rounded-lg transition-colors"
            >
              {displayLabel}
              <ChevronDown className="w-3 h-3" />
            </button>

            {isOpen && (
              <>
                <button
                  type="button"
                  className="fixed inset-0 z-10 cursor-default bg-transparent"
                  aria-label="Đóng"
                  onClick={() => setIsOpen(false)}
                />
                <div className="absolute right-0 top-full mt-1 w-48 bg-white border border-gray-200 rounded-lg shadow-lg z-20 py-1">
                  {periodOptions.map((opt) => (
                    <button
                      key={opt}
                      type="button"
                      onClick={() => applyMonths(periodMap[opt], opt)}
                      className={`w-full text-left text-xs px-3 py-1.5 hover:bg-gray-50 transition-colors ${
                        months === periodMap[opt]
                          ? "text-blue-600 font-medium"
                          : "text-gray-700"
                      }`}
                    >
                      {opt}
                    </button>
                  ))}
                </div>
              </>
            )}
          </div>
        ) : null}
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 mb-3">
        <div className="flex items-center gap-1.5">
          <span className="w-3 h-3 rounded-sm bg-blue-500" />
          <span className="text-xs text-gray-600">
            {seriesNames?.primaryBars ?? "Doanh thu tháng"}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="w-3 h-3 rounded-sm bg-rose-500" />
          <span className="text-xs text-gray-600">
            {seriesNames?.overdueBars ?? "Nợ phát sinh"}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <span className="w-3 h-0.5 bg-emerald-500" />
          <span className="text-xs text-gray-600">{seriesNames?.line ?? "% Quá hạn"}</span>
        </div>
      </div>

      <div className="h-72">
        {isLoading || isPending ? (
          <div className="flex items-center justify-center h-full text-sm text-gray-400">
            Đang tải...
          </div>
        ) : isError ? (
          <div className="flex items-center justify-center h-full text-sm text-rose-500">
            Không thể tải dữ liệu xu hướng công nợ
          </div>
        ) : chartData.length === 0 ? (
          <div className="flex items-center justify-center h-full text-sm text-gray-400">
            Không có dữ liệu trong khoảng thời gian này
          </div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={chartData} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" vertical={false} />
              <XAxis
                dataKey="month"
                tick={{ fontSize: 11, fill: "#64748b" }}
                axisLine={{ stroke: "#e2e8f0" }}
                tickLine={false}
              />
              <YAxis
                yAxisId="left"
                tick={{ fontSize: 11, fill: "#64748b" }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(v) => `${v} tỷ`}
              />
              <YAxis
                yAxisId="right"
                orientation="right"
                tick={{ fontSize: 11, fill: "#64748b" }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(v) => `${v}%`}
              />
              <Tooltip
                content={
                  topRiskForTooltip && topRiskForTooltip.length > 0 ? (
                    <RevenueTrendTooltip
                      topRiskCustomers={topRiskForTooltip}
                      revenueLabel={seriesNames?.primaryBars ?? "Doanh thu (tỷ)"}
                      overdueLabel={seriesNames?.overdueBars ?? "Nợ quá hạn (tỷ)"}
                      rateLabel={seriesNames?.line ?? "% Quá hạn"}
                    />
                  ) : (
                    <CustomTooltip />
                  )
                }
              />

              <Bar
                yAxisId="left"
                dataKey="totalDebt"
                name={seriesNames?.primaryBars ?? "Doanh thu tháng"}
                fill="#3b82f6"
                radius={[4, 4, 0, 0]}
                maxBarSize={36}
              />
              <Bar
                yAxisId="left"
                dataKey="overdueDebt"
                name={seriesNames?.overdueBars ?? "Nợ phát sinh"}
                fill="#f43f5e"
                radius={[4, 4, 0, 0]}
                maxBarSize={36}
              />

              <Line
                yAxisId="right"
                type="monotone"
                dataKey="overdueRate"
                name={seriesNames?.line ?? "% Quá hạn"}
                stroke="#10b981"
                strokeWidth={2.5}
                dot={{ fill: "#10b981", r: 4 }}
                activeDot={{ r: 6 }}
              />
            </ComposedChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  )
}
