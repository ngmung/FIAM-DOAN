import { useMemo } from "react"
import { PieChart, Pie, Cell, ResponsiveContainer, Tooltip } from "recharts"
import { useDebtDistribution } from "@/hooks/useDashboard"
import { apiErrorUserHint } from "@/lib/apiErrorHint"
import { cn } from "@/lib/utils"
import type { AIInsight } from "@/types/dashboard"

const RISK_COLORS = ["#10b981", "#f59e0b", "#f97316", "#f43f5e"]
const RISK_LABELS = ["Thấp", "Trung bình", "Cao", "Rất cao"]
const RISK_BADGE = [
  "bg-emerald-100 text-emerald-700 border-emerald-200",
  "bg-amber-100 text-amber-700 border-amber-200",
  "bg-orange-100 text-orange-700 border-orange-200",
  "bg-rose-100 text-rose-700 border-rose-200",
]

type Props = {
  insight?: AIInsight
}

export default function DebtDistribution({ insight }: Props) {
  const { data: dist, isLoading, isPending, isError, error } = useDebtDistribution()

  // ── All hooks must run unconditionally before any early return ──────────────

  const segments = dist?.data ?? []

  const highRiskPct = segments
    .filter((s) => s.name === "Nhóm C" || s.name === "Nhóm D")
    .reduce((sum, s) => sum + s.percent, 0)

  const highRiskRevenue = segments
    .filter((s) => s.name === "Nhóm C" || s.name === "Nhóm D")
    .reduce((sum, s) => sum + s.value_billion, 0)

  const recommendations = useMemo<string[]>(() => {
    if (insight?.suggestions && insight.suggestions.length > 0) {
      return insight.suggestions.slice(0, 3)
    }
    const list: string[] = []
    if (highRiskPct >= 30) {
      list.push("Ưu tiên rà soát ngay khách hàng nhóm D và nhóm C")
    } else if (highRiskPct >= 15) {
      list.push("Theo dõi chặt khách hàng nhóm C — nguy cơ leo thang")
    } else {
      list.push("Danh mục rủi ro đang trong ngưỡng kiểm soát tốt")
    }
    if (highRiskRevenue > 0) {
      list.push(`Đánh giá phương án xử lý ${highRiskRevenue.toFixed(1)} tỷ dư nợ nhóm rủi ro`)
    }
    list.push("Đánh giá lại phân loại nhóm rủi ro theo tháng")
    return list.slice(0, 3)
  }, [insight, highRiskPct, highRiskRevenue])

  const enriched = segments.map((seg, i) => ({
    ...seg,
    displayColor: RISK_COLORS[i % RISK_COLORS.length],
    displayLabel: RISK_LABELS[i % RISK_LABELS.length],
    badgeCls: RISK_BADGE[i % RISK_BADGE.length],
  }))

  // ── Early returns AFTER all hooks ──────────────────────────────────────────

  if (isLoading || isPending) {
    return (
      <div className="h-full rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
        <h3 className="text-sm font-semibold text-gray-900 mb-4">
          Phân bố mức độ rủi ro
        </h3>
        <div className="flex items-center justify-center h-32 text-sm text-gray-400">
          Đang tải...
        </div>
      </div>
    )
  }

  if (isError || !dist) {
    return (
      <div className="h-full rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
        <h3 className="text-sm font-semibold text-gray-900 mb-4">
          Phân bố mức độ rủi ro
        </h3>
        <div className="flex flex-col items-center justify-center min-h-32 px-2 text-sm text-rose-500 text-center gap-1">
          <span className="font-medium">Không thể tải dữ liệu phân bố.</span>
          <span className="text-xs text-rose-400 leading-snug">
            {error != null ? apiErrorUserHint(error) : "Thiếu token hoặc chưa đăng nhập."}
          </span>
        </div>
      </div>
    )
  }

  if (!dist.data || dist.data.length === 0) {
    return (
      <div className="h-full rounded-2xl border border-gray-100 bg-white p-5 shadow-sm">
        <h3 className="text-sm font-semibold text-gray-900 mb-4">
          Phân bố mức độ rủi ro
        </h3>
        <div className="flex flex-col items-center justify-center h-32 text-sm text-gray-400 text-center gap-1">
          <span>Chưa có dữ liệu phân nhóm.</span>
        </div>
      </div>
    )
  }

  return (
    <div className="h-full rounded-2xl border border-gray-100 bg-white p-5 shadow-sm flex flex-col">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <div>
          <h3 className="text-sm font-semibold text-gray-900">
            Phân bố rủi ro
          </h3>
          <p className="text-[11px] text-gray-400 mt-0.5">Phân loại theo AI Risk Score</p>
        </div>
      </div>

      {/* Chart + Legend */}
      <div className="flex items-center gap-4">
        {/* Donut */}
        <div className="relative h-44 w-44 flex-shrink-0">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={enriched}
                cx="50%"
                cy="50%"
                innerRadius={54}
                outerRadius={82}
                paddingAngle={2}
                dataKey="value_billion"
                strokeWidth={0}
              >
                {enriched.map((entry, idx) => (
                  <Cell key={idx} fill={entry.displayColor} />
                ))}
              </Pie>
              <Tooltip
                formatter={(v, _, props) => [
                  typeof v === "number" ? `${v.toFixed(2)} tỷ` : String(v),
                  (props as { payload?: { displayLabel?: string } }).payload?.displayLabel ?? "",
                ]}
                contentStyle={{
                  fontSize: 11,
                  borderRadius: 8,
                  border: "1px solid #e2e8f0",
                  boxShadow: "0 4px 6px -1px rgba(0,0,0,0.1)",
                }}
              />
            </PieChart>
          </ResponsiveContainer>

          {/* Center label: % + label + revenue at risk */}
          <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none gap-0.5">
            <span className={cn(
              "text-2xl font-bold leading-none",
              highRiskPct >= 30 ? "text-rose-600" : highRiskPct >= 15 ? "text-amber-600" : "text-emerald-600"
            )}>
              {highRiskPct.toFixed(0)}%
            </span>
            <span className="text-[9px] text-gray-500 leading-none">KH rủi ro cao</span>
            {highRiskRevenue > 0 && (
              <span className="text-[10px] text-gray-400 leading-none font-medium">
                ≈ {highRiskRevenue.toFixed(1)} tỷ
              </span>
            )}
          </div>
        </div>

        {/* Legend */}
        <div className="flex-1 space-y-2.5">
          {enriched.map((item, i) => (
            <div key={i} className="flex items-center gap-2">
              <span
                className="w-2 h-2 rounded-full flex-shrink-0"
                style={{ backgroundColor: item.displayColor }}
              />
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-1.5">
                  <span className="text-xs font-medium text-gray-700 truncate">
                    {item.displayLabel}
                  </span>
                  <span
                    className={cn(
                      "text-[9px] font-bold px-1.5 py-0.5 rounded-full border shrink-0",
                      item.badgeCls
                    )}
                  >
                    {item.percent}%
                  </span>
                </div>
                <div className="text-[10px] text-gray-400 tabular-nums">
                  {item.value_billion.toFixed(2)} tỷ
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* AI Insight + Recommendations */}
      <div className="mt-3 pt-3 border-t border-gray-50 flex-1 flex flex-col gap-2">
        {/* Business-language insight */}
        {highRiskPct > 0 && (
          <p className="text-[11px] text-slate-600 leading-relaxed">
            Gần <span className="font-semibold">{highRiskPct.toFixed(0)}%</span> tổng dư nợ thuộc nhóm khách hàng rủi ro cao
            {highRiskRevenue > 0 && ` (≈ ${highRiskRevenue.toFixed(1)} tỷ)`}.
          </p>
        )}

        {/* Recommendations */}
        <div>
          <p className="text-[10px] font-semibold text-gray-400 uppercase tracking-wide mb-1.5">
            {insight?.suggestions && insight.suggestions.length > 0 ? "AI khuyến nghị" : "Hành động ưu tiên"}
          </p>
          <div className="space-y-1">
            {recommendations.map((rec, i) => (
              <div key={i} className="flex items-start gap-1.5">
                <span className="text-violet-400 shrink-0 mt-0.5 leading-none">▸</span>
                <p className="text-[11px] text-gray-600 leading-snug">{rec}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
