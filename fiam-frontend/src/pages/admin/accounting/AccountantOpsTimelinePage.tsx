import { Link } from "react-router-dom"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import ActivityTimelineCard from "@/components/dashboard/ActivityTimelineCard"
import AiContextBar from "@/components/dashboard/AiContextBar"

/** Timeline vận hành — upload, AI, reminder, task (API activity-timeline). */
export default function AccountantOpsTimelinePage() {
  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Kế toán" }, { label: "Timeline & hoạt động" }]}
      title="Timeline & hoạt động"
      subtitle="Theo dõi upload dữ liệu, phân tích AI, reminder, cập nhật task và thao tác kế toán."
      actions={
        <Link to="/admin/accounting">
          <Button type="button" size="sm" variant="outline" className="text-xs">
            ← Dashboard kế toán
          </Button>
        </Link>
      }
    >
      <div className="max-w-3xl space-y-4">
        <AiContextBar scopeHint="Nguồn GET /dashboard/activity-timeline — góc nhìn vận hành thu hồi." />
        <ActivityTimelineCard limit={24} />
      </div>
    </ErpWorkbenchShell>
  )
}
