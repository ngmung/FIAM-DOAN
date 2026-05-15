import { Link } from "react-router-dom"
import { Bot, Bell, Lightbulb, LineChart } from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import AICopilotBox from "@/components/dashboard/AICopilotBox"
import AIInsightPanel from "@/components/dashboard/AIInsightPanel"
import AlertHistory from "@/components/dashboard/AlertHistory"
import AiContextBar from "@/components/dashboard/AiContextBar"
import { DASHBOARD_PRIMARY_YEAR } from "@/config/dashboardDataScope"

/** Hub AI hỗ trợ thu hồi — copilot, insight, cảnh báo, liên kết simulation. */
export default function AccountantAiHubPage() {
  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Kế toán" }, { label: "AI thu hồi" }]}
      title="AI hỗ trợ xử lý công nợ"
      subtitle="Phát hiện rủi ro, ưu tiên thu hồi, gợi ý hành động và Copilot hỏi đáp trên mart."
      actions={
        <Link to="/admin/accounting">
          <Button type="button" size="sm" variant="outline" className="text-xs">
            ← Dashboard kế toán
          </Button>
        </Link>
      }
    >
      <div className="max-w-6xl space-y-6">
        <AiContextBar
          scopeHint={`Copilot & insight gắn mart năm ${DASHBOARD_PRIMARY_YEAR} — tập trung thu hồi.`}
        />

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <Link
            to="/admin/analytics/priority"
            className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm hover:border-teal-200 transition-colors"
          >
            <LineChart className="size-5 text-teal-600 mb-2" />
            <p className="text-sm font-semibold text-gray-900">Ưu tiên thu hồi</p>
            <p className="text-xs text-gray-500 mt-1">Phân tích ưu tiên đa tiêu chí.</p>
          </Link>
          <Link
            to="/admin/ai/alerts"
            className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm hover:border-amber-200 transition-colors"
          >
            <Bell className="size-5 text-amber-600 mb-2" />
            <p className="text-sm font-semibold text-gray-900">Cảnh báo chi tiết</p>
            <p className="text-xs text-gray-500 mt-1">Trang cảnh báo đầy đủ (chung tenant).</p>
          </Link>
          <Link
            to="/admin/actions/suggestions"
            className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm hover:border-violet-200 transition-colors"
          >
            <Lightbulb className="size-5 text-violet-600 mb-2" />
            <p className="text-sm font-semibold text-gray-900">Engine gợi ý</p>
            <p className="text-xs text-gray-500 mt-1">Insight engine deep-dive.</p>
          </Link>
        </div>

        <div className="rounded-xl border border-violet-100 bg-gradient-to-br from-violet-50/80 to-white p-4 shadow-sm">
          <div className="flex items-center gap-2 mb-3">
            <Bot className="size-5 text-violet-600" />
            <h3 className="text-sm font-bold text-gray-900">AI Copilot</h3>
          </div>
          <AICopilotBox  dashboardYear={DASHBOARD_PRIMARY_YEAR} showContextBar={false}  useLLM={true} mode="accountant" />
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div>
            <h3 className="text-xs font-bold uppercase text-gray-500 mb-2">Insight tóm tắt</h3>
            <AIInsightPanel variant="embedded" />
          </div>
          <div>
            <h3 className="text-xs font-bold uppercase text-gray-500 mb-2">Cảnh báo gần đây</h3>
            <AlertHistory variant="widget" />
          </div>
        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
