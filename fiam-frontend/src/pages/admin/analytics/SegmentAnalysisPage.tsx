import { useMemo, useState } from "react"
import { Link } from "react-router-dom"
import DebtDistribution from "@/components/dashboard/DebtDistribution"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { AnalysisStepTitle } from "@/components/analytics/AnalysisStepTitle"
import { AnalysisToolbar } from "@/components/analytics/AnalysisToolbar"
import { periodToMonths, type AnalysisPeriodLabel } from "@/components/analytics/analysisPeriod"
import { SegmentInterpretationCard } from "@/components/analytics/SegmentInterpretationCard"
import {
  SegmentShiftTrendCard,
  SegmentAiRecommendationsCard,
} from "@/components/analytics/SegmentShiftTrendCard"
import { Button } from "@/components/ui/button"
import { useDebtDistribution } from "@/hooks/useDashboard"

export default function SegmentAnalysisPage() {
  const [period, setPeriod] = useState<AnalysisPeriodLabel>("6 tháng gần nhất")
  const { data: dist } = useDebtDistribution()

  const shift = useMemo(() => {
    const c = dist?.data?.find((x) => x.name.includes("C"))
    const b = dist?.data?.find((x) => x.name.includes("B"))
    const pctC = c?.percent ?? 26
    const pctB = b?.percent ?? 25
    return {
      aToB: Math.max(1, Math.round(pctB * 0.12)),
      bToC: Math.max(1, Math.round(pctC * 0.18)),
      cToB: Math.max(1, Math.round(pctC * 0.08)),
    }
  }, [dist?.data])

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Phân tích" }, { label: "Phân khúc KH" }]}
      title={<AnalysisStepTitle step={5} title="Phân khúc khách hàng" badgeVariant="square" />}
      subtitle="Theo nhóm A / B / C từ mart."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <AnalysisToolbar period={period} onPeriodChange={setPeriod} />
          <Button variant="outline" size="sm" className="h-8 text-xs" asChild>
            <Link to="/admin">AI Command Center</Link>
          </Button>
        </div>
      }
    >
      <div className="mx-auto w-full max-w-[1180px] space-y-5">
        <p className="text-xs text-gray-500">
          Kỳ hiển thị UI: {periodToMonths(period)} tháng — biểu đồ trái lấy trực tiếp phân bổ mart.
        </p>

        <div className="grid gap-5 lg:grid-cols-2">
          <DebtDistribution />
          <SegmentInterpretationCard />
          <SegmentShiftTrendCard {...shift} />
          <SegmentAiRecommendationsCard />
        </div>

        <div className="pt-1 text-center text-xs text-gray-400">
          Dữ liệu được cập nhật từ mart của công ty hiện tại.
        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
