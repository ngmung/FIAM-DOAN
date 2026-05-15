import { Link } from "react-router-dom"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import CommandOverviewSection from "@/components/dashboard/CommandOverviewSection"

/** Tổng quan điều hành — mục đầu menu, số liệu từ KPI + customer-directory + reminder-calendar + cashflow. */
export default function CommandOverviewPage() {
  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Tổng quan" }]}
      title="Tổng quan điều hành"
      subtitleFullWidth
      subtitle="Today focus và chỉ số chính đồng bộ API mart (/kpi, /customer-directory, /reminder-calendar, /cashflow-forecast)."
      actions={
        <Button variant="default" size="sm" className="text-xs" asChild>
          <Link to="/admin">Command Center đầy đủ</Link>
        </Button>
      }
    >
      <div className="w-full min-w-0 max-w-none space-y-8 rounded-xl border border-slate-200 bg-white p-4 shadow-sm sm:p-6">
        <CommandOverviewSection showLinkToCommand={false} className="w-full min-w-0" />
        <div className="grid w-full min-w-0 grid-cols-1 gap-3 border-t border-slate-200 pt-6 sm:grid-cols-3">
          <Button
            variant="outline"
            size="lg"
            className="h-12 w-full justify-center text-xs font-bold uppercase tracking-wide"
            asChild
          >
            <Link to="/admin/accounting/receivables">Danh sách khách hàng</Link>
          </Button>
          <Button
            variant="outline"
            size="lg"
            className="h-12 w-full justify-center text-xs font-bold uppercase tracking-wide"
            asChild
          >
            <Link to="/admin/actions/tasks">Việc cần làm</Link>
          </Button>
          <Button
            variant="outline"
            size="lg"
            className="h-12 w-full justify-center text-xs font-bold uppercase tracking-wide"
            asChild
          >
            <Link to="/admin/analytics/debt">Công nợ phải thu</Link>
          </Button>
        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
