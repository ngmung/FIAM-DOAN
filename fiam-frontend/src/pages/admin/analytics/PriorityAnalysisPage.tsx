import { useState } from "react"
import { Link } from "react-router-dom"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { AnalysisStepTitle } from "@/components/analytics/AnalysisStepTitle"
import { AnalysisToolbar } from "@/components/analytics/AnalysisToolbar"
import { periodToMonths, type AnalysisPeriodLabel } from "@/components/analytics/analysisPeriod"
import TasksPanel, { type WorkspaceToolbarStatusFilter } from "@/components/dashboard/TasksPanel"
import { Button } from "@/components/ui/button"

/**
 * Follow-up — `TasksPanel` chế độ phân tích (KPI mart, lọc toolbar).
 * Việc cần làm (`/admin/actions/tasks`) dùng `workspacePurpose="inbox"` — cùng API nhưng KPI và lọc khác.
 */
export default function PriorityAnalysisPage() {
  const [period, setPeriod] = useState<AnalysisPeriodLabel>("6 tháng gần nhất")
  const [statusF, setStatusF] = useState<WorkspaceToolbarStatusFilter>("ALL")

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Phân tích" }, { label: "Follow-up" }]}
      title={<AnalysisStepTitle step={4} title="Follow-up" hideStepBadge />}
      subtitle="Chăm sóc & thu hồi — mart rủi ro, SLA và các lần chạm khách (khác inbox Việc cần làm)."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <AnalysisToolbar
            period={period}
            onPeriodChange={setPeriod}
            extraSelect={{
              value: statusF,
              onChange: (v) => setStatusF(v as WorkspaceToolbarStatusFilter),
              options: [
                { value: "ALL", label: "Tất cả trạng thái" },
                { value: "PENDING", label: "Chờ xử lý" },
                { value: "OVERDUE", label: "Quá hạn" },
              ],
            }}
          />
          <Button variant="default" size="sm" className="h-8 text-xs font-semibold bg-slate-900 text-white hover:bg-slate-800" asChild>
            <Link to="/admin">AI Command Center</Link>
          </Button>
        </div>
      }
    >
      <div className="w-full min-w-0 space-y-3">
        <TasksPanel
          layout="workspace"
          limit={60}
          workspacePurpose="followup"
          analyticsToolbarFilter={statusF}
          analyticsScopeLabel={`Chuỗi hiển thị ${periodToMonths(period)} tháng (toolbar)`}
          workspaceShowAutomationStrip={false}
        />
        <p className="text-[11px] text-slate-500">
          Xử lý nhiệm vụ dạng bảng đầy đủ:{" "}
          <Link to="/admin/actions/tasks" className="font-medium text-blue-700 hover:underline">
            Việc cần làm
          </Link>
          .
        </p>
      </div>
    </ErpWorkbenchShell>
  )
}
