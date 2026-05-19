import { cn } from "@/lib/utils"
import type {
  CashflowForecastData,
  DebtDistributionResponse,
  KPIData,
  TaskItem,
  TopRiskCustomer,
} from "@/types/dashboard"

export type AlertSeverity = "Cao" | "Trung bình" | "Thấp"

function parseOverduePct(kpi: KPIData): number {
  const m = String(kpi.overdue_rate.value).replace("%", "").match(/^-?[\d.]+/)
  return m ? parseFloat(m[0]) : 0
}

function computeSeverity(kpi: KPIData, nhomCPct: number): AlertSeverity {
  const debtT = kpi.debt.trend
  const ov = parseOverduePct(kpi)
  const hr = Number(kpi.high_risk_count.value)
  if (debtT > 25 || ov > 30 || hr > 15 || nhomCPct > 45) return "Cao"
  if (debtT > 10 || ov > 15 || hr > 5 || nhomCPct > 30) return "Trung bình"
  return "Thấp"
}

function shortenName(name: string, max = 42) {
  const t = name.trim()
  return t.length > max ? t.slice(0, max) + "…" : t
}

type Props = {
  kpi: KPIData
  tasks: TaskItem[] | undefined
  forecast: CashflowForecastData | undefined
  topCustomers: TopRiskCustomer[] | undefined
  distribution: DebtDistributionResponse | undefined
}

export default function CommandBriefing({
  kpi,
  tasks,
  forecast,
  topCustomers,
  distribution,
}: Props) {
  const nhomC = distribution?.data?.find((s) => s.name === "Nhóm C")
  const nhomCPct = nhomC?.percent ?? 0
  const severity = computeSeverity(kpi, nhomCPct)

  const debtTrend = kpi.debt.trend
  const canCompare = kpi.meta?.can_compare === true
  const compLabel = kpi.meta?.prev_month ? `so với ${kpi.meta.prev_month}` : null
  const headline = canCompare && compLabel
    ? `Công nợ phải thu ${debtTrend >= 0 ? "tăng" : "giảm"} ${Math.abs(debtTrend).toFixed(1)}% ${compLabel}, nhóm rủi ro cao (Nhóm C) chiếm ${nhomCPct.toFixed(1)}% tổng công nợ.`
    : `Nhóm rủi ro cao (Nhóm C) chiếm ${nhomCPct.toFixed(1)}% tổng công nợ — tổng hợp từ dữ liệu năm ${kpi.meta?.year ?? 2025}.`

  const top3 = (topCustomers ?? []).slice(0, 3)
  const cause =
    top3.length >= 2
      ? `${top3.length} khách hàng lớn đóng góp phần lớn công nợ quá hạn: ${top3.map((c) => shortenName(c.name, 28)).join(" · ")}.`
      : "Cần bổ sung dữ liệu để xác định cụ thể các khách dẫn đầu dư nợ và quá hạn."

  const nTask = tasks?.length ?? 0
  const action = `Giao kế toán xử lý ${nTask || "các"} việc trong hôm nay, ưu tiên 3 khách hàng có công nợ lớn nhất.`

  const fc = forecast?.total_billion
  const impact =
    fc != null
      ? `Nếu xử lý hiệu quả top 3 khách hàng, dòng tiền 30 ngày tới có thể cải thiện rõ rệt (dự báo hiện tại ~${fc.toFixed(2)} tỷ, độ tin cậy ${forecast?.confidence ?? "—"}%).`
      : "Xử lý sớm các khách hàng rủi ro cao có thể giảm áp lực dư nợ quá hạn trong kỳ tới."

  const severityStyle = {
    Cao: "bg-rose-100 text-rose-800 border-rose-200",
    "Trung bình": "bg-amber-100 text-amber-900 border-amber-200",
    Thấp: "bg-emerald-100 text-emerald-900 border-emerald-200",
  }[severity]

  const cells = [
    {
      title: "Mức cảnh báo",
      body: (
        <div>
          <span
            className={cn(
              "inline-block text-xs font-bold px-2 py-1 rounded border",
              severityStyle
            )}
          >
            {severity}
          </span>
          <p className="text-xs text-gray-700 mt-2 leading-relaxed">{headline}</p>
        </div>
      ),
    },
    {
      title: "Nguyên nhân chính",
      body: <p className="text-xs text-gray-700 leading-relaxed">{cause}</p>,
    },
    {
      title: "Hành động ưu tiên",
      body: <p className="text-xs text-gray-700 leading-relaxed">{action}</p>,
    },
    {
      title: "Tác động kỳ vọng",
      body: <p className="text-xs text-gray-700 leading-relaxed">{impact}</p>,
    },
  ]

  return (
    <div className="rounded-xl border border-slate-300 bg-gradient-to-b from-slate-50 to-white shadow-sm overflow-hidden">
      <div className="px-4 py-2.5 border-b border-slate-200 bg-slate-100/80 flex items-center gap-2">
        <span className="text-[11px] font-bold uppercase tracking-wider text-slate-700">
          Command Briefing hôm nay
        </span>
        <span className="text-[10px] text-slate-500 hidden sm:inline">
          — Tóm tắt điều hành theo dữ liệu cập nhật gần nhất
        </span>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 divide-y md:divide-y-0 md:divide-x divide-slate-200">
        {cells.map((c) => (
          <div key={c.title} className="p-3.5 sm:p-4 min-h-[120px]">
            <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 mb-2">
              {c.title}
            </div>
            {c.body}
          </div>
        ))}
      </div>
    </div>
  )
}
