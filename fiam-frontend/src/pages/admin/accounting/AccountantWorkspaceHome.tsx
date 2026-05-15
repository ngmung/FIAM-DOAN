import { useMemo } from "react"
import { Link } from "react-router-dom"
import {
  ClipboardList,
  ListFilter,
  TrendingUp,
  Wallet,
  AlertTriangle,
  Shield,
  Loader2,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import KPICard from "@/components/dashboard/KPICard"
import TopRiskCustomers from "@/components/dashboard/TopRiskCustomers"
import TasksPanel from "@/components/dashboard/TasksPanel"
import AlertHistory from "@/components/dashboard/AlertHistory"
import AIInsightPanel from "@/components/dashboard/AIInsightPanel"
import PriorityActionStrip from "@/components/dashboard/PriorityActionStrip"
import TenantActivationEmptyState from "@/components/dashboard/TenantActivationEmptyState"
import AiContextBar from "@/components/dashboard/AiContextBar"
import { useKPI, useTopRisk } from "@/hooks/useDashboard"
import { useTenantStatus } from "@/hooks/useTenantStatus"
import { useAuthStore } from "@/stores/authStore"
import { DASHBOARD_PRIMARY_YEAR, getComparisonMode } from "@/config/dashboardDataScope"

/** Dashboard “Hôm nay kế toán cần làm gì?” — workspace thu hồi & vận hành công nợ. */
export default function AccountantWorkspaceHome() {
  const user = useAuthStore((s) => s.user)
  const tenantQuery = useTenantStatus(true)
  const { data: kpi, isPending: kpiPending } = useKPI()
  const { data: topRisk5 } = useTopRisk(5)

  const comparisonMode = getComparisonMode()
  const debtCompare =
    comparisonMode === "yoy" ? "so với cùng kỳ 2025" : "so với kỳ liền trước"

  const highRiskDelta = useMemo(() => {
    if (!kpi) return 0
    const sp = kpi.high_risk_count.sparkline
    if (!sp || sp.length < 2) return 0
    return Math.round(sp[sp.length - 1] - sp[sp.length - 2])
  }, [kpi])

  if (tenantQuery.isLoading) {
    return (
      <TenantActivationEmptyState
        tenant={undefined}
        isLoading
        companyName={user?.company}
        companyId={user?.company_id}
      />
    )
  }
  const t = tenantQuery.data
  if (tenantQuery.isError || !t || t.tenant_status !== "ACTIVE") {
    return (
      <TenantActivationEmptyState
        tenant={t ?? undefined}
        isLoading={false}
        companyName={user?.company}
        companyId={user?.company_id}
      />
    )
  }

  return (
    <ErpWorkbenchShell
  breadcrumbs={[{ label: "Kế toán FIAM" }, { label: "Công việc hôm nay" }]}
  title="Dashboard công việc hàng ngày"
  subtitle="Debt Collection & Financial Operations — ưu tiên công nợ quá hạn, task được giao, KPI thu hồi và cảnh báo AI."
  constrainPage="max-w-none"
  subtitleFullWidth
  actions={
        <div className="flex flex-wrap items-center gap-2">
          <Link to="/admin/accounting/receivables">
            <Button type="button" size="sm" variant="outline" className="text-xs gap-1.5">
              <ListFilter className="size-3.5" />
              Danh sách công nợ
            </Button>
          </Link>
          <Link to="/admin/actions/tasks">
            <Button type="button" size="sm" className="text-xs gap-1.5 bg-teal-600 hover:bg-teal-700">
              <ClipboardList className="size-3.5" />
              Việc cần làm
            </Button>
          </Link>
        </div>
      }
    >
      <div className="w-full max-w-none min-w-0 space-y-4">
        <AiContextBar
          className="rounded-xl border border-teal-100 bg-teal-50/50 px-3 py-2"
          scopeHint={`Phạm vi mart năm ${DASHBOARD_PRIMARY_YEAR} — tập trung xử lý thu hồi trong ngày.`}
        />

        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
          {kpiPending || !kpi ? (
            <div className="col-span-full flex items-center justify-center gap-2 rounded-xl border border-gray-200 bg-white py-12 text-sm text-gray-500">
              <Loader2 className="size-5 animate-spin text-teal-600" />
              Đang tải KPI thu hồi…
            </div>
          ) : (
            <>
              <KPICard
                icon={Wallet}
                iconColor="violet"
                label="Công nợ phải thu"
                value={String(kpi.debt.value)}
                trendValue={kpi.debt.trend}
                trendLabel={debtCompare}
                positiveIsGood={false}
                sparklineData={kpi.debt.sparkline}
              />
              <KPICard
                icon={AlertTriangle}
                iconColor="amber"
                label="Tỷ lệ quá hạn"
                value={String(kpi.overdue_rate.value)}
                trendValue={kpi.overdue_rate.trend}
                trendMode="ppt"
                trendLabel={debtCompare}
                positiveIsGood={false}
                sparklineData={kpi.overdue_rate.sparkline}
              />
              <KPICard
                icon={Shield}
                iconColor="rose"
                label="KH rủi ro cao"
                value={String(kpi.high_risk_count.value)}
                trendValue={kpi.high_risk_count.trend}
                trendMode="count_delta"
                countDelta={highRiskDelta}
                trendLabel={debtCompare}
                positiveIsGood={false}
                sparklineData={kpi.high_risk_count.sparkline}
              />
              <KPICard
                icon={TrendingUp}
                iconColor="sky"
                label="Dự phòng / tổn thất (EL)"
                value={String(kpi.expected_loss.value)}
                trendValue={kpi.expected_loss.trend}
                trendLabel={debtCompare}
                positiveIsGood={false}
                sparklineData={kpi.expected_loss.sparkline}
              />
            </>
          )}
        </div>

        <PriorityActionStrip variant="command" customers={topRisk5} />

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="space-y-2">
            <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500 px-0.5">
              Khách hàng overdue & rủi ro
            </h3>
            <TopRiskCustomers limit={6} />
            <Link
              to="/admin/accounting/receivables"
              className="inline-flex text-xs font-medium text-teal-700 hover:underline"
            >
              Mở danh sách công nợ đầy đủ →
            </Link>
          </div>
          <div className="space-y-2">
            <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500 px-0.5">
              Task được giao / xử lý thu hồi
            </h3>
            <TasksPanel limit={12} layout="compact" />
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500 mb-2">
              Cảnh báo & khuyến nghị AI
            </h3>
            <AlertHistory variant="widget" />
            <Link
              to="/admin/accounting/ai"
              className="mt-2 inline-flex text-xs font-medium text-violet-700 hover:underline"
            >
              Hub AI thu hồi →
            </Link>
          </div>
          <div>
            <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500 mb-2">
              AI gợi ý ưu tiên
            </h3>
            <AIInsightPanel variant="embedded" />
          </div>
        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
