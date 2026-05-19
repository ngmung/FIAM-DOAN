import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import type { SHAPGlobalBar } from "@/types/dashboard"

function barColor(meanShap: number): string {
  return meanShap >= 0 ? "#ef4444" : "#3b82f6"
}

function CustomTooltip({ active, payload }: {
  active?: boolean
  payload?: { payload: SHAPGlobalBar }[]
}) {
  if (!active || !payload?.length) return null
  const d = payload[0].payload
  return (
    <div className="rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs shadow-md space-y-0.5">
      <p className="font-semibold text-gray-900">{d.label}</p>
      <p className="text-gray-600">Ảnh hưởng TB: <span className="tabular-nums font-medium">{d.mean_abs_shap.toFixed(4)}</span></p>
      <p className={d.mean_shap >= 0 ? "text-rose-600" : "text-blue-600"}>
        Hướng: {d.mean_shap >= 0 ? "tăng" : "giảm"} rủi ro
      </p>
    </div>
  )
}

export default function SHAPGlobalBarChart({ data }: { data: SHAPGlobalBar[] }) {
  if (!data.length) {
    return <p className="text-xs text-gray-400 py-4 text-center">Chưa có dữ liệu SHAP.</p>
  }

  const sorted = [...data].sort((a, b) => a.mean_abs_shap - b.mean_abs_shap)

  return (
    <ResponsiveContainer width="100%" height={Math.max(220, sorted.length * 28)}>
      <BarChart
        layout="vertical"
        data={sorted}
        margin={{ top: 4, right: 60, left: 0, bottom: 4 }}
        barCategoryGap="25%"
      >
        <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="#f1f5f9" />
        <XAxis
          type="number"
          tick={{ fontSize: 10, fill: "#64748b" }}
          axisLine={false}
          tickLine={false}
          tickFormatter={(v: number) => v.toFixed(3)}
        />
        <YAxis
          type="category"
          dataKey="label"
          width={110}
          tick={{ fontSize: 10, fill: "#374151" }}
          axisLine={false}
          tickLine={false}
        />
        <Tooltip content={<CustomTooltip />} cursor={{ fill: "#f8fafc" }} />
        <Bar dataKey="mean_abs_shap" radius={[0, 3, 3, 0]}>
          <LabelList
            dataKey="mean_abs_shap"
            position="right"
            formatter={(v: unknown) => (typeof v === "number" ? v.toFixed(4) : String(v))}
            style={{ fontSize: 9, fill: "#6b7280" }}
          />
          {sorted.map((entry) => (
            <Cell key={entry.feature} fill={barColor(entry.mean_shap)} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}
