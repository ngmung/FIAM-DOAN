import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import type { ReceivablesAgingStackPoint } from "@/types/dashboard"

const SERIES = [
  { key: "b0_30" as const, name: "≤30 ngày", color: "#22c55e" },
  { key: "b31_60" as const, name: "31–60", color: "#eab308" },
  { key: "b61_90" as const, name: "61–90", color: "#f97316" },
  { key: "b91" as const, name: ">90 ngày", color: "#ef4444" },
]

type Props = {
  data: ReceivablesAgingStackPoint[]
  title?: string
  insight?: string | null
}

function shortMonthLabel(m: string) {
  if (!m || m.length < 7) return m
  return m.slice(5)
}

export default function AgingStackAreaChart({ data, title = "AGING ANALYSIS", insight }: Props) {
  const chartData = data.map((d) => ({
    ...d,
    label: shortMonthLabel(d.month),
  }))

  if (!chartData.length) {
    return (
      <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
        <h3 className="text-base font-semibold text-gray-900">{title}</h3>
        <p className="mt-8 text-center text-sm text-gray-500">Chưa có chuỗi tháng trên mart.</p>
      </div>
    )
  }

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-gray-900">{title}</h3>
            <span className="rounded-full bg-violet-100 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-violet-800">
              AI insight
            </span>
          </div>
          {insight ? (
            <p className="mt-2 text-[11px] leading-relaxed text-slate-600 border-t border-slate-100 pt-2">
              {insight}
            </p>
          ) : null}
        </div>
      </div>
      <div className="h-[280px] w-full min-w-0">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={chartData} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
            <XAxis dataKey="label" tick={{ fontSize: 10 }} stroke="#9ca3af" />
            <YAxis
              tick={{ fontSize: 10 }}
              stroke="#9ca3af"
              tickFormatter={(v) => `${v}`}
              width={36}
              label={{ value: "Tỷ", angle: -90, position: "insideLeft", fontSize: 10, fill: "#6b7280" }}
            />
            <Tooltip
              formatter={(value, name) => [
                `${Number(value ?? 0)} tỷ`,
                String(name),
              ]}
              labelFormatter={(_, payload) => {
                const p = payload?.[0]?.payload as { month?: string } | undefined
                return p?.month ?? ""
              }}
            />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            {SERIES.map((s) => (
              <Area
                key={s.key}
                type="monotone"
                dataKey={s.key}
                name={s.name}
                stackId="1"
                stroke={s.color}
                fill={s.color}
                fillOpacity={0.35}
              />
            ))}
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  )
}
