import { cn } from "@/lib/utils"

type AgingSeg = {
  id: string
  label: string
  billion: number
  pct: number
  color: string
}

type Props = {
  totalLabel: string
  segments: AgingSeg[]
  className?: string
}

export function DebtAgingBar({ totalLabel, segments, className }: Props) {
  const total = segments.reduce((s, x) => s + x.pct, 0) || 1

  return (
    <div
      className={cn(
        "rounded-xl border border-gray-200 bg-white p-5 shadow-sm h-full",
        className
      )}
    >
      <h3 className="text-base font-semibold text-gray-900 mb-4">
        Phân tích tuổi nợ (Aging)
      </h3>
      <div className="flex h-10 w-full overflow-hidden rounded-lg">
        {segments.map((s) => (
          <div
            key={s.id}
            className="flex items-center justify-center text-[10px] font-bold text-white first:rounded-l-lg last:rounded-r-lg"
            style={{
              width: `${(s.pct / total) * 100}%`,
              backgroundColor: s.color,
              minWidth: s.pct > 0 ? 8 : 0,
            }}
            title={`${s.label}: ${s.billion.toFixed(2)} tỷ`}
          />
        ))}
      </div>
      <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4 text-[11px]">
        {segments.map((s) => (
          <div key={s.id} className="text-center sm:text-left">
            <p className="font-semibold text-gray-900">
              {s.billion.toFixed(2)} tỷ{" "}
              <span className="text-gray-500 font-normal">({s.pct.toFixed(1)}%)</span>
            </p>
            <p className="text-gray-500 mt-0.5">{s.label}</p>
          </div>
        ))}
      </div>
      <p className="mt-3 text-[10px] text-gray-500">{totalLabel}</p>
    </div>
  )
}
