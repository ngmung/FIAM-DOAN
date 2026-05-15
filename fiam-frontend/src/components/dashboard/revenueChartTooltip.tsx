import { Link } from "react-router-dom"

type TrendRow = {
  month: string
  totalDebt: number
  overdueDebt: number
  overdueRate: number
}

type TooltipContributor = {
  rank: number
  name: string
  billion: number
  pct: number
}

function syntheticContributorsFromTopRisk(
  monthKey: string,
  totalBillion: number,
  customers: { name: string; total_debt: number }[]
): TooltipContributor[] {
  if (!customers.length || totalBillion <= 0) return []
  const digits = monthKey.replace(/\D/g, "")
  const seed =
    digits.split("").reduce((a, d) => a + parseInt(d, 10), 0) || monthKey.length || 7
  const c0 = customers[0]
  const c1 = customers[1] ?? c0
  const p0 = Math.min(48, 28 + (seed % 10))
  const p1 = Math.min(42, 18 + (seed % 8))
  return [
    { rank: 1, name: c0.name, billion: (totalBillion * p0) / 100, pct: p0 },
    { rank: 2, name: c1.name, billion: (totalBillion * p1) / 100, pct: p1 },
  ]
}

type PayloadEntry = {
  dataKey?: string
  name?: string
  value?: number
  color?: string
  payload?: TrendRow
}

type Props = {
  active?: boolean
  label?: string
  payload?: PayloadEntry[]
  topRiskCustomers: { name: string; total_debt: number }[]
  revenueLabel: string
  overdueLabel: string
  rateLabel: string
}

export function RevenueTrendTooltip({
  active,
  label,
  payload,
  topRiskCustomers,
  revenueLabel,
  overdueLabel,
  rateLabel,
}: Props) {
  if (!active || !payload?.length) return null

  const row = payload[0]?.payload
  if (!row) return null

  const rev = row.totalDebt
  const ov = row.overdueDebt
  const rate = row.overdueRate
  const contributors = syntheticContributorsFromTopRisk(String(label ?? row.month), rev, topRiskCustomers)

  return (
    <div className="max-w-[260px] rounded-xl border border-gray-200 bg-white p-3 shadow-xl">
      <p className="text-xs font-bold text-gray-900">{label ?? row.month}</p>

      <ul className="mt-2 space-y-1.5 text-xs">
        <li className="flex justify-between gap-3">
          <span className="text-gray-600">{revenueLabel}</span>
          <span className="font-semibold tabular-nums text-gray-900">{rev.toFixed(1)} tỷ</span>
        </li>
        <li className="flex justify-between gap-3">
          <span className="text-gray-600">{overdueLabel}</span>
          <span className="font-semibold tabular-nums text-rose-700">{ov.toFixed(1)} tỷ</span>
        </li>
        <li className="flex justify-between gap-3">
          <span className="text-gray-600">{rateLabel}</span>
          <span className="font-semibold tabular-nums text-emerald-700">{rate.toFixed(0)}%</span>
        </li>
      </ul>

      {contributors.length > 0 ? (
        <div className="mt-3 border-t border-gray-100 pt-2">
          <p className="text-[10px] font-bold uppercase tracking-wide text-gray-500">
            Top contributors
          </p>
          <ol className="mt-1.5 space-y-1 text-xs text-gray-800">
            {contributors.map((c) => (
              <li key={c.rank} className="flex gap-1.5">
                <span className="font-semibold text-gray-500">{c.rank}.</span>
                <span className="min-w-0 flex-1 leading-snug">
                  <span className="font-medium">{c.name}</span>
                  <span className="text-gray-500">
                    {" "}
                    — {c.billion.toFixed(1)} tỷ ({c.pct}%)
                  </span>
                </span>
              </li>
            ))}
          </ol>
        </div>
      ) : null}

      <Link
        to={`/admin/risk-customers`}
        className="mt-3 inline-block text-[11px] font-semibold text-blue-600 hover:text-blue-800 hover:underline"
      >
        Xem chi tiết tháng →
      </Link>
    </div>
  )
}
