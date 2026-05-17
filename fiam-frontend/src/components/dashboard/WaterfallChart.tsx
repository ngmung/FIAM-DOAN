import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import type { WaterfallPoint } from "@/types/dashboard"

const TYPE_COLOR: Record<WaterfallPoint["type"], string> = {
  baseline: "#94a3b8",
  positive: "#10b981",
  negative: "#ef4444",
  total:    "#7c3aed",
}

function CustomTooltip({ active, payload, label }: {
  active?: boolean
  payload?: { name: string; value: number; payload: WaterfallPoint }[]
  label?: string
}) {
  if (!active || !payload?.length) return null
  const point = payload[0]?.payload as WaterfallPoint
  if (!point) return null
  const isConnector = payload[0]?.name === "spacer"
  if (isConnector) return null
  return (
    <div className="rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs shadow-md">
      <p className="font-semibold text-gray-800 mb-1">{label}</p>
      <p className="tabular-nums text-gray-700">
        {point.type === "baseline" || point.type === "total"
          ? `${point.value.toFixed(3)} tỷ`
          : `${point.value >= 0 ? "+" : ""}${point.value.toFixed(3)} tỷ`}
      </p>
      <p className="text-gray-500 mt-0.5">→ {point.end.toFixed(3)} tỷ</p>
    </div>
  )
}

export default function WaterfallChart({ data }: { data: WaterfallPoint[] }) {
  return (
    <ResponsiveContainer width="100%" height={200}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 8 }} barCategoryGap="30%">
        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
        <XAxis dataKey="name" tick={{ fontSize: 10, fill: "#64748b" }} axisLine={false} tickLine={false} />
        <YAxis
          tickFormatter={(v: number) => `${v.toFixed(1)}T`}
          tick={{ fontSize: 10, fill: "#64748b" }}
          axisLine={false}
          tickLine={false}
          width={38}
        />
        <Tooltip content={<CustomTooltip />} cursor={{ fill: "#f1f5f9" }} />
        <Bar dataKey="start" stackId="wf" fill="transparent" name="spacer" legendType="none" />
        <Bar dataKey="value" stackId="wf" name="value" radius={[3, 3, 0, 0]}>
          {data.map((entry) => (
            <Cell key={`cell-${entry.name}`} fill={TYPE_COLOR[entry.type]} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}
