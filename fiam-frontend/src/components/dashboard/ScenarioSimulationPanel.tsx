import { useEffect, useMemo, useState } from "react"
import { GitBranch, Loader2, Sparkles, TrendingUp } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { useSimulationScenario } from "@/hooks/useDashboard"
import { dashboardService } from "@/services/dashboard.service"
import type { ScenarioResult, SimulationResponse } from "@/types/dashboard"
import AiContextBar from "@/components/dashboard/AiContextBar"
import WaterfallChart from "@/components/dashboard/WaterfallChart"

type TabKey = "conservative" | "moderate" | "aggressive" | "custom"

const TABS: { key: TabKey; label: string; color: string; badgeClass: string }[] = [
  { key: "conservative", label: "Thận trọng",    color: "#0ea5e9", badgeClass: "bg-sky-100 text-sky-800" },
  { key: "moderate",     label: "Vừa phải",       color: "#8b5cf6", badgeClass: "bg-violet-100 text-violet-800" },
  { key: "aggressive",   label: "Tích cực",        color: "#10b981", badgeClass: "bg-emerald-100 text-emerald-800" },
  { key: "custom",       label: "Tùy chỉnh",       color: "#f59e0b", badgeClass: "bg-amber-100 text-amber-800" },
]

const PRESET_LABELS: Record<Exclude<TabKey, "custom">, string[]> = {
  conservative: ["Giảm áp quá hạn 10%", "Tăng thu hồi 5%", "Rút ngắn trễ 5 ngày"],
  moderate:     ["Giảm áp quá hạn 20%", "Tăng thu hồi 15%", "Rút ngắn trễ 15 ngày"],
  aggressive:   ["Giảm áp quá hạn 40%", "Tăng thu hồi 30%", "Rút ngắn trễ 30 ngày"],
}

const customDefaults = { overdue_relief_pct: 10, collection_boost_pct: 5, delay_improve_days: 7 }

function narrativeLines(result: SimulationResponse, tab: TabKey): string[] {
  const sr: ScenarioResult = tab === "custom" ? result.custom : result.presets[tab as Exclude<TabKey, "custom">]
  const base = result.baseline.cashflow_30d_billion
  const scen = sr.cashflow_30d_billion
  const pct  = base !== 0 ? ((scen - base) / Math.abs(base)) * 100 : 0
  return [
    `Dòng tiền 30 ngày ${pct >= 0 ? "tăng" : "giảm"} ~${Math.abs(pct).toFixed(1)}% so với cơ sở (${base.toFixed(2)} → ${scen.toFixed(2)} tỷ).`,
    `Thu hồi nợ quá hạn ước tính +${sr.implied_recovery_billion.toFixed(2)} tỷ từ việc giải phóng áp lực công nợ.`,
    `Δ dòng tiền tổng: ${sr.delta_cashflow_billion >= 0 ? "+" : ""}${sr.delta_cashflow_billion.toFixed(2)} tỷ.`,
  ]
}

function ScenarioCard({ result, tab, baseline }: {
  result: SimulationResponse
  tab: TabKey
  baseline: number
}) {
  const sr: ScenarioResult = tab === "custom" ? result.custom : result.presets[tab as Exclude<TabKey, "custom">]
  const tabMeta = TABS.find(t => t.key === tab)!
  const delta = sr.delta_cashflow_billion
  const deltaPositive = delta >= 0

  return (
    <div className="space-y-4">
      <div className="grid sm:grid-cols-3 gap-3">
        <div className="rounded-lg border border-gray-200 p-3 bg-white shadow-sm">
          <p className="text-[11px] font-semibold uppercase text-gray-500">Cơ sở</p>
          <p className="text-lg font-semibold text-gray-900 mt-1 tabular-nums">{baseline.toFixed(2)} tỷ</p>
          <p className="text-[11px] text-gray-500 mt-0.5">Dòng tiền 30 ngày</p>
          <p className="text-xs text-gray-600 mt-1">
            Gap ~{result.baseline.total_gap_billion.toFixed(2)} tỷ · {result.baseline.confidence}% tin cậy
          </p>
        </div>
        <div
          className="rounded-lg border p-3 shadow-sm"
          style={{ borderColor: `${tabMeta.color}40`, backgroundColor: `${tabMeta.color}08` }}
        >
          <p className="text-[11px] font-semibold uppercase" style={{ color: tabMeta.color }}>
            Kịch bản — {tabMeta.label}
          </p>
          <p className="text-lg font-semibold mt-1 tabular-nums text-gray-900">
            {sr.cashflow_30d_billion.toFixed(2)} tỷ
          </p>
          <p className="text-[11px] mt-0.5" style={{ color: tabMeta.color }}>Dòng tiền 30 ngày</p>
          <p className={`text-xs mt-1 font-semibold ${deltaPositive ? "text-emerald-700" : "text-rose-700"}`}>
            {deltaPositive ? "+" : ""}{delta.toFixed(2)} tỷ vs cơ sở
          </p>
        </div>
        <div className="rounded-lg border border-gray-200 p-3 bg-white shadow-sm">
          <p className="text-[11px] font-semibold uppercase text-gray-500">Thu hồi nợ QH</p>
          <p className="text-lg font-semibold text-emerald-700 mt-1 tabular-nums">
            +{sr.implied_recovery_billion.toFixed(2)} tỷ
          </p>
          <p className="text-[11px] text-gray-500 mt-0.5">Ước tính bổ sung</p>
          <p className="text-xs text-gray-600 mt-1">
            {sr.inputs.overdue_relief_pct}% giảm áp · {sr.inputs.collection_boost_pct}% tăng thu
          </p>
        </div>
      </div>

      <div>
        <p className="text-[11px] font-semibold uppercase text-gray-500 mb-2">Phân tích đóng góp (Waterfall)</p>
        <WaterfallChart data={sr.waterfall} />
      </div>
    </div>
  )
}

export default function ScenarioSimulationPanel({ showContextBar = false }: { showContextBar?: boolean }) {
  const [activeTab, setActiveTab] = useState<TabKey>("moderate")
  const [overdue,    setOverdue]    = useState(customDefaults.overdue_relief_pct)
  const [boost,      setBoost]      = useState(customDefaults.collection_boost_pct)
  const [delayDays,  setDelayDays]  = useState(customDefaults.delay_improve_days)
  const [result,     setResult]     = useState<SimulationResponse | null>(null)

  const sim = useSimulationScenario()

  const runFull = (o: number, b: number, d: number) => {
    sim.mutate(
      { overdue_relief_pct: o, collection_boost_pct: b, delay_improve_days: d },
      { onSuccess: (data) => setResult(data) }
    )
  }

  useEffect(() => {
    let cancelled = false
    void dashboardService
      .postSimulation({
        overdue_relief_pct:   customDefaults.overdue_relief_pct,
        collection_boost_pct: customDefaults.collection_boost_pct,
        delay_improve_days:   customDefaults.delay_improve_days,
      })
      .then((data) => { if (!cancelled) setResult(data) })
      .catch(() => { /* user can retry */ })
    return () => { cancelled = true }
  }, [])

  const story = useMemo(
    () => result ? narrativeLines(result, activeTab) : [],
    [result, activeTab]
  )

  const comparisonRows = useMemo(() => {
    if (!result) return []
    const presetKeys = ["conservative", "moderate", "aggressive"] as const
    const rows: { key: TabKey; label: string; cf: number; delta: number; recovery: number }[] = presetKeys.map((k) => ({
      key: k,
      label: TABS.find(t => t.key === k)!.label,
      cf: result.presets[k].cashflow_30d_billion,
      delta: result.presets[k].delta_cashflow_billion,
      recovery: result.presets[k].implied_recovery_billion,
    }))
    rows.push({
      key: "custom" as TabKey,
      label: "Tùy chỉnh",
      cf: result.custom.cashflow_30d_billion,
      delta: result.custom.delta_cashflow_billion,
      recovery: result.custom.implied_recovery_billion,
    })
    return rows
  }, [result])

  return (
    <div className="space-y-3">
      {showContextBar ? <AiContextBar scopeHint="simulation what-if trên dữ liệu hiện có" /> : null}

      <div className="rounded-xl border border-gray-200 bg-white overflow-hidden max-w-6xl shadow-sm">
        {/* Header */}
        <div className="px-4 py-3 border-b border-gray-100 bg-gray-50/80 flex items-center gap-2">
          <GitBranch className="w-4 h-4 text-violet-600 shrink-0" />
          <div>
            <h3 className="text-sm font-semibold text-gray-900">Simulation — kịch bản thu hồi (AI)</h3>
            <p className="text-xs text-gray-500">
              4 kịch bản · Waterfall phân tích đóng góp · So sánh ngang
            </p>
          </div>
        </div>

        {/* Tab strip */}
        <div className="flex border-b border-gray-100 overflow-x-auto">
          {TABS.map((t) => (
            <button
              key={t.key}
              onClick={() => setActiveTab(t.key)}
              className={`px-4 py-2 text-xs font-semibold whitespace-nowrap border-b-2 transition-colors ${
                activeTab === t.key
                  ? "border-violet-600 text-violet-700 bg-violet-50/50"
                  : "border-transparent text-gray-500 hover:text-gray-800"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="grid lg:grid-cols-[300px_1fr] gap-0 lg:divide-x divide-gray-100">
          {/* Left panel — controls */}
          <div className="p-4 space-y-5">
            {activeTab !== "custom" ? (
              <div className="space-y-2">
                <p className="text-xs font-semibold text-gray-700 uppercase tracking-wide">
                  Tham số kịch bản — {TABS.find(t => t.key === activeTab)!.label}
                </p>
                <ul className="space-y-1.5">
                  {PRESET_LABELS[activeTab as Exclude<TabKey, "custom">].map((line) => (
                    <li key={line} className="flex items-center gap-2 text-xs text-gray-700">
                      <TrendingUp className="w-3 h-3 text-violet-500 shrink-0" />
                      {line}
                    </li>
                  ))}
                </ul>
                <Button
                  size="sm"
                  variant="outline"
                  className="w-full mt-2"
                  disabled={sim.isPending}
                  onClick={() => {
                    const p = result?.presets[activeTab as Exclude<TabKey, "custom">]
                    if (p) runFull(p.inputs.overdue_relief_pct, p.inputs.collection_boost_pct, p.inputs.delay_improve_days)
                  }}
                >
                  {sim.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : null}
                  Làm mới dữ liệu
                </Button>
              </div>
            ) : (
              <form
                onSubmit={(e) => { e.preventDefault(); runFull(overdue, boost, delayDays) }}
                className="space-y-4"
              >
                <p className="text-xs font-semibold text-gray-700 uppercase tracking-wide">
                  Thiết lập kịch bản tùy chỉnh
                </p>
                <div className="space-y-2">
                  <Label className="text-xs text-gray-600">Giảm áp quá hạn (%)</Label>
                  <input
                    type="range" min={-50} max={50} step={1} value={overdue}
                    onChange={(e) => setOverdue(Number(e.target.value))}
                    className="w-full accent-violet-600"
                  />
                  <p className="text-xs tabular-nums text-gray-700">{overdue}%</p>
                </div>
                <div className="space-y-2">
                  <Label className="text-xs text-gray-600">Tăng tốc thu hồi (%)</Label>
                  <input
                    type="range" min={-30} max={40} step={1} value={boost}
                    onChange={(e) => setBoost(Number(e.target.value))}
                    className="w-full accent-violet-600"
                  />
                  <p className="text-xs tabular-nums text-gray-700">{boost}%</p>
                </div>
                <div className="space-y-2">
                  <Label className="text-xs text-gray-600">Cải thiện trễ thanh toán (ngày)</Label>
                  <input
                    type="range" min={0} max={45} step={1} value={delayDays}
                    onChange={(e) => setDelayDays(Number(e.target.value))}
                    className="w-full accent-violet-600"
                  />
                  <p className="text-xs tabular-nums text-gray-700">{delayDays} ngày</p>
                </div>
                <div className="flex gap-2">
                  <Button type="submit" size="sm" disabled={sim.isPending} className="flex-1">
                    {sim.isPending ? <Loader2 className="w-4 h-4 animate-spin mr-1" /> : null}
                    Chạy kịch bản
                  </Button>
                  <Button
                    type="button" variant="outline" size="sm"
                    disabled={sim.isPending}
                    onClick={() => {
                      setOverdue(customDefaults.overdue_relief_pct)
                      setBoost(customDefaults.collection_boost_pct)
                      setDelayDays(customDefaults.delay_improve_days)
                      runFull(customDefaults.overdue_relief_pct, customDefaults.collection_boost_pct, customDefaults.delay_improve_days)
                    }}
                  >
                    Reset
                  </Button>
                </div>
              </form>
            )}
          </div>

          {/* Right panel — result */}
          <div className="p-4 space-y-4 bg-slate-50/30">
            {sim.isError ? (
              <p className="text-sm text-rose-700">
                {sim.error instanceof Error ? sim.error.message : "Simulation lỗi."}
              </p>
            ) : null}

            {result ? (
              <>
                <ScenarioCard result={result} tab={activeTab} baseline={result.baseline.cashflow_30d_billion} />

                <div className="rounded-lg border border-indigo-100 bg-gradient-to-br from-indigo-50/80 to-white p-3">
                  <div className="flex items-center gap-2 mb-2">
                    <Sparkles className="w-4 h-4 text-indigo-600" />
                    <p className="text-xs font-bold text-indigo-950">Giải thích tác động</p>
                  </div>
                  <ul className="text-xs text-indigo-950/90 space-y-1.5 leading-relaxed">
                    {story.map((line) => (
                      <li key={line} className="flex gap-2">
                        <span className="text-indigo-400 font-bold">·</span>
                        <span>{line}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </>
            ) : (
              <p className="text-sm text-gray-500">Đang tải dữ liệu baseline…</p>
            )}
          </div>
        </div>

        {/* Comparison table */}
        {comparisonRows.length > 0 ? (
          <div className="border-t border-gray-100 px-4 py-3">
            <p className="text-[11px] font-semibold uppercase text-gray-500 mb-2">So sánh tất cả kịch bản</p>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-gray-500 text-left">
                    <th className="pb-1 font-semibold pr-4">Kịch bản</th>
                    <th className="pb-1 font-semibold pr-4 tabular-nums">Dòng tiền 30d (tỷ)</th>
                    <th className="pb-1 font-semibold pr-4 tabular-nums">Δ vs Cơ sở</th>
                    <th className="pb-1 font-semibold tabular-nums">Thu hồi nợ QH</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {comparisonRows.map((row) => {
                    const tabMeta = TABS.find(t => t.key === row.key)!
                    return (
                      <tr
                        key={row.key}
                        className={`cursor-pointer hover:bg-gray-50 transition-colors ${activeTab === row.key ? "bg-violet-50/40" : ""}`}
                        onClick={() => setActiveTab(row.key as TabKey)}
                      >
                        <td className="py-1.5 pr-4">
                          <span className={`inline-block px-1.5 py-0.5 rounded text-[10px] font-semibold ${tabMeta.badgeClass}`}>
                            {row.label}
                          </span>
                        </td>
                        <td className="py-1.5 pr-4 tabular-nums text-gray-900 font-medium">{row.cf.toFixed(2)}</td>
                        <td className={`py-1.5 pr-4 tabular-nums font-semibold ${row.delta >= 0 ? "text-emerald-700" : "text-rose-700"}`}>
                          {row.delta >= 0 ? "+" : ""}{row.delta.toFixed(2)}
                        </td>
                        <td className="py-1.5 tabular-nums text-emerald-700 font-medium">+{row.recovery.toFixed(2)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <ul className="mt-2 text-[10px] text-gray-400 space-y-0.5 list-disc pl-4">
              {(result?.assumptions ?? []).map((a) => <li key={a}>{a}</li>)}
            </ul>
          </div>
        ) : null}
      </div>
    </div>
  )
}
