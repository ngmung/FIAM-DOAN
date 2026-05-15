// ═══════════════════════════════════════════════════════════
// FILE: fiam-frontend/src/components/dashboard/DebtDistribution.tsx
// REPLACE TOÀN BỘ FILE bằng nội dung dưới đây
// ═══════════════════════════════════════════════════════════

import { PieChart, Pie, Cell, ResponsiveContainer } from "recharts"
import { useDebtDistribution } from "@/hooks/useDashboard"
import { apiErrorUserHint } from "@/lib/apiErrorHint"

export default function DebtDistribution() {
  const { data: dist, isLoading, isPending, isError, error } = useDebtDistribution()

  // ─── Loading state ───
  if (isLoading || isPending) {
    return (
      <div className="h-full rounded-2xl border border-gray-200 bg-white p-5 shadow-sm">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-base font-semibold text-gray-900">
            Phân bố công nợ theo nhóm KH
          </h3>
        </div>
        <div className="flex items-center justify-center h-32 text-sm text-gray-400">
          Đang tải...
        </div>
      </div>
    )
  }

  // ─── Error (mạng / 401 / 500) ───
  if (isError || !dist) {
    return (
      <div className="h-full rounded-2xl border border-gray-200 bg-white p-5 shadow-sm">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-base font-semibold text-gray-900">
            Phân bố công nợ theo nhóm KH
          </h3>
        </div>
        <div className="flex flex-col items-center justify-center min-h-32 px-2 text-sm text-rose-600 text-center gap-1">
          <span className="font-medium">Không thể tải phân bố công nợ.</span>
          <span className="text-xs text-rose-700 leading-snug">
            {error != null ? apiErrorUserHint(error) : "Thiếu token hoặc chưa đăng nhập."}
          </span>
        </div>
      </div>
    )
  }

  // ─── Mart trả về rỗng (không phải lỗi mạng) ───
  if (!dist.data || dist.data.length === 0) {
    return (
      <div className="h-full rounded-2xl border border-gray-200 bg-white p-5 shadow-sm">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-base font-semibold text-gray-900">
            Phân bố công nợ theo nhóm KH
          </h3>
        </div>
        <div className="flex flex-col items-center justify-center h-32 text-sm text-gray-500 px-4 text-center gap-1">
          <span>Chưa có dữ liệu phân nhóm.</span>
          <span className="text-xs text-gray-400">
            Mart cần cột <code className="font-mono">risk_level</code> và số liệu khách hàng.
          </span>
        </div>
      </div>
    )
  }

  const segments = dist.data
  const total = dist.total_billion
  const nhomC = segments.find((s) => s.name === "Nhóm C")
  const insight =
    nhomC && nhomC.percent > 0
      ? `${nhomC.name} (${nhomC.description}) chiếm ${nhomC.percent.toFixed(1)}% tổng công nợ — ưu tiên thu hồi và rà soát bán chịu.`
      : null

  return (
    <div className="h-full rounded-2xl border border-gray-200 bg-white p-5 shadow-sm">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-base font-semibold text-gray-900">
          Phân bố công nợ theo nhóm KH
        </h3>
        <button className="text-xs font-medium text-blue-600 hover:text-blue-700">
          Xem chi tiết →
        </button>
      </div>

      {/* Chart + Legend */}
      <div className="flex items-center gap-5">
        {/* Donut */}
        <div className="relative h-36 w-36 flex-shrink-0">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={segments}
                cx="50%"
                cy="50%"
                innerRadius={44}
                outerRadius={68}
                paddingAngle={2}
                dataKey="value_billion"
              >
                {segments.map((entry, idx) => (
                  <Cell key={idx} fill={entry.color} />
                ))}
              </Pie>
            </PieChart>
          </ResponsiveContainer>

          {/* Center label */}
          <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
            <span className="text-[10px] text-gray-500">Tổng</span>
            <span className="text-[28px] font-semibold leading-none text-gray-900">
              {total.toFixed(2)} tỷ
            </span>
          </div>
        </div>

        {/* Legend list */}
        <div className="flex-1 space-y-3">
          {segments.map((item) => (
            <div key={item.name} className="flex items-center gap-2">
              <span
                className="w-2.5 h-2.5 rounded-full flex-shrink-0"
                style={{ backgroundColor: item.color }}
              />
              <div className="flex-1 min-w-0">
                <div className="text-sm font-medium text-gray-900">
                  {item.name} ({item.description})
                </div>
                <div className="text-xs text-gray-500">
                  {item.value_billion.toFixed(2)} tỷ ({item.percent}%)
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
      {insight ? (
        <p className="text-[11px] text-slate-600 mt-3 pt-3 border-t border-gray-100 leading-relaxed">
          <span className="font-semibold text-slate-800">Insight:</span> {insight}
        </p>
      ) : null}
    </div>
  )
}