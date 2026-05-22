import { Line, LineChart, ResponsiveContainer } from "recharts"
import { Loader2 } from "lucide-react"
import { Link } from "react-router-dom"
import { cn } from "@/lib/utils"
import { useTopRisk } from "@/hooks/useDashboard"
import type { TopRiskCustomer } from "@/types/dashboard"

function fmtTy(value: number) {
  if (!value) return "0"
  if (Math.abs(value) >= 1e9) return `${(value / 1e9).toFixed(2)} tỷ`
  return `${(value / 1e6).toFixed(0)} triệu`
}

function riskGroupFromScore(score: number): { g: "A" | "B" | "C"; cls: string } {
  if (score >= 85) return { g: "C", cls: "bg-rose-100 text-rose-800 border-rose-200" }
  if (score >= 60) return { g: "B", cls: "bg-amber-100 text-amber-900 border-amber-200" }
  return { g: "A", cls: "bg-emerald-100 text-emerald-900 border-emerald-200" }
}

function MiniSpark({ customer, positiveIsGood }: { customer: TopRiskCustomer; positiveIsGood: boolean }) {
  const seed = customer.risk_score + customer.total_debt % 1000
  const pts = Array.from({ length: 8 }, (_, i) => ({
    i,
    v: 40 + (seed % 30) + i * (positiveIsGood ? -3 : 3) + (i % 3) * 2,
  }))
  const stroke = positiveIsGood ? "#10b981" : "#f43f5e"

  return (
    <div className="h-8 w-[72px]">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={pts} margin={{ top: 2, right: 0, left: 0, bottom: 2 }}>
          <Line type="monotone" dataKey="v" stroke={stroke} strokeWidth={1.5} dot={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

type Props = {
  limit?: number
}

export default function TopRiskTableCard({ limit = 5 }: Props) {
  const { data: customers, isLoading, isPending, isError } = useTopRisk(limit)

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm h-full">
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-base font-semibold text-gray-900">Top {limit} khách hàng rủi ro cao</h3>
        <Link
          to="/admin/risk-customers"
          className="text-xs font-semibold text-violet-700 hover:text-violet-900"
        >
          Xem tất cả
        </Link>
      </div>

      {(isLoading || isPending) && (
        <div className="flex items-center justify-center py-12 text-gray-500 text-sm gap-2">
          <Loader2 className="size-5 animate-spin" />
          Đang tải...
        </div>
      )}

      {isError && (
        <div className="py-8 text-center text-sm text-rose-600">Không tải được danh sách</div>
      )}

      {!isLoading && !isPending && !isError && (!customers || customers.length === 0) && (
        <div className="py-8 text-center text-sm text-gray-500">Chưa có dữ liệu</div>
      )}

      {customers && customers.length > 0 ? (
        <div className="overflow-x-auto rounded-lg border border-gray-100">
          <table className="w-full text-xs min-w-[640px]">
            <thead>
              <tr className="border-b border-gray-100 bg-slate-50/90 text-[10px] uppercase tracking-wide text-slate-600">
                <th className="py-2.5 px-2 text-left font-semibold">Khách hàng</th>
                <th className="py-2.5 px-2 text-left font-semibold">Nhóm</th>
                <th className="py-2.5 px-2 text-right font-semibold">Công nợ</th>
                <th className="py-2.5 px-2 text-right font-semibold">Quá hạn</th>
                <th className="py-2.5 px-2 text-right font-semibold">% QH</th>
                <th className="py-2.5 px-2 text-center font-semibold">Xu hướng</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-50">
              {customers.map((c) => {
                const grp = riskGroupFromScore(c.risk_score)
                const hasWarning = !!c.data_quality_warning
                const overdueDebt = c.overdue_debt ?? 0
                const ratio = (!hasWarning && c.total_debt > 0) ? (overdueDebt / c.total_debt) * 100 : 0
                const positiveIsGood = c.risk_score < 70

                return (
                  <tr key={c.customer_id} className="hover:bg-slate-50/50">
                    <td className="py-2.5 px-2">
                      <p className="font-semibold text-gray-900 line-clamp-2">{c.name}</p>
                      <p className="text-[10px] text-gray-400">{c.customer_id}</p>
                    </td>
                    <td className="py-2.5 px-2">
                      <span
                        className={cn(
                          "inline-flex size-7 items-center justify-center rounded-full border text-[11px] font-bold",
                          grp.cls
                        )}
                      >
                        {grp.g}
                      </span>
                    </td>
                    <td className="py-2.5 px-2 text-right font-semibold tabular-nums text-gray-900 whitespace-nowrap">
                      {hasWarning
                        ? <span className="text-[10px] font-semibold text-amber-600">Cần kiểm tra</span>
                        : fmtTy(c.total_debt)}
                    </td>
                    <td className="py-2.5 px-2 text-right font-medium tabular-nums text-rose-700 whitespace-nowrap">
                      {hasWarning ? "—" : fmtTy(overdueDebt)}
                    </td>
                    <td className="py-2.5 px-2 text-right tabular-nums text-gray-700">
                      {hasWarning ? "—" : (ratio >= 100 ? "—" : `${ratio.toFixed(1)}%`)}
                    </td>
                    <td className="py-2.5 px-2">
                      <div className="flex justify-center">
                        <MiniSpark customer={c} positiveIsGood={positiveIsGood} />
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  )
}
