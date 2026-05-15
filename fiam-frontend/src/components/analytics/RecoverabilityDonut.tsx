import { Cell, Pie, PieChart, ResponsiveContainer } from "recharts"

type Slice = { name: string; value: number; billion: number; color: string }

type Props = {
  title: string
  centerLabel: string
  slices: Slice[]
}

export function RecoverabilityDonut({ title, centerLabel, slices }: Props) {
  const data = slices.map((s) => ({ ...s, key: s.name }))

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm h-full flex flex-col">
      <h3 className="text-base font-semibold text-gray-900 mb-3">{title}</h3>
      <div className="flex flex-1 items-center gap-4 min-h-[160px]">
        <div className="relative h-36 w-36 shrink-0">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={data}
                dataKey="value"
                cx="50%"
                cy="50%"
                innerRadius={44}
                outerRadius={62}
                paddingAngle={2}
              >
                {data.map((e, i) => (
                  <Cell key={i} fill={e.color} />
                ))}
              </Pie>
            </PieChart>
          </ResponsiveContainer>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
            <span className="text-[10px] text-gray-500">Ước tính</span>
            <span className="text-xs font-bold text-gray-900 leading-tight px-2">{centerLabel}</span>
          </div>
        </div>
        <ul className="flex-1 space-y-2 text-xs min-w-0">
          {slices.map((s) => (
            <li key={s.name} className="flex items-start gap-2">
              <span
                className="mt-1 size-2.5 shrink-0 rounded-full"
                style={{ backgroundColor: s.color }}
              />
              <div className="min-w-0">
                <p className="font-semibold text-gray-900">{s.name}</p>
                <p className="text-gray-500">
                  {s.billion.toFixed(2)} tỷ · {s.value}%
                </p>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
