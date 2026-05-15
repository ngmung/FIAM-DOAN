import { useEffect, useMemo, useState } from "react"
import { GitBranch, Loader2, Sparkles } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { useSimulationScenario } from "@/hooks/useDashboard"
import { dashboardService } from "@/services/dashboard.service"
import type { SimulationResponse } from "@/types/dashboard"
import AiContextBar from "@/components/dashboard/AiContextBar"

const defaults = {
  overdue_relief_pct: 10,
  collection_boost_pct: 5,
  delay_improve_days: 7,
}

function narrativeFromResult(
  result: SimulationResponse,
  overduePct: number,
  boostPct: number,
  delayDays: number
): string[] {
  const baseCf = result.baseline.cashflow_30d_billion
  const scenCf = result.scenario.cashflow_30d_billion
  const pct =
    baseCf !== 0 ? ((scenCf - baseCf) / Math.abs(baseCf)) * 100 : 0
  const deltaRecovery = result.scenario.implied_recovery_billion
  const gapBase = result.baseline.total_gap_billion
  const overdueDeltaEst = Math.max(0, gapBase * (overduePct / 100) * 0.45)

  const lines = [
    `Dòng tiền 30 ngày ${pct >= 0 ? "tăng" : "giảm"} khoảng ${Math.abs(pct).toFixed(1)}% so với baseline (${baseCf.toFixed(2)} → ${scenCf.toFixed(2)} tỷ).`,
    `Ước tính thu hồi bổ sung ~${deltaRecovery.toFixed(2)} tỷ (heuristic từ mart — đồng bộ với «tăng tốc thu» +${boostPct}%).`,
    overduePct !== 0
      ? `Giảm áp quá hạn ${overduePct}% góp phần kéo gap (~${gapBase.toFixed(2)} tỷ) xuống thêm ~${overdueDeltaEst.toFixed(2)} tỷ trên mô hình demo.`
      : `Không đổi giả định áp quá hạn — giữ nguyên áp lực gap tổng ~${gapBase.toFixed(2)} tỷ.`,
    `Cải thiện độ trễ ${delayDays} ngày làm tăng tốc luân chuyển — phản ánh qua Δ dòng tiền +${result.scenario.delta_cashflow_billion.toFixed(2)} tỷ.`,
  ]
  return lines
}

export default function ScenarioSimulationPanel({ showContextBar = false }: { showContextBar?: boolean }) {
  const [overdue, setOverdue] = useState(defaults.overdue_relief_pct)
  const [boost, setBoost] = useState(defaults.collection_boost_pct)
  const [delayDays, setDelayDays] = useState(defaults.delay_improve_days)
  const [result, setResult] = useState<SimulationResponse | null>(null)

  const sim = useSimulationScenario()

  const run = (o: number, b: number, d: number) => {
    sim.mutate(
      { overdue_relief_pct: o, collection_boost_pct: b, delay_improve_days: d },
      { onSuccess: (data) => setResult(data) }
    )
  }

  useEffect(() => {
    let cancelled = false
    void dashboardService
      .postSimulation({
        overdue_relief_pct: defaults.overdue_relief_pct,
        collection_boost_pct: defaults.collection_boost_pct,
        delay_improve_days: defaults.delay_improve_days,
      })
      .then((data) => {
        if (!cancelled) setResult(data)
      })
      .catch(() => {
        /* Lỗi mạng — user có thể bấm «Áp dụng» để thử lại */
      })
    return () => {
      cancelled = true
    }
  }, [])

  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    run(overdue, boost, delayDays)
  }

  const story = useMemo(
    () =>
      result
        ? narrativeFromResult(result, overdue, boost, delayDays)
        : [],
    [result, overdue, boost, delayDays]
  )

  return (
    <div className="space-y-3">
      {showContextBar ? <AiContextBar scopeHint="simulation what-if trên mart hiện có" /> : null}

      <div className="rounded-xl border border-gray-200 bg-white overflow-hidden max-w-6xl shadow-sm">
        <div className="px-4 py-3 border-b border-gray-100 bg-gray-50/80 flex items-center gap-2">
          <GitBranch className="w-4 h-4 text-violet-600 shrink-0" />
          <div>
            <h3 className="text-sm font-semibold text-gray-900">Simulation — kịch bản thu hồi (AI)</h3>
            <p className="text-xs text-gray-500">
              Điều chỉnh tham số · so sánh baseline vs kịch bản · giải thích tác động bằng ngôn ngữ tự
              nhiên.
            </p>
          </div>
        </div>

        <div className="grid lg:grid-cols-2 gap-0 lg:divide-x divide-gray-100">
          <form onSubmit={onSubmit} className="p-4 space-y-5">
            <p className="text-xs font-semibold text-gray-700 uppercase tracking-wide">
              Thiết lập kịch bản
            </p>
            <div className="space-y-4">
              <div className="space-y-2">
                <Label className="text-xs text-gray-600">Giảm áp lực quá hạn (%)</Label>
                <input
                  type="range"
                  min={-50}
                  max={50}
                  step={1}
                  value={overdue}
                  onChange={(e) => setOverdue(Number(e.target.value))}
                  className="w-full accent-violet-600"
                />
                <p className="text-xs tabular-nums text-gray-700">{overdue}%</p>
              </div>
              <div className="space-y-2">
                <Label className="text-xs text-gray-600">Tăng tốc thu hồi (%)</Label>
                <input
                  type="range"
                  min={-30}
                  max={40}
                  step={1}
                  value={boost}
                  onChange={(e) => setBoost(Number(e.target.value))}
                  className="w-full accent-violet-600"
                />
                <p className="text-xs tabular-nums text-gray-700">{boost}%</p>
              </div>
              <div className="space-y-2">
                <Label className="text-xs text-gray-600">Cải thiện thời gian thanh toán (ngày)</Label>
                <input
                  type="range"
                  min={0}
                  max={45}
                  step={1}
                  value={delayDays}
                  onChange={(e) => setDelayDays(Number(e.target.value))}
                  className="w-full accent-violet-600"
                />
                <p className="text-xs tabular-nums text-gray-700">{delayDays} ngày</p>
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              <Button type="submit" size="sm" disabled={sim.isPending}>
                {sim.isPending ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin mr-1" />
                    Đang tính…
                  </>
                ) : (
                  "Chạy kịch bản"
                )}
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setOverdue(defaults.overdue_relief_pct)
                  setBoost(defaults.collection_boost_pct)
                  setDelayDays(defaults.delay_improve_days)
                  run(
                    defaults.overdue_relief_pct,
                    defaults.collection_boost_pct,
                    defaults.delay_improve_days
                  )
                }}
                disabled={sim.isPending}
              >
                Reset mặc định
              </Button>
            </div>
          </form>

          <div className="p-4 space-y-4 bg-slate-50/30">
            {sim.isError ? (
              <p className="text-sm text-rose-700">
                {sim.error instanceof Error ? sim.error.message : "Simulation lỗi."}
              </p>
            ) : null}

            {result ? (
              <>
                <div className="grid sm:grid-cols-2 gap-3">
                  <div className="rounded-lg border border-gray-200 p-3 bg-white shadow-sm">
                    <p className="text-[11px] font-semibold uppercase text-gray-500">Baseline</p>
                    <p className="text-lg font-semibold text-gray-900 mt-1 tabular-nums">
                      {result.baseline.cashflow_30d_billion.toFixed(2)} tỷ
                    </p>
                    <p className="text-[11px] text-gray-500 mt-0.5">Dòng tiền 30 ngày</p>
                    <p className="text-xs text-gray-600 mt-2">
                      Gap tổng ~{result.baseline.total_gap_billion.toFixed(2)} tỷ · Độ tin cậy ~{" "}
                      {result.baseline.confidence}%
                    </p>
                  </div>
                  <div className="rounded-lg border border-violet-200 p-3 bg-violet-50/50 shadow-sm">
                    <p className="text-[11px] font-semibold uppercase text-violet-800">Kịch bản mới</p>
                    <p className="text-lg font-semibold text-violet-950 mt-1 tabular-nums">
                      {result.scenario.cashflow_30d_billion.toFixed(2)} tỷ
                    </p>
                    <p className="text-[11px] text-violet-800 mt-0.5">Dòng tiền 30 ngày</p>
                    <p className="text-xs text-violet-900/90 mt-2">
                      Δ {result.scenario.delta_cashflow_billion >= 0 ? "+" : ""}
                      {result.scenario.delta_cashflow_billion.toFixed(2)} tỷ · Thu hồi ước tính +{" "}
                      {result.scenario.implied_recovery_billion.toFixed(2)} tỷ
                    </p>
                  </div>
                </div>

                <div className="rounded-lg border border-indigo-100 bg-gradient-to-br from-indigo-50/80 to-white p-3">
                  <div className="flex items-center gap-2 mb-2">
                    <Sparkles className="w-4 h-4 text-indigo-600" />
                    <p className="text-xs font-bold text-indigo-950">AI giải thích tác động</p>
                  </div>
                  <ul className="text-xs text-indigo-950/90 space-y-2 leading-relaxed">
                    {story.map((line) => (
                      <li key={line} className="flex gap-2">
                        <span className="text-indigo-400 font-bold">·</span>
                        <span>{line}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <ul className="text-xs text-gray-600 space-y-1 list-disc pl-4">
                  {(result.assumptions ?? []).map((a) => (
                    <li key={a}>{a}</li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="text-sm text-gray-500">Chạy kịch bản để xem kết quả ở cột này.</p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
