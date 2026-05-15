import { Link } from "react-router-dom"
import { useState } from "react"
import { Mail, MoreHorizontal, Plus, TableProperties } from "lucide-react"
import TasksPanel from "@/components/dashboard/TasksPanel"
import AlertHistory from "@/components/dashboard/AlertHistory"
import AIInsightPanel from "@/components/dashboard/AIInsightPanel"
import PrioritySuggestionsPage from "@/pages/admin/PrioritySuggestionsPage"
import CashflowForecast from "@/components/dashboard/CashflowForecast"
import ScenarioSimulationPanel from "@/components/dashboard/ScenarioSimulationPanel"
import AiContextBar from "@/components/dashboard/AiContextBar"
import AICopilotBox from "@/components/dashboard/AICopilotBox"
import { ErpContentCard, ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { useCreateRecoveryTasks, useExportSummaryCsv } from "@/hooks/useDashboard"
import { DASHBOARD_PRIMARY_YEAR } from "@/config/dashboardDataScope"

import ReminderCalendarPage from "@/pages/admin/ReminderCalendarPage"

export { DataIngestionPage } from "./DataIngestionPage"
export { DataUploadPage } from "./DataUploadPage"
export { DataStatusPage } from "./DataStatusPage"
export { AdminUsersPage } from "./AdminUsersPage"
export { AdminPermissionsPage } from "./AdminPermissionsPage"
export { AdminSettingsPage } from "./AdminSettingsPage"
export { ClientCompaniesPage } from "./ClientCompaniesPage"

export { default as AnalyticsRevenuePage } from "./analytics/RevenueAnalysisPage"
export { default as AnalyticsDebtPage } from "./analytics/DebtAnalysisPage"
export { default as AnalyticsPriorityPage } from "./analytics/PriorityAnalysisPage"
export { default as AnalyticsSegmentPage } from "./analytics/SegmentAnalysisPage"

function BackToDashboard() {
  return (
    <Link
      to="/admin"
      className="inline-flex items-center gap-2 px-3 py-2 text-xs font-medium rounded border border-gray-300 bg-white text-gray-700 shadow-sm hover:bg-gray-50"
    >
      AI Command Center
    </Link>
  )
}

export function TasksFullPage() {
  const recovery = useCreateRecoveryTasks()
  const exportCsv = useExportSummaryCsv()
  const [toast, setToast] = useState<string | null>(null)
  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Công việc" }, { label: "Việc cần làm" }]}
      title="Việc cần làm"
      subtitle="Tập trung vào các tác vụ thu hồi hiệu quả — hàng đợi, SLA và chi tiết khách gắn dữ liệu mart thực tế."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            className="text-xs gap-1.5 normal-case font-semibold tracking-normal"
            disabled={recovery.isPending}
            onClick={() => {
              setToast(null)
              recovery.mutate(5, {
                onSuccess: (d) => setToast(`Đã tạo ${d.count} việc từ top risk (API).`),
                onError: () => setToast("Không chạy batch được."),
              })
            }}
          >
            <Plus className="w-4 h-4" />
            {recovery.isPending ? "Đang tạo…" : "Tạo việc (AI)"}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="text-xs gap-1.5 normal-case font-semibold tracking-normal"
            onClick={() =>
              window.alert(
                "Gửi email hàng loạt — sẽ kết nối mẫu merge và log API khi triển khai. Hiện dùng \"Gửi email\" từng dòng trong bảng."
              )
            }
          >
            <Mail className="w-4 h-4" />
            Gửi email hàng loạt
          </Button>
          <Button
            type="button"
            size="sm"
            variant="secondary"
            className="text-xs gap-1.5 normal-case font-semibold tracking-normal"
            disabled={exportCsv.isPending}
            onClick={() => {
              setToast(null)
              exportCsv.mutate(undefined, {
                onSuccess: () => setToast("Đã xuất CSV — kiểm tra thư mục tải về."),
                onError: () => setToast("Không xuất được file. Thử lại sau."),
              })
            }}
          >
            <TableProperties className="w-4 h-4" />
            {exportCsv.isPending ? "Đang xuất…" : "Xuất CSV"}
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="text-xs px-2.5"
                aria-label="Thêm"
              >
                <MoreHorizontal className="w-4 h-4" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-52">
              <DropdownMenuItem asChild>
                <Link to="/admin">AI Command Center</Link>
              </DropdownMenuItem>
              <DropdownMenuItem asChild>
                <Link to="/admin/analytics/priority">Follow-up</Link>
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      }
    >
      <div className="w-full min-w-0 space-y-3">
        {toast ? (
          <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-100 rounded-lg px-3 py-2">
            {toast}
          </p>
        ) : null}
        <TasksPanel layout="workspace" limit={50} workspacePurpose="inbox" workspaceShowAutomationStrip={false} />
      </div>
    </ErpWorkbenchShell>
  )
}

export function SuggestionsFullPage() {
  return <PrioritySuggestionsPage />
}

export function AlertsFullPage() {
  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "AI" }, { label: "Cảnh báo & khuyến nghị" }]}
      title="Cảnh báo & khuyến nghị"
      subtitle="Trung tâm enterprise — lọc, trạng thái xử lý và phân trang."
      actions={<BackToDashboard />}
      constrainPage="max-w-none"
      subtitleFullWidth
    >
      <div className="w-full max-w-none min-w-0 space-y-3">
        <AiContextBar scopeHint="luồng cảnh báo theo mart công ty" />
        <AlertHistory variant="page" />
      </div>
    </ErpWorkbenchShell>
  )
}

export function CopilotFullPage() {
  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "AI" }, { label: "Copilot" }]}
      title="AI Copilot"
      subtitle="Hỏi đáp có khung lý luận, Quick Stats và hành động — gắn mart đã tải."
      subtitleFullWidth
      actions={<BackToDashboard />}
      constrainPage="max-w-[min(100%,88rem)]"
    >
      <div className="w-full space-y-4 min-w-0">
        <AiContextBar
          scopeHint={`Copilot · năm ${DASHBOARD_PRIMARY_YEAR}`}
          className="shadow-[0_2px_12px_-4px_rgba(15,23,42,.08)] ring-1 ring-violet-100/90 rounded-xl"
        />
        <AICopilotBox mode="admin"  dashboardYear={DASHBOARD_PRIMARY_YEAR} showContextBar={false} useLLM={true}  />
      </div>
    </ErpWorkbenchShell>
  )
}

export function AITimelinePage() {
  return <ReminderCalendarPage />
}

export function SimulationPage() {
  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "AI" }, { label: "Simulation" }]}
      title="Simulation"
      subtitle="What-if — so sánh baseline và kịch bản; giải thích tác động (POST /dashboard/simulation)."
      actions={<BackToDashboard />}
    >
      <div className="max-w-6xl space-y-3">
        <ScenarioSimulationPanel showContextBar />
      </div>
    </ErpWorkbenchShell>
  )
}

export { ProfilePage } from "./ProfilePage"

export function SystemPlaceholder({ title, hint }: { title: string; hint: string }) {
  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Hệ thống" }, { label: title }]}
      title={title}
      subtitle="Chức năng cấp SuperAdmin — mô tả và API sẽ bổ sung sau."
      actions={<BackToDashboard />}
    >
      <ErpContentCard className="max-w-3xl border-amber-200 bg-amber-50/50">
        <p className="text-sm text-amber-950 leading-relaxed">{hint}</p>
      </ErpContentCard>
    </ErpWorkbenchShell>
  )
}

export function MonitorInsightsPage() {
  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Giám sát" }, { label: "AI & Insight" }]}
      title="AI & Insight (hệ thống)"
      subtitle="Góc nhìn tổng hợp — dành cho SuperAdmin; dashboard widget theo dữ liệu một công ty."
      actions={<BackToDashboard />}
    >
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 max-w-6xl">
        <AIInsightPanel />
        <AlertHistory variant="widget" />
      </div>
    </ErpWorkbenchShell>
  )
}

export function CombinedForecastPage() {
  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Giám sát" }, { label: "Benchmark & dự báo" }]}
      title="Benchmark & dự báo"
      subtitle="Dự báo dòng tiền 30 ngày từ API; mở rộng so sánh đa công ty khi có backend."
      actions={<BackToDashboard />}
    >
      <div className="max-w-4xl space-y-4">
        <CashflowForecast />
      </div>
    </ErpWorkbenchShell>
  )
}
