import { Loader2, ArrowUpRight } from "lucide-react"
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  Cell,
  LabelList,
} from "recharts"
import { Link } from "react-router-dom"
import { useReceivablesOverview } from "@/hooks/useDashboard"

const BAR_COLORS = ["#6366f1", "#7c3aed", "#8b5cf6", "#a78bfa", "#c4b5fd"]

export default function IndustryRevenueChart() {
  const { data, isLoading, isPending, isError } = useReceivablesOverview(12)

  const industries = (data?.industry_breakdown ?? []).slice(0, 5)

  if (isLoading || isPending) {
    return (
      <div className="bg-white rounded-2xl border border-gray-100 shadow-sm p-5 h-full flex flex-col">
        <h3 className="text-sm font-semibold text-gray-900 mb-1">
          Doanh thu bị ảnh hưởng theo nhóm ngành
        </h3>
        <p className="text-[11px] text-gray-400 mb-4">Đơn vị: Tỷ đồng</p>
        <div className="flex-1 flex items-center justify-center">
          <Loader2 className="w-5 h-5 text-indigo-500 animate-spin" />
          <span className="ml-2 text-sm text-gray-400">Đang tải...</span>
        </div>
      </div>
    )
  }

  if (isError || !data || industries.length === 0) {
    return (
      <div className="bg-white rounded-2xl border border-gray-100 shadow-sm p-5 h-full flex flex-col">
        <h3 className="text-sm font-semibold text-gray-900 mb-1">
          Doanh thu bị ảnh hưởng theo nhóm ngành
        </h3>
        <p className="text-[11px] text-gray-400 mb-4">Đơn vị: Tỷ đồng</p>
        <div className="flex-1 flex items-center justify-center text-sm text-gray-400">
          Chưa có dữ liệu ngành
        </div>
      </div>
    )
  }

  const maxVal = Math.max(...industries.map((d) => d.billion))

  return (
    <div className="bg-white rounded-2xl border border-gray-100 shadow-sm p-5 h-full flex flex-col">
      {/* Header */}
      <div className="flex items-start justify-between mb-4">
        <div>
          <h3 className="text-sm font-semibold text-gray-900">
            Doanh thu bị ảnh hưởng theo nhóm ngành
          </h3>
          <p className="text-[11px] text-gray-400 mt-0.5">Đơn vị: Tỷ đồng</p>
        </div>
        <Link
          to="/admin/analytics/revenue"
          className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-600 hover:text-indigo-700 shrink-0"
        >
          Xem chi tiết <ArrowUpRight className="w-3 h-3" />
        </Link>
      </div>

      {/* Bar chart */}
      <div className="flex-1 min-h-[200px]">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={industries}
            layout="vertical"
            margin={{ top: 2, right: 36, left: 0, bottom: 2 }}
            barSize={16}
          >
            <XAxis
              type="number"
              domain={[0, maxVal * 1.15]}
              tick={{ fontSize: 9, fill: "#94a3b8" }}
              tickLine={false}
              axisLine={false}
              tickFormatter={(v: number) => `${v.toFixed(0)}`}
            />
            <YAxis
              type="category"
              dataKey="label"
              tick={{ fontSize: 10, fill: "#64748b" }}
              tickLine={false}
              axisLine={false}
              width={130}
            />
            <Tooltip
              cursor={{ fill: "#f8fafc" }}
              formatter={(v) => [
                typeof v === "number" ? `${v.toFixed(2)} tỷ` : String(v),
                "Doanh thu",
              ]}
              contentStyle={{
                fontSize: 11,
                borderRadius: 8,
                border: "1px solid #e2e8f0",
                boxShadow: "0 4px 12px rgba(0,0,0,0.06)",
              }}
            />
            <Bar dataKey="billion" radius={[0, 6, 6, 0]}>
              {industries.map((_, idx) => (
                <Cell key={idx} fill={BAR_COLORS[idx % BAR_COLORS.length]} />
              ))}
              <LabelList
                dataKey="billion"
                position="right"
                formatter={(v: unknown) => (typeof v === "number" ? `${v.toFixed(1)}` : String(v ?? ""))}
                style={{ fontSize: 10, fill: "#64748b", fontWeight: 600 }}
              />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Footer note */}
      <p className="text-[10px] text-gray-400 mt-3 pt-3 border-t border-gray-50">
        Dựa trên dữ liệu công nợ phải thu theo ngành từ lần tải lên gần nhất.
      </p>
    </div>
  )
}
