import { useMemo } from "react"
import {
  CartesianGrid,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ReferenceLine,
} from "recharts"
import type { SHAPBeeswarmPoint } from "@/types/dashboard"

const FEATURE_ORDER = [
  "late_ratio_1m", "late_ratio_3m", "late_ratio_6m", "late_ratio_12m",
  "avg_delay_3m", "avg_delay_6m",
  "collection_ratio", "collection_ratio_3m",
  "overdue_amt_3m", "total_invoiced_3m",
  "trend_late_1m_vs_3m", "invoice_count",
]

const LABELS: Record<string, string> = {
  late_ratio_1m:       "Tỷ lệ trễ 1T",
  late_ratio_3m:       "Tỷ lệ trễ 3T",
  late_ratio_6m:       "Tỷ lệ trễ 6T",
  late_ratio_12m:      "Tỷ lệ trễ 12T",
  avg_delay_3m:        "Trễ TB 3T",
  avg_delay_6m:        "Trễ TB 6T",
  collection_ratio:    "Thu hồi tổng",
  collection_ratio_3m: "Thu hồi 3T",
  overdue_amt_3m:      "Nợ QH 3T",
  total_invoiced_3m:   "DT 3T",
  trend_late_1m_vs_3m: "Xu hướng trễ",
  invoice_count:       "Số HĐ",
}

function dotColor(prob: number): string {
  if (prob >= 0.7) return "#ef4444"
  if (prob >= 0.4) return "#f59e0b"
  return "#3b82f6"
}

function CustomTooltip({ active, payload }: { active?: boolean; payload?: { payload: { x: number; y: number; label: string; prob: number } }[] }) {
  if (!active || !payload?.length) return null
  const d = payload[0].payload
  return (
    <div className="rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs shadow-md space-y-0.5">
      <p className="font-semibold text-gray-900">{d.label}</p>
      <p className="text-gray-600">SHAP: <span className="tabular-nums">{d.x.toFixed(4)}</span></p>
      <p className="text-gray-500">Prob rủi ro: <span className="tabular-nums">{(d.prob * 100).toFixed(1)}%</span></p>
    </div>
  )
}

export default function SHAPBeeswarmPlot({ data }: { data: SHAPBeeswarmPoint[] }) {
  const features = useMemo(() => {
    const present = new Set(data.map(d => d.feature))
    return FEATURE_ORDER.filter(f => present.has(f))
  }, [data])

  const scatterData = useMemo(() =>
    data.map(d => ({
      x: d.shap_value,
      y: features.indexOf(d.feature),
      label: LABELS[d.feature] ?? d.feature,
      prob: d.predicted_prob,
    })).filter(d => d.y >= 0),
    [data, features]
  )

  if (!scatterData.length) {
    return <p className="text-xs text-gray-400 py-4 text-center">Chưa có dữ liệu beeswarm.</p>
  }

  const yTicks = features.map((_, i) => i)
  const height = Math.max(260, features.length * 32 + 40)

  return (
    <div>
      <ResponsiveContainer width="100%" height={height}>
        <ScatterChart margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
          <XAxis
            type="number"
            dataKey="x"
            name="SHAP value"
            tick={{ fontSize: 10, fill: "#64748b" }}
            axisLine={false}
            tickLine={false}
            tickFormatter={(v: number) => v.toFixed(2)}
          />
          <YAxis
            type="number"
            dataKey="y"
            name="feature"
            ticks={yTicks}
            tickFormatter={(v: number) => LABELS[features[v]] ?? ""}
            width={96}
            tick={{ fontSize: 10, fill: "#374151" }}
            axisLine={false}
            tickLine={false}
            domain={[-0.5, features.length - 0.5]}
          />
          <Tooltip content={<CustomTooltip />} cursor={{ strokeDasharray: "3 3" }} />
          <ReferenceLine x={0} stroke="#94a3b8" strokeDasharray="4 2" />
          <Scatter
            data={scatterData}
            shape={(props: { cx?: number; cy?: number; payload?: { prob: number } }) => {
              const { cx = 0, cy = 0, payload } = props
              return (
                <circle
                  cx={cx}
                  cy={cy}
                  r={4}
                  fill={dotColor(payload?.prob ?? 0)}
                  fillOpacity={0.7}
                  stroke="none"
                />
              )
            }}
          />
        </ScatterChart>
      </ResponsiveContainer>
      <div className="flex items-center gap-4 mt-2 text-[10px] text-gray-500 justify-center">
        <span className="flex items-center gap-1"><span className="inline-block w-2.5 h-2.5 rounded-full bg-blue-500" /> Rủi ro thấp</span>
        <span className="flex items-center gap-1"><span className="inline-block w-2.5 h-2.5 rounded-full bg-amber-500" /> Rủi ro TB</span>
        <span className="flex items-center gap-1"><span className="inline-block w-2.5 h-2.5 rounded-full bg-rose-500" /> Rủi ro cao</span>
        <span className="text-gray-400">· SHAP &gt; 0 = tăng rủi ro</span>
      </div>
    </div>
  )
}
