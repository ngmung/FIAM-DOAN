import { Loader2, BarChart3 } from "lucide-react"
import { useRiskExplain } from "@/hooks/useDashboard"

function impactLabel(score: number): { text: string; badgeClass: string } {
  const s = Math.round(score)
  if (s >= 85) return { text: "Rất cao", badgeClass: "bg-rose-100 text-rose-800 border-rose-200/80" }
  if (s >= 70) return { text: "Cao", badgeClass: "bg-amber-100 text-amber-800 border-amber-200/80" }
  if (s >= 50) return { text: "Trung bình", badgeClass: "bg-sky-100 text-sky-800 border-sky-200/80" }
  return { text: "Thấp", badgeClass: "bg-slate-100 text-slate-700 border-slate-200/80" }
}

type Props = {
  /** Khi có mã KH — API trả thêm thang yếu tố theo khách (global vẫn có). */
  highlightCustomerId?: string | null
  className?: string
}

export default function RiskExplainPanel({ highlightCustomerId, className }: Props) {
  const { data, isPending, isError, error } = useRiskExplain(highlightCustomerId)

  if (isPending) {
    return (
      <div
        className={`rounded-xl border border-gray-200 bg-white p-8 flex items-center justify-center gap-2 text-sm text-gray-500 ${className ?? ""}`}
      >
        <Loader2 className="w-5 h-5 animate-spin text-blue-600" />
        Đang phân tích yếu tố rủi ro…
      </div>
    )
  }

  if (isError || !data) {
    return (
      <div
        className={`rounded-xl border border-rose-200 bg-rose-50/80 p-4 text-sm text-rose-800 ${className ?? ""}`}
      >
        {error instanceof Error ? error.message : "Không tải được yếu tố rủi ro."}
      </div>
    )
  }

  const drivers = data.drivers_global ?? []
  const cust = data.customer

  return (
    <div
      className={`rounded-xl border border-gray-200 bg-white overflow-hidden ${className ?? ""}`}
    >
      <div className="px-4 py-3 border-b border-gray-100 bg-gray-50/80 flex items-start gap-2">
        <BarChart3 className="w-4 h-4 text-violet-600 mt-0.5 shrink-0" />
        <div>
          <h3 className="text-sm font-semibold text-gray-900">Yếu tố rủi ro chính</h3>
          <p className="text-xs text-gray-500 mt-0.5 leading-relaxed">
            So sánh nhóm cần ưu tiên với nhóm ổn định trên mart — hỗ trợ quyết định thu hồi.
          </p>
        </div>
      </div>

      <div className="p-4 space-y-4">
        {drivers.length === 0 ? (
          <p className="text-sm text-gray-500">Chưa đủ dữ liệu để suy ra driver toàn cục.</p>
        ) : (
          <ul className="space-y-3">
            {drivers.map((d, i) => {
              const lvl = impactLabel(d.impact_score)
              return (
              <li key={`${d.factor}-${i}`} className="text-sm">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="font-medium text-gray-900">{d.factor}</span>
                  <span
                    className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border tabular-nums ${lvl.badgeClass}`}
                  >
                    Mức ảnh hưởng: {lvl.text}
                  </span>
                </div>
                <div className="mt-1 h-1.5 rounded-full bg-gray-100 overflow-hidden">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-violet-500 to-blue-500"
                    style={{ width: `${Math.min(100, d.impact_score)}%` }}
                  />
                </div>
                <p className="text-xs text-gray-600 mt-1.5 leading-relaxed">{d.summary}</p>
              </li>
              )
            })}
          </ul>
        )}

        {cust ? (
          <div className="rounded-lg border border-gray-100 bg-slate-50/80 p-3 space-y-2">
            <p className="text-xs font-semibold text-gray-800">
              {cust.name}{" "}
              <span className="font-normal text-gray-500">
                ({cust.customer_id}) · điểm {cust.risk_score}
              </span>
            </p>
            <p className="text-xs text-gray-600 leading-relaxed">{cust.caption}</p>
            <div className="space-y-2 pt-1">
              {(cust.factors ?? []).map((f) => (
                <div key={f.label}>
                  <div className="flex justify-between text-[11px] text-gray-600">
                    <span>{f.label}</span>
                    <span className="tabular-nums text-gray-500">{f.value_hint}</span>
                  </div>
                  <div className="mt-0.5 h-1.5 rounded bg-gray-200 overflow-hidden">
                    <div
                      className="h-full rounded bg-sky-500"
                      style={{ width: `${Math.min(100, f.bar)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : highlightCustomerId ? (
          <p className="text-xs text-amber-800 bg-amber-50 border border-amber-100 rounded-lg px-3 py-2">
            Không tìm thấy khách <code className="text-[11px]">{highlightCustomerId}</code> trong mart mới
            nhất.
          </p>
        ) : null}
      </div>
    </div>
  )
}
