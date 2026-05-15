import { BrainCircuit } from "lucide-react"
import AIInsightPanel from "@/components/dashboard/AIInsightPanel"
import CashflowForecast from "@/components/dashboard/CashflowForecast"

/**
 * Gộp Insight + Dự báo dòng tiền một hàng — giảm chiều cao trang Command Center.
 */
export default function AIIntelligencePanel() {
  return (
    <div className="rounded-xl border border-gray-200 bg-white overflow-hidden shadow-sm">
      <div className="px-4 py-3 border-b border-gray-100 bg-gradient-to-r from-slate-50 via-white to-violet-50/50 flex items-start gap-3">
        <div className="w-9 h-9 rounded-lg bg-gradient-to-br from-violet-500 to-blue-600 flex items-center justify-center shrink-0">
          <BrainCircuit className="w-4 h-4 text-white" />
        </div>
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-gray-900 tracking-tight">AI Intelligence Panel</h2>
          <p className="text-xs text-gray-500 mt-0.5 leading-relaxed">
            Tóm tắt vận hành từ dữ liệu mart và dự báo dòng tiền 30 ngày (kèm phạm vi tin cậy).
          </p>
        </div>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 lg:divide-x divide-gray-100">
        <div className="p-3 sm:p-4 min-h-0">
          <AIInsightPanel variant="embedded" />
        </div>
        <div className="p-3 sm:p-4 min-h-0 border-t border-gray-100 lg:border-t-0">
          <CashflowForecast variant="embedded" chartHeightClass="h-44" />
        </div>
      </div>
    </div>
  )
}
