import {
  Wallet,
  AlertTriangle,
  Shield,
  Waves,
  Loader2,
} from "lucide-react"
import { isAxiosError } from "axios"
import { useMemo } from "react"
import { Navigate } from "react-router-dom"
import KPICard from "@/components/dashboard/KPICard"
import DebtTrendChart from "@/components/dashboard/DebtTrendChart"
import TopRiskCustomers from "@/components/dashboard/TopRiskCustomers"
import TasksPanel from "@/components/dashboard/TasksPanel"
import DebtDistribution from "@/components/dashboard/DebtDistribution"
import AIIntelligencePanel from "@/components/dashboard/AIIntelligencePanel"
import AICopilotBox from "@/components/dashboard/AICopilotBox"
import AlertHistory from "@/components/dashboard/AlertHistory"
import PriorityActionStrip from "@/components/dashboard/PriorityActionStrip"
import RiskExplainPanel from "@/components/dashboard/RiskExplainPanel"
import ActivityTimelineCard from "@/components/dashboard/ActivityTimelineCard"
import AiContextBar from "@/components/dashboard/AiContextBar"
import AiInsightFeed from "@/components/dashboard/AiInsightFeed"
import CommandOverviewSection from "@/components/dashboard/CommandOverviewSection"
import {
  useCashflowForecast,
  useKPI,
  useMartMeta,
  useTopRisk,
} from "@/hooks/useDashboard"
import { useTenantStatus } from "@/hooks/useTenantStatus"
import TenantActivationEmptyState from "@/components/dashboard/TenantActivationEmptyState"
import { Button } from "@/components/ui/button"
import { useAuthStore } from "@/stores/authStore"
import { useSelectedCompanyStore } from "@/stores/selectedCompanyStore"
import {
  DASHBOARD_PRIMARY_YEAR,
  getCommandCenterTagline,
  getComparisonMode,
} from "@/config/dashboardDataScope"

import type { User } from "@/stores/authStore"

type DashboardShellProps = {
  user: User | null | undefined
  isSuperAdmin: boolean
}

function AdminDashboardShell({ user, isSuperAdmin }: DashboardShellProps) {
  const selectedCompanyId = useSelectedCompanyStore((s) => s.selectedCompanyId)
  const selectedCompanyName = useSelectedCompanyStore((s) => s.selectedCompanyName)
  const tenantQuery = useTenantStatus(!isSuperAdmin)
  const {
    data: kpi,
    isLoading,
    isPending,
    isError,
    error,
    refetch,
    isFetching,
  } = useKPI()
  const { data: forecast } = useCashflowForecast()
  const { data: martMeta } = useMartMeta()
  const { data: topRisk10 } = useTopRisk(10)
  const chartMonths = 12

  const comparisonMode = getComparisonMode()
  const debtCompare =
    comparisonMode === "yoy" ? "so với cùng kỳ 2025" : "so với kỳ liền trước"

  const highRiskDelta = useMemo(() => {
    if (!kpi) return 0
    const sp = kpi.high_risk_count.sparkline
    if (!sp || sp.length < 2) return 0
    return Math.round(sp[sp.length - 1] - sp[sp.length - 2])
  }, [kpi])

  const dataFreshnessLine = (() => {
    const parts = [
      selectedCompanyName ? `Công ty: ${selectedCompanyName}` : null,
      `Năm tài chính ${DASHBOARD_PRIMARY_YEAR}`,
      martMeta?.using_demo_mart
        ? "Dữ liệu hiển thị là mart mẫu — upload mart vào thư mục công ty để thay bằng số liệu thật."
        : null,
    ].filter(Boolean)
    return parts.join(" · ")
  })()

  if (!isSuperAdmin) {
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
  }

  return (
    <div className="space-y-2.5">
      {user?.role === "SuperAdmin" ? (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
          <strong>SuperAdmin:</strong> đang xem mart mẫu theo công ty mặc định trên server (
          <code className="font-mono">FIAM_DEFAULT_COMPANY_ID</code>, thường là{" "}
          <code className="font-mono">PB2025</code>). Để xem đúng tenant, đăng nhập tài khoản công
          ty (vd. <code className="font-mono">admin_pb</code>).
        </div>
      ) : null}

      {/* 1. Header */}
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-black text-gray-900 tracking-tight">AI Command Center</h1>
          <p className="text-xs text-gray-500 mt-0.5">{getCommandCenterTagline()}</p>
        </div>
        <AiContextBar
          scopeHint={`${DASHBOARD_PRIMARY_YEAR} · ${dataFreshnessLine}`}
          className="hidden sm:flex shrink-0"
        />
      </div>

      {kpi ? (
        <CommandOverviewSection className="w-full min-w-0 rounded-xl border border-slate-200 bg-white p-4 sm:p-5 shadow-sm" />
      ) : null}

      <AiInsightFeed />

      {/* 4. KPI */}
      {isLoading || isPending ? (
        <div className="bg-white rounded-xl border border-gray-200 p-12 flex items-center justify-center">
          <Loader2 className="w-6 h-6 text-blue-600 animate-spin" />
          <span className="ml-2 text-sm text-gray-500">Đang tải KPI...</span>
        </div>
      ) : isError || !kpi ? (
        <div className="bg-rose-50 border border-rose-200 rounded-xl p-4 text-sm text-rose-800 space-y-2">
          <p className="font-medium">Không thể tải dữ liệu KPI.</p>
          {isAxiosError(error) && error.code === "ERR_NETWORK" ? (
            <p className="text-rose-700/90 leading-relaxed">
              Không kết nối được backend. Hãy chạy API Flask ở cổng 5000 (ví dụ{" "}
              <code className="rounded bg-white/70 px-1">python app/api/auth_api.py</code>) và mở giao
              diện qua Vite (<code className="rounded bg-white/70 px-1">npm run dev</code> tại cổng
              5173) để proxy <code className="rounded bg-white/70 px-1">/api</code> — không mở file{" "}
              <code className="rounded bg-white/70 px-1">index.html</code> trực tiếp trong trình duyệt.
            </p>
          ) : isAxiosError(error) && error.response?.status === 401 ? (
            <p>Phiên đăng nhập không hợp lệ hoặc đã hết hạn — đăng nhập lại.</p>
          ) : isAxiosError(error) && error.response?.status === 403 ? (
            <p className="text-rose-700/90 leading-relaxed">
              Tài khoản chưa được gán vào công ty trong CSDL (<code className="rounded bg-white/70 px-1">user_companies</code>)
              hoặc đang dùng vai trò chưa có quyền xem mart. Thử đăng nhập tài khoản công ty mẫu (vd.{" "}
              <code className="rounded bg-white/70 px-1">admin_pb</code>) hoặc nhờ SuperAdmin gán công ty.
            </p>
          ) : error instanceof Error ? (
            <p className="text-xs font-mono opacity-90">{error.message}</p>
          ) : null}
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="border-rose-300"
            disabled={isFetching}
            onClick={() => void refetch()}
          >
            {isFetching ? "Đang thử lại..." : "Tải lại KPI"}
          </Button>
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          <KPICard
            icon={Wallet}
            iconColor="violet"
            label="Công nợ phải thu hiện tại"
            value={String(kpi.debt.value)}
            trendValue={kpi.debt.trend}
            trendLabel={debtCompare}
            positiveIsGood={false}
            sparklineData={kpi.debt.sparkline}
          />
          <KPICard
            icon={AlertTriangle}
            iconColor="amber"
            label="Tỷ lệ công nợ quá hạn"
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
            label="Khách hàng rủi ro cao"
            value={String(kpi.high_risk_count.value)}
            trendValue={kpi.high_risk_count.trend}
            trendMode="count_delta"
            countDelta={highRiskDelta}
            trendLabel={debtCompare}
            positiveIsGood={false}
            sparklineData={kpi.high_risk_count.sparkline}
          />
          <KPICard
            icon={Waves}
            iconColor="sky"
            label="Dòng tiền dự kiến 30 ngày"
            value={
              forecast?.total_billion != null
                ? `${forecast.total_billion.toFixed(2)} tỷ`
                : "—"
            }
            trendValue={0}
            trendSubtext="Dự báo ngắn hạn — dựa trên xu hướng thanh toán 3 tháng gần nhất trong dữ liệu hiện có."
            sparklineData={forecast?.points?.map((p) => p.value_billion) ?? []}
          />
        </div>
      )}

      {/* 5. Explain + timeline */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <RiskExplainPanel highlightCustomerId={topRisk10?.[0]?.customer_id} />
        <ActivityTimelineCard limit={8} />
      </div>

      {/* 6. Priority strip */}
      <PriorityActionStrip variant="command" customers={topRisk10} />

      {/* 7. Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <DebtTrendChart
          months={chartMonths}
          chartTitle={`Xu hướng công nợ phải thu năm ${DASHBOARD_PRIMARY_YEAR}`}
        />
        <DebtDistribution />
      </div>

      {/* 8. Risk + Tasks */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <TopRiskCustomers limit={5} />
        <TasksPanel />
      </div>

      {/* 9. AI Intelligence (Insight + Forecast) + Alerts */}
      <div className="space-y-2.5">
        <AIIntelligencePanel />
        <AlertHistory />
      </div>

      <AICopilotBox
        dashboardYear={DASHBOARD_PRIMARY_YEAR}
        highRiskCount={kpi ? Number(kpi.high_risk_count.value) : undefined}
        debtTrendPct={kpi?.debt.trend}
        showContextBar={false}
        mode="admin"
        useLLM={true}
        companyIds={selectedCompanyId ? [selectedCompanyId] : undefined}
      />
    </div>
  )
}

export default function AdminDashboard() {
  const user = useAuthStore((s) => s.user)
  const selectedCompanyId = useSelectedCompanyStore((s) => s.selectedCompanyId)
  const isSuperAdmin = user?.role === "SuperAdmin"

  if (!isSuperAdmin) {
    const hasAnyCompany = (user?.company_ids?.length ?? 0) > 0 || !!user?.company_id

    if (!hasAnyCompany) {
      // User has no companies at all
      return (
        <TenantActivationEmptyState
          tenant={undefined}
          isLoading={false}
          companyName={user?.company}
          companyId={user?.company_id}
          missingCompany
        />
      )
    }

    if (!selectedCompanyId) {
      // User has companies but hasn't selected one yet → send to company picker
      return <Navigate to="/admin/companies" replace />
    }
  }

  return <AdminDashboardShell user={user} isSuperAdmin={!!isSuperAdmin} />
}
