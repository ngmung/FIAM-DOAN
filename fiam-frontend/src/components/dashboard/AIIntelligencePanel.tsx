import { BrainCircuit } from "lucide-react"
import AIInsightPanel from "@/components/dashboard/AIInsightPanel"
import RevenueForecastWidget from "@/components/dashboard/RevenueForecastWidget"

type Props = {
  /**
   * "full" (default): 2-col — AIInsightPanel (trái) + RevenueForecastWidget (phải).
   * "insight-only": chỉ hiển thị AIInsightPanel, không duplicate RevenueForecastWidget
   *   khi widget đó đã có trên dashboard.
   */
  mode?: "full" | "insight-only"
}

export default function AIIntelligencePanel({ mode = "full" }: Props) {
  return (
    <div className="rounded-2xl border border-gray-100 bg-white overflow-hidden shadow-sm">
      <div className="px-5 py-4 border-b border-gray-50 bg-gradient-to-r from-indigo-50/60 via-white to-violet-50/40 flex items-start gap-3">
        <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-violet-500 to-indigo-600 flex items-center justify-center shrink-0 shadow-sm">
          <BrainCircuit className="w-4 h-4 text-white" />
        </div>
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-gray-900 tracking-tight">
            Trung tâm phân tích AI
          </h2>
          <p className="text-[11px] text-gray-400 mt-0.5 leading-relaxed">
            Phân tích rủi ro khách hàng và dự báo doanh thu 30 ngày từ AI engine.
          </p>
        </div>
      </div>

      {mode === "insight-only" ? (
        <div className="p-4 sm:p-5">
          <AIInsightPanel variant="embedded" />
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 lg:divide-x divide-gray-100">
          <div className="p-4 sm:p-5 min-h-0">
            <AIInsightPanel variant="embedded" />
          </div>
          <div className="p-4 sm:p-5 min-h-0 border-t border-gray-50 lg:border-t-0">
            <RevenueForecastWidget variant="embedded" chartHeightClass="h-44" />
          </div>
        </div>
      )}
    </div>
  )
}
