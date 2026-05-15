import { useMemo, useState } from "react"
import { Link } from "react-router-dom"
import {
  Bot,
  Loader2,
  Receipt,
  TrendingDown,
  TrendingUp,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { AnalysisToolbar } from "@/components/analytics/AnalysisToolbar"
import { periodToMonths, type AnalysisPeriodLabel } from "@/components/analytics/analysisPeriod"
import { AnalyticsKpiTile } from "@/components/analytics/AnalyticsKpiTile"
import DebtDistribution from "@/components/dashboard/DebtDistribution"
import AgingStackAreaChart from "@/components/dashboard/AgingStackAreaChart"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { cn } from "@/lib/utils"
import { apiErrorUserHint } from "@/lib/apiErrorHint"
import {
  useAIInsight,
  useAlerts,
  useCustomerDirectory,
  useReceivablesOverview,
  useTasks,
} from "@/hooks/useDashboard"
import type { CustomerDirectoryRow } from "@/types/dashboard"
import type { ReceivablesIndustryRow, ReceivablesRecoverabilitySeg } from "@/types/dashboard"

function fmtBillion(n: number) {
  if (!Number.isFinite(n)) return "—"
  return `${n.toFixed(2)} tỷ`
}

function fmtVndFromOutstanding(vnd: number) {
  if (!Number.isFinite(vnd) || vnd <= 0) return "—"
  if (vnd >= 1e9) return `${(vnd / 1e9).toFixed(2)} tỷ`
  if (vnd >= 1e6) return `${(vnd / 1e6).toFixed(0)} tr`
  return `${Math.round(vnd).toLocaleString("vi-VN")}`
}

function trendText(pct: number, suffix: string) {
  const up = pct >= 0
  return `${up ? "↑" : "↓"} ${Math.abs(pct).toFixed(1)}% ${suffix}`
}

function TrendFoot({ pct, invert }: { pct: number; invert?: boolean }) {
  const up = pct >= 0
  const good = invert ? !up : up
  const Icon = up ? TrendingUp : TrendingDown
  return (
    <span
      className={cn(
        "inline-flex items-center gap-0.5 text-xs font-semibold",
        good ? "text-emerald-600" : "text-rose-600"
      )}
    >
      <Icon className="size-3.5" />
      {trendText(pct, "so với kỳ trước (mart)")}
    </span>
  )
}

function riskGroupLetter(rl: string) {
  const u = (rl || "").toUpperCase()
  if (u === "LOW") return "A"
  if (u === "MEDIUM") return "B"
  if (u === "HIGH") return "C"
  return "—"
}

function groupBadgeClass(rl: string) {
  const u = (rl || "").toUpperCase()
  if (u === "LOW") return "bg-emerald-100 text-emerald-800 border-emerald-200"
  if (u === "MEDIUM") return "bg-amber-100 text-amber-900 border-amber-200"
  if (u === "HIGH") return "bg-rose-100 text-rose-800 border-rose-200"
  return "bg-slate-100 text-slate-700 border-slate-200"
}

function overdueApprox(c: CustomerDirectoryRow): string {
  const out = c.outstanding ?? 0
  const b91 = Number(c.aging_buckets_pct?.b91)
  if (Number.isFinite(b91) && b91 > 0) {
    return fmtVndFromOutstanding(out * (b91 / 100))
  }
  const raw = c.aging_display_days ?? c.aging_days_since_last_payment ?? 0
  const days = typeof raw === "number" && raw < 5000 ? raw : 0
  if (days >= 90) return fmtVndFromOutstanding(out)
  return "—"
}

function TableRiskSparkline({ series }: { series?: number[] }) {
  const s = series?.length ? series : [0]
  const min = Math.min(...s)
  const max = Math.max(...s)
  const w = 52
  const h = 20
  const pad = 2
  const pts = s
    .map((v, i) => {
      const x = pad + (i / (s.length - 1 || 1)) * (w - 2 * pad)
      const yn = max === min ? 0.5 : (v - min) / (max - min)
      const y = pad + (1 - yn) * (h - 2 * pad)
      return `${x},${y}`
    })
    .join(" ")
  return (
    <svg width={w} height={h} className="tabular-nums">
      <polyline fill="none" stroke="#7c3aed" strokeWidth="1.5" points={pts} />
    </svg>
  )
}

function riskTrendPct(series?: number[]) {
  const t = series ?? []
  if (t.length < 2) return 0
  return t[t.length - 1] - t[0]
}

function IndustryDebtBars({ rows }: { rows: ReceivablesIndustryRow[] }) {
  const max = Math.max(...rows.map((r) => r.billion), 0.01)
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <h3 className="text-base font-semibold text-gray-900 mb-4">
        Top ngành / nhóm có công nợ lớn
      </h3>
      <p className="text-[10px] text-gray-500 mb-4 leading-snug">
        Gom nhóm theo từ khóa trong tên KH khi mart không có cột ngành — cùng nguồn dư nợ với bảng chi tiết.
      </p>
      <div className="space-y-3">
        {rows.map((r) => (
          <div key={r.label}>
            <div className="mb-1 flex justify-between gap-2 text-xs">
              <span className="min-w-0 truncate font-medium text-gray-900">{r.label}</span>
              <span className="shrink-0 tabular-nums text-gray-600">
                {r.billion.toFixed(2)} tỷ · {r.percent}%
              </span>
            </div>
            <div className="h-2.5 overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full rounded-full bg-violet-500"
                style={{ width: `${Math.min(100, (r.billion / max) * 100)}%` }}
              />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function RecoverabilitySegmentBars({ segments }: { segments: ReceivablesRecoverabilitySeg[] }) {
  if (!segments.length) {
    return (
      <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm text-sm text-gray-500">
        Chưa đủ nhóm risk (LOW/MEDIUM/HIGH) trên mart để hiển thị khả năng thu hồi.
      </div>
    )
  }
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <h3 className="text-base font-semibold text-gray-900 mb-1">Khả năng thu hồi</h3>
      <p className="text-[10px] text-gray-500 mb-4">
        Xác suất ước từ điểm rủi ro trung bình theo từng nhóm (mart risk_level).
      </p>
      <div className="space-y-4">
        {segments.map((s) => (
          <div key={s.code}>
            <div className="mb-1 flex justify-between gap-2 text-xs">
              <span className="min-w-0 font-medium text-gray-800">{s.label}</span>
              <span className="shrink-0 tabular-nums font-semibold text-gray-900">
                {s.probability}% · {s.billion.toFixed(2)} tỷ
              </span>
            </div>
            <div className="h-3 overflow-hidden rounded-md bg-slate-100">
              <div
                className="h-full rounded-md"
                style={{ width: `${Math.min(100, s.probability)}%`, backgroundColor: s.color }}
              />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

export default function DebtAnalysisPage() {
  const [period, setPeriod] = useState<AnalysisPeriodLabel>("6 tháng gần nhất")
  const months = periodToMonths(period)

  const { data: ar, isPending: arP, isError: arErr, error: arError } = useReceivablesOverview(months)
  const { data: dir, isPending: dirP } = useCustomerDirectory()
  const { data: alerts = [], isPending: alP } = useAlerts(8)
  const { data: tasks = [], isPending: tP } = useTasks(6)
  const { data: ai, isPending: aiP } = useAIInsight()

  const kpis = ar?.kpis
  const customers = dir?.customers ?? []
  const meta = ar?.meta

  const dateRangeLabel = useMemo(() => {
    if (!meta?.latest_month) return null
    const prev = meta.prev_month ? ` · so sánh ${meta.prev_month}` : ""
    return `Mart mới nhất: ${meta.latest_month}${prev}`
  }, [meta])

  const tableRows = useMemo(() => customers.slice(0, 80), [customers])

  const loadingBlock = arP || dirP

  return (
    <ErpWorkbenchShell
      shellHome={{ to: "/admin", label: "Trang chủ" }}
      breadcrumbs={[{ label: "Công nợ phải thu" }]}
      subtitleFullWidth
      title={
        <span className="flex items-center gap-3 min-w-0">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-violet-600 text-white shadow-md">
            <Receipt className="size-5" aria-hidden />
          </span>
          <span className="text-xl font-bold tracking-tight text-gray-900">Công nợ phải thu</span>
        </span>
      }
      subtitle="Theo dõi, phân tích và quản lý công nợ khách hàng — đồng bộ mart công ty (/dashboard/receivables-overview, /customer-directory)."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <AnalysisToolbar
            period={period}
            onPeriodChange={setPeriod}
            dateRangeLabel={dateRangeLabel}
            onFilterClick={() => {}}
          />
          <Button variant="outline" size="sm" className="h-8 text-xs border-violet-200" asChild>
            <Link to="/admin/risk-customers">Rủi ro KH</Link>
          </Button>
          <Button size="sm" className="h-8 bg-violet-600 text-xs text-white hover:bg-violet-700" asChild>
            <Link to="/admin">AI Command Center</Link>
          </Button>
        </div>
      }
    >
      <div className="w-full min-w-0 space-y-4">
        {arErr ? (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900">
            <p className="font-semibold">Không tải được /api/dashboard/receivables-overview</p>
            <p className="mt-1 text-xs leading-relaxed text-rose-800">{apiErrorUserHint(arError)}</p>
          </div>
        ) : null}

        {/* KPI 6 ô — đúng số liệu mart qua API */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6">
          <AnalyticsKpiTile
            label="TỔNG CÔNG NỢ (AR)"
            value={loadingBlock && !kpis ? "…" : fmtBillion(kpis?.total_ar_billion ?? 0)}
            trend={
              kpis != null ? <TrendFoot pct={kpis.total_ar_trend_pct} invert /> : undefined
            }
            trendTone="neutral"
            footnote="Tổng dư nợ snapshot khách (sales − payment, mart)"
          />
          <AnalyticsKpiTile
            label="OVERDUE &gt; 90 NGÀY (ƯỚC)"
            value={loadingBlock && !kpis ? "…" : fmtBillion(kpis?.overdue_90_plus_billion ?? 0)}
            trend={
              kpis != null ? <TrendFoot pct={kpis.overdue_90_trend_pct} invert /> : undefined
            }
            trendTone="neutral"
            footnote="KH có tuổi nợ ≥ 90d (aging v2 hoặc months_no_payment×30)"
          />
          <AnalyticsKpiTile
            label="THU HỒI TUẦN NÀY"
            value={loadingBlock && !kpis ? "…" : fmtBillion(kpis?.recovery_week_billion ?? 0)}
            trend={
              kpis != null ? (
                <TrendFoot pct={kpis.recovery_week_trend_pct} />
              ) : undefined
            }
            trendTone="neutral"
            footnote="Chênh thanh toán tháng gần nhất × 7/30"
          />
          <AnalyticsKpiTile
            label="AI HIGH RISK"
            value={
              loadingBlock && !kpis ? "…" : `${kpis?.ai_high_risk_count ?? 0} khách`
            }
            trend={
              kpis != null ? (
                <span
                  className={cn(
                    kpis.ai_high_risk_delta > 0
                      ? "text-rose-600"
                      : kpis.ai_high_risk_delta < 0
                        ? "text-emerald-600"
                        : "text-gray-600"
                  )}
                >
                  {kpis.ai_high_risk_delta !== 0
                    ? `${kpis.ai_high_risk_delta > 0 ? "↑" : "↓"} ${Math.abs(
                        kpis.ai_high_risk_delta
                      )} khách vs tháng mart trước`
                    : "Ổn định so với tháng trước"}
                </span>
              ) : undefined
            }
            footnote="Risk score &gt; 70 (mart)"
          />
          <AnalyticsKpiTile
            label="QUÁ SLA (DƯ NỢ)"
            value={loadingBlock && !kpis ? "…" : fmtBillion(kpis?.sla_debt_billion ?? 0)}
            trend={
              kpis != null
                ? `${kpis.sla_customers} khách khớp việc quá hạn (task store)`
                : undefined
            }
            trendTone="neutral"
            footnote="Đồng bộ reminder / task"
          />
          <AnalyticsKpiTile
            label="DỰ BÁO THU HỒI (30 NGÀY)"
            value={loadingBlock && !kpis ? "…" : fmtBillion(kpis?.forecast_30d_billion ?? 0)}
            trend={
              kpis != null
                ? `AI confidence: ${kpis.forecast_confidence}% (lịch sử thanh toán)`
                : undefined
            }
            trendTone="neutral"
            footnote="Giống /dashboard/cashflow-forecast"
          />
        </div>

        <div className="grid w-full min-w-0 gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(17rem,22rem)] xl:grid-cols-[minmax(0,1fr)_minmax(18rem,24rem)]">
          <div className="min-w-0 space-y-4">
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <DebtDistribution />
              {arP && !ar ? (
                <div className="flex h-[320px] items-center justify-center rounded-xl border bg-white text-gray-500">
                  <Loader2 className="size-6 animate-spin" />
                </div>
              ) : (
                <AgingStackAreaChart
                  data={ar?.aging_stack ?? []}
                  insight={ar?.aging_insight ?? null}
                />
              )}
            </div>

            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <RecoverabilitySegmentBars segments={ar?.recoverability ?? []} />
              <IndustryDebtBars rows={ar?.industry_breakdown ?? []} />
            </div>

            <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-gray-100 px-4 py-3">
                <div className="flex items-center gap-2 min-w-0">
                  <h3 className="text-sm font-semibold text-gray-900">
                    Danh sách khách hàng ({meta?.customer_count ?? customers.length})
                  </h3>
                  <Badge variant="outline" className="text-[10px] border-violet-300 text-violet-800">
                    AI priority
                  </Badge>
                </div>
                <Link
                  to="/admin/accounting/receivables"
                  className="text-xs font-medium text-violet-700 hover:underline"
                >
                  Mở đầy đủ →
                </Link>
              </div>
              <div className="max-h-[480px] overflow-auto">
                <table className="w-full min-w-[920px] text-left text-xs">
                  <thead className="sticky top-0 z-10 bg-slate-50/95 backdrop-blur border-b border-gray-200">
                    <tr className="text-[10px] font-bold uppercase tracking-wide text-gray-500">
                      <th className="px-3 py-2">#</th>
                      <th className="px-3 py-2 min-w-[200px]">Khách hàng</th>
                      <th className="px-3 py-2">Nhóm</th>
                      <th className="px-3 py-2 text-right">Tổng nợ</th>
                      <th className="px-3 py-2 text-right">Quá hạn (ước)</th>
                      <th className="px-3 py-2 text-right">Risk</th>
                      <th className="px-3 py-2">Xu hướng 7 kỳ</th>
                      <th className="px-3 py-2 min-w-[160px]">Gợi ý</th>
                      <th className="px-3 py-2">Việc</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">
                    {dirP && !customers.length ? (
                      <tr>
                        <td colSpan={9} className="px-3 py-12 text-center text-gray-500">
                          <Loader2 className="inline size-5 animate-spin" /> Đang tải danh sách…
                        </td>
                      </tr>
                    ) : null}
                    {tableRows.map((c) => {
                      const rtp = riskTrendPct(c.risk_trend_7)
                      return (
                        <tr key={c.customer_id} className="hover:bg-violet-50/40">
                          <td className="px-3 py-2 tabular-nums text-gray-600">{c.rank}</td>
                          <td className="px-3 py-2">
                            <div className="font-semibold text-gray-900 line-clamp-2">{c.name}</div>
                            <div className="text-[10px] text-gray-500 font-mono">{c.customer_id}</div>
                          </td>
                          <td className="px-3 py-2">
                            <Badge variant="outline" className={cn("text-[10px] font-bold", groupBadgeClass(c.risk_level))}>
                              {riskGroupLetter(c.risk_level)}
                            </Badge>
                          </td>
                          <td className="px-3 py-2 text-right tabular-nums font-medium">
                            {fmtVndFromOutstanding(c.outstanding)}
                          </td>
                          <td className="px-3 py-2 text-right tabular-nums text-rose-700">
                            {overdueApprox(c)}
                          </td>
                          <td className="px-3 py-2 text-right tabular-nums">{c.risk_score}</td>
                          <td className="px-3 py-2">
                            <div className="flex items-center gap-1">
                              <TableRiskSparkline series={c.risk_trend_7} />
                              <span
                                className={cn(
                                  "text-[10px] font-semibold",
                                  rtp > 0 ? "text-rose-600" : rtp < 0 ? "text-emerald-600" : "text-gray-500"
                                )}
                              >
                                {rtp === 0 ? "—" : `${rtp > 0 ? "↑" : "↓"}${Math.abs(rtp)}`}
                              </span>
                            </div>
                          </td>
                          <td className="px-3 py-2 text-[11px] text-gray-700 line-clamp-2">{(c.hint || c.suggestion || "").slice(0, 120)}</td>
                          <td className="px-3 py-2">
                            <Button variant="outline" size="sm" className="h-7 text-[10px] px-2" asChild>
                              <Link to={`/admin/accounting/customers/${encodeURIComponent(c.customer_id)}`}>
                                Xử lý
                              </Link>
                            </Button>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Sidebar ~25% */}
          <aside className="min-w-0 space-y-4">
            <div className="rounded-xl border border-violet-200 bg-gradient-to-b from-white to-violet-50/50 p-4 shadow-sm">
              <div className="mb-3 flex items-center gap-2 text-violet-900">
                <Bot className="size-4" />
                <h3 className="text-sm font-bold uppercase tracking-wide">AI Collection Intelligence</h3>
              </div>

              <div className="mb-4 rounded-lg border border-white/80 bg-white/90 p-3 shadow-sm">
                <p className="text-[10px] font-bold uppercase text-gray-500">AI Alerts</p>
                <div className="mt-2 space-y-2 max-h-48 overflow-auto">
                  {alP ? (
                    <p className="text-xs text-gray-500">Đang tải…</p>
                  ) : (
                    alerts.slice(0, 5).map((a) => (
                      <div key={a.id} className="rounded-md border border-slate-100 bg-slate-50/80 px-2 py-1.5">
                        <p className="text-[11px] font-medium text-gray-900 leading-snug">{a.title}</p>
                        <p className="text-[10px] text-gray-500">{a.time}</p>
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className="mb-4 rounded-lg border border-white/80 bg-white/90 p-3 text-center shadow-sm">
                <p className="text-[10px] font-bold uppercase text-gray-500">Recovery forecast</p>
                <p className="mt-2 text-2xl font-black tabular-nums text-violet-700">
                  {kpis ? `${kpis.forecast_confidence}%` : "—"}
                </p>
                <p className="text-[11px] text-gray-600 mt-1">confidence · 30 ngày</p>
                <p className="text-sm font-bold text-gray-900 mt-2 tabular-nums">
                  {kpis ? fmtBillion(kpis.forecast_30d_billion) : "—"}
                </p>
                <p className="text-[10px] text-gray-500">dự báo thu (tỷ)</p>
              </div>

              <div>
                <p className="text-[10px] font-bold uppercase text-gray-500 mb-2">Gợi ý</p>
                {aiP ? (
                  <p className="text-xs text-gray-500">Đang tải…</p>
                ) : (
                  <ul className="list-disc space-y-1.5 pl-4 text-[11px] text-gray-800 marker:text-violet-500">
                    {(ai?.suggestions ?? ["Ưu tiên gọi top KH rủi ro cao", "Rà soát cam kết trong tuần"]).slice(0, 5).map((s, i) => (
                      <li key={i} className="leading-snug">
                        {s}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>

            <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
              <h3 className="text-xs font-bold uppercase tracking-wide text-gray-600">Today focus</h3>
              <ul className="mt-3 space-y-2">
                {tP ? (
                  <li className="text-xs text-gray-500">Đang tải việc…</li>
                ) : (
                  tasks.slice(0, 5).map((t) => (
                    <li key={t.id} className="flex gap-2 text-xs">
                      <span className="mt-0.5 size-1.5 shrink-0 rounded-full bg-violet-500" />
                      <span className="min-w-0 leading-snug text-gray-800">{t.title}</span>
                    </li>
                  ))
                )}
              </ul>
              <Button variant="link" className="mt-2 h-auto p-0 text-xs text-violet-700" asChild>
                <Link to="/admin/actions/tasks">Xem tất cả việc →</Link>
              </Button>
            </div>
          </aside>
        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
