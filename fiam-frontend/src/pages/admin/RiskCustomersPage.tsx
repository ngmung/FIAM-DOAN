import type { ReactNode } from "react"
import { useCallback, useEffect, useMemo, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import {
  AlertTriangle,
  ArrowUpRight,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  Clock,
  Flame,
  Loader2,
  Mail,
  MoreHorizontal,
  Phone,
  Sparkles,
  UserRound,
} from "lucide-react"
import { PieChart, Pie, Cell, ResponsiveContainer } from "recharts"

import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { AnalysisToolbar } from "@/components/analytics/AnalysisToolbar"
import type { AnalysisPeriodLabel } from "@/components/analytics/analysisPeriod"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { cn } from "@/lib/utils"
import {
  useAlerts,
  useCustomerDirectory,
  useKPI,
  usePatchReceivableState,
  useReminderCalendar,
  useTasks,
} from "@/hooks/useDashboard"
import type { CustomerDirectoryRow } from "@/types/dashboard"
import { apiErrorUserHint } from "@/lib/apiErrorHint"

// ── Trạng thái thu hồi ──────────────────────────────────────────────────────
const RECV_STATUS = [
  "Chờ xử lý",
  "Đã liên hệ",
  "Đã gửi nhắc nợ",
  "Cam kết thanh toán",
  "Escalated",
  "Đã thu hồi",
] as const

type RecvStatus = (typeof RECV_STATUS)[number]

const STATUS_META: Record<
  RecvStatus,
  { icon: React.ComponentType<{ className?: string }>; dot: string }
> = {
  "Chờ xử lý":          { icon: Clock,         dot: "bg-slate-400" },
  "Đã liên hệ":         { icon: Phone,         dot: "bg-sky-500"   },
  "Đã gửi nhắc nợ":     { icon: Mail,          dot: "bg-amber-500" },
  "Cam kết thanh toán":  { icon: Check,         dot: "bg-violet-500" },
  "Escalated":           { icon: ArrowUpRight,  dot: "bg-rose-600" },
  "Đã thu hồi":         { icon: CheckCircle2,  dot: "bg-emerald-500" },
}

function getStatusMeta(val: string) {
  return STATUS_META[val as RecvStatus] ?? { icon: Clock, dot: "bg-slate-400" }
}

// ── Helpers ──────────────────────────────────────────────────────────────────
function mondayISO(d = new Date()): string {
  const x = new Date(d)
  const day = x.getDay()
  const diff = day === 0 ? -6 : 1 - day
  x.setDate(x.getDate() + diff)
  const y = x.getFullYear()
  const m = String(x.getMonth() + 1).padStart(2, "0")
  const ds = String(x.getDate()).padStart(2, "0")
  return `${y}-${m}-${ds}`
}

function fmtTy(vnd: number) {
  if (!Number.isFinite(vnd) || vnd <= 0) return "—"
  if (vnd >= 1e9) return `${(vnd / 1e9).toFixed(2)} tỷ`
  if (vnd >= 1e6) return `${(vnd / 1e6).toFixed(0)} tr`
  return Math.round(vnd).toLocaleString("vi-VN")
}

function groupLetter(rl: string) {
  const u = (rl || "").toUpperCase()
  if (u === "LOW") return "A"
  if (u === "MEDIUM") return "B"
  if (u === "HIGH" || u === "CRITICAL") return "C"
  return "—"
}

function groupBadgeCls(rl: string) {
  const u = (rl || "").toUpperCase()
  if (u === "LOW") return "bg-emerald-100 text-emerald-800 border-emerald-200"
  if (u === "MEDIUM") return "bg-amber-100 text-amber-900 border-amber-200"
  if (u === "HIGH" || u === "CRITICAL") return "bg-rose-100 text-rose-800 border-rose-200"
  return "bg-slate-100 text-slate-700 border-slate-200"
}

/** Ánh xạ điểm rủi ro → nhãn + màu tiếng Việt */
function displayRiskBand(score: number): { label: string; cls: string } {
  if (score >= 85) return { label: "Rất cao", cls: "bg-rose-600 text-white border-rose-700" }
  if (score >= 70) return { label: "Cao",     cls: "bg-orange-500 text-white border-orange-600" }
  if (score >= 40) return { label: "Trung bình", cls: "bg-amber-400 text-amber-950 border-amber-500" }
  return { label: "Thấp", cls: "bg-emerald-100 text-emerald-800 border-emerald-200" }
}

function overdue90Amount(c: CustomerDirectoryRow): number {
  const o = c.outstanding ?? 0
  const b91 = Number(c.aging_buckets_pct?.b91)
  if (Number.isFinite(b91) && b91 > 0) return (o * b91) / 100
  const d = c.aging_display_days ?? c.aging_days_since_last_payment ?? 0
  if (typeof d === "number" && d < 5000 && d >= 90) return o
  return 0
}

function trend7dPct(series?: number[]) {
  const t = series ?? []
  if (t.length < 2) return 0
  return t[t.length - 1] - t[0]
}

function MiniRiskSpark({ series }: { series?: number[] }) {
  const s = series?.length ? series : [50, 50]
  const min = Math.min(...s)
  const max = Math.max(...s)
  const w = 72
  const h = 28
  const pad = 2
  const bad = trend7dPct(s) > 2
  const pts = s
    .map((v, i) => {
      const x = pad + (i / Math.max(1, s.length - 1)) * (w - 2 * pad)
      const yn = max === min ? 0.5 : (v - min) / (max - min)
      const y = pad + (1 - yn) * (h - 2 * pad)
      return `${x},${y}`
    })
    .join(" ")
  return (
    <svg width={w} height={h} className="shrink-0">
      <polyline fill="none" stroke={bad ? "#dc2626" : "#059669"} strokeWidth="1.75" points={pts} />
    </svg>
  )
}

type TabId = "all" | "high_risk" | "sla" | "no_response" | "overdue90" | "promise" | "high_default"

export default function RiskCustomersPage() {
  const [searchParams] = useSearchParams()
  const [period, setPeriod] = useState<AnalysisPeriodLabel>("6 tháng gần nhất")
  const [tab, setTab] = useState<TabId>("all")
  const [search, setSearch] = useState(searchParams.get("q") ?? "")
  const [page, setPage] = useState(1)
  const pageSize = 8

  useEffect(() => {
    const q = searchParams.get("q")
    if (q != null) setSearch(q)
  }, [searchParams])

  const { data: dir, isPending: dirP, isError: dirErr, error: dirError } = useCustomerDirectory()
  const { data: kpi } = useKPI()
  const { data: alerts = [], isPending: alP } = useAlerts(12)
  const { data: tasks = [], isPending: tP } = useTasks(8)
  const { data: cal } = useReminderCalendar(mondayISO())
  const patchRecv = usePatchReceivableState()

  const customers = dir?.customers ?? []
  const kpis = dir?.kpis

  const promiseNameSet = useMemo(() => {
    const ev = [...(cal?.today_events ?? []), ...(cal?.events ?? [])]
    const s = new Set<string>()
    for (const e of ev) {
      const n = (e.customer_name || "").trim()
      if (n) s.add(n.toLowerCase())
    }
    return s
  }, [cal])

  const tabFiltered = useCallback(
    (rows: CustomerDirectoryRow[]) => {
      let r = rows
      if (search.trim()) {
        const q = search.trim().toLowerCase()
        r = r.filter(
          (c) =>
            c.name.toLowerCase().includes(q) ||
            c.customer_id.toLowerCase().includes(q) ||
            (c.hint || "").toLowerCase().includes(q)
        )
      }
      switch (tab) {
        case "high_risk":
          return r.filter((c) => c.risk_score > 70)
        case "sla":
          return r.filter((c) => (c.sla_days_overdue ?? 0) > 0)
        case "no_response":
          return r.filter(
            (c) =>
              String(c.collection_status || "").includes("Chờ") &&
              (c.months_no_payment_3m ?? 0) >= 1 &&
              c.risk_score >= 45
          )
        case "overdue90":
          return r.filter((c) => {
            const d = c.aging_display_days ?? c.aging_days_since_last_payment ?? 0
            return typeof d === "number" && d < 5000 && d >= 90
          })
        case "promise":
          return r.filter((c) => promiseNameSet.has(c.name.trim().toLowerCase()))
        case "high_default":
          return r.filter((c) => (c.risk_probability ?? 0) >= 0.85)
        default:
          return r
      }
    },
    [search, tab, promiseNameSet]
  )

  const filtered = useMemo(() => tabFiltered(customers), [customers, tabFiltered])

  const counts = useMemo(() => {
    const noSearch = customers
    const cHigh = noSearch.filter((c) => c.risk_score > 70).length
    const cSla = noSearch.filter((c) => (c.sla_days_overdue ?? 0) > 0).length
    const cNr = noSearch.filter(
      (c) =>
        String(c.collection_status || "").includes("Chờ") &&
        (c.months_no_payment_3m ?? 0) >= 1 &&
        c.risk_score >= 45
    ).length
    const c90 = noSearch.filter((c) => {
      const d = c.aging_display_days ?? c.aging_days_since_last_payment ?? 0
      return typeof d === "number" && d < 5000 && d >= 90
    }).length
    const cPromCal = cal?.kpis?.commitment_today?.count
    const cProm =
      typeof cPromCal === "number"
        ? cPromCal
        : noSearch.filter((c) => promiseNameSet.has(c.name.trim().toLowerCase())).length
    const cDef = noSearch.filter((c) => (c.risk_probability ?? 0) >= 0.85).length
    return { all: noSearch.length, high_risk: cHigh, sla: cSla, no_response: cNr, overdue90: c90, promise: cProm, high_default: cDef }
  }, [customers, promiseNameSet, cal])

  useEffect(() => { setPage(1) }, [tab, search])

  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize))
  const safePage = Math.min(page, pageCount)
  const pageRows = filtered.slice((safePage - 1) * pageSize, safePage * pageSize)

  const avgScore = useMemo(() => {
    if (!customers.length) return 0
    const s = customers.reduce((a, c) => a + c.risk_score, 0)
    return Math.round(s / customers.length)
  }, [customers])

  const avgScoreTrendPct = useMemo(() => {
    let num = 0; let den = 0
    for (const c of customers) {
      const t = c.risk_trend_7
      if (t && t.length >= 2) { den += 1; num += t[t.length - 1] - t[0] }
    }
    if (!den) return 0
    return Math.round(num / den)
  }, [customers])

  const highRiskSparkDelta = useMemo(() => {
    const sp = kpi?.high_risk_count.sparkline
    if (!sp || sp.length < 2) return 0
    return sp[sp.length - 1] - sp[sp.length - 2]
  }, [kpi])

  const distribution = useMemo(() => {
    const buckets = [
      { id: "crit", label: "Rất cao (85–100)", min: 85, max: 101, color: "#dc2626", count: 0 },
      { id: "high", label: "Cao (70–84)",      min: 70, max: 85,  color: "#ea580c", count: 0 },
      { id: "med",  label: "Trung bình (40–69)", min: 40, max: 70, color: "#ca8a04", count: 0 },
      { id: "low",  label: "Thấp (<40)",        min: 0,  max: 40,  color: "#16a34a", count: 0 },
    ]
    for (const c of customers) {
      const s = c.risk_score
      for (const b of buckets) {
        if (s >= b.min && s < b.max) { b.count += 1; break }
      }
    }
    const total = customers.length || 1
    return buckets.map((b) => ({ ...b, pct: Math.round((b.count / total) * 1000) / 10 }))
  }, [customers])

  const donutData = distribution.map((d) => ({
    name: d.label.split("(")[0].trim(),
    value: d.count,
    color: d.color,
  }))

  const totalDebtTrend = kpi?.debt?.trend ?? 0

  return (
    <ErpWorkbenchShell
      shellHome={{ to: "/admin", label: "Làm việc" }}
      breadcrumbs={[{ label: "Phân tích", to: "/admin/analytics/debt" }, { label: "Rủi ro khách hàng" }]}
      subtitleFullWidth
      title={
        <span className="flex items-center gap-3">
          <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-violet-600 text-sm font-bold text-white shadow-md">
            3
          </span>
          <span className="text-xl font-bold tracking-tight text-gray-900">Rủi ro khách hàng</span>
        </span>
      }
      subtitle="Danh mục cập nhật từ mart + task store — GET /dashboard/customer-directory, /kpi, /alerts, /tasks, /reminder-calendar."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <AnalysisToolbar
            period={period}
            onPeriodChange={setPeriod}
            dateRangeLabel={dir?.meta?.latest_month ? `Mart: ${dir.meta.latest_month}` : null}
          />
          <Button variant="outline" size="sm" className="h-8 text-xs">Bộ lọc</Button>
          <Button size="sm" className="h-8 bg-violet-600 text-xs text-white hover:bg-violet-700" asChild>
            <Link to="/admin">AI Command Center</Link>
          </Button>
        </div>
      }
    >
      <div className="w-full min-w-0 space-y-4">
        {dirErr ? (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900">
            <p className="font-semibold">Không tải danh sách rủi ro</p>
            <p className="mt-1 text-xs">{apiErrorUserHint(dirError)}</p>
          </div>
        ) : null}

        {/* ── KPI row ── */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
          <KpiCard
            title="KH rủi ro cao"
            value={dirP ? "…" : String(kpis?.ai_high_risk.count ?? 0)}
            sub={
              highRiskSparkDelta !== 0
                ? `${highRiskSparkDelta > 0 ? "↑" : "↓"} ${Math.abs(highRiskSparkDelta)} so với kỳ mart trước`
                : "Theo /dashboard/kpi"
            }
            tone="rose"
            icon={Flame}
          />
          <KpiCard
            title="Điểm rủi ro TB"
            value={dirP ? "…" : String(avgScore)}
            sub={
              avgScoreTrendPct !== 0
                ? `${avgScoreTrendPct > 0 ? "↑" : "↓"} ${Math.abs(avgScoreTrendPct)} điểm TB (7 kỳ mart)`
                : "Trung bình điểm trên danh mục"
            }
            tone="rose"
            icon={Sparkles}
            extra={<MiniAvgSpark customers={customers} />}
          />
          <KpiCard
            title="Nợ quá hạn"
            value={dirP ? "…" : kpis?.total_debt.label ?? "—"}
            sub={
              totalDebtTrend !== 0
                ? `${totalDebtTrend > 0 ? "↑" : "↓"} ${Math.abs(totalDebtTrend).toFixed(1)}% (KPI debt trend)`
                : (kpis?.total_debt.delta_label ?? "Theo mart")
            }
            tone="violet"
            icon={AlertTriangle}
          />
          <KpiCard
            title="Khách vượt SLA"
            value={dirP ? "…" : String(kpis?.over_sla.count ?? 0)}
            sub={`${kpis?.over_sla.pct_of_tracked ?? 0}% trên danh mục theo dõi`}
            tone="rose"
            icon={AlertTriangle}
          />
          <KpiCard
            title="Dự báo vỡ nợ >85%"
            value={dirP ? "…" : String(counts.high_default)}
            sub="risk_probability ≥ 85% (mart)"
            tone="amber"
            icon={Bot}
          />
        </div>

        <div className="flex flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,1fr)_280px] xl:grid-cols-[minmax(0,1fr)_300px]">
          <div className="min-w-0 space-y-3">
            {/* Tabs */}
            <div className="flex flex-wrap gap-2 border-b border-slate-200 pb-2">
              <TabBtn active={tab === "all"} onClick={() => setTab("all")}>Tất cả ({counts.all})</TabBtn>
              <TabBtn active={tab === "high_risk"} onClick={() => setTab("high_risk")}>Rủi ro cao ({counts.high_risk})</TabBtn>
              <TabBtn active={tab === "sla"} onClick={() => setTab("sla")}>SLA vượt hạn ({counts.sla})</TabBtn>
              <TabBtn active={tab === "no_response"} onClick={() => setTab("no_response")}>Không phản hồi ({counts.no_response})</TabBtn>
              <TabBtn active={tab === "overdue90"} onClick={() => setTab("overdue90")}>Quá hạn &gt;90 ngày ({counts.overdue90})</TabBtn>
              <TabBtn active={tab === "promise"} onClick={() => setTab("promise")}>Cam kết đến hạn ({counts.promise})</TabBtn>
              <TabBtn active={tab === "high_default"} onClick={() => setTab("high_default")}>Dự báo vỡ nợ ({counts.high_default})</TabBtn>
            </div>

            <div className="flex gap-2">
              <input
                type="search"
                placeholder="Tìm khách hàng, mã KH…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="max-w-md flex-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm shadow-sm focus:outline-none focus:ring-2 focus:ring-violet-300"
              />
            </div>

            {/* Table — overflow-x-auto bọc ngoài, overflow-visible trong để dropdown không bị clip */}
            <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
              <div className="max-w-full overflow-x-auto">
                <table className="w-full min-w-[1100px] text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50">
                    <tr className="text-[10px] font-bold uppercase tracking-wide text-slate-500">
                      <th className="px-3 py-3">#</th>
                      <th className="px-3 py-3">Khách hàng</th>
                      <th className="px-3 py-3 text-center">Nhóm</th>
                      <th className="px-3 py-3 text-right">Điểm rủi ro</th>
                      <th className="px-3 py-3 text-center">Mức rủi ro</th>
                      <th className="px-3 py-3 text-right">Nợ quá hạn</th>
                      <th className="px-3 py-3 text-right">&gt;90 ngày</th>
                      <th className="px-3 py-3">Xu hướng (7D)</th>
                      <th className="px-3 py-3 min-w-[170px]">AI insight</th>
                      <th className="px-3 py-3 text-center min-w-[160px]">Trạng thái</th>
                      <th className="px-3 py-3 w-24">Hành động</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {dirP ? (
                      <tr>
                        <td colSpan={11} className="px-4 py-12 text-center text-slate-500">
                          <Loader2 className="inline size-5 animate-spin" /> Đang tải…
                        </td>
                      </tr>
                    ) : null}
                    {!dirP &&
                      pageRows.map((c) => {
                        const band = displayRiskBand(c.risk_score)
                        const t7 = trend7dPct(c.risk_trend_7)
                        const o90 = overdue90Amount(c)
                        return (
                          <tr key={c.customer_id} className="hover:bg-violet-50/30">
                            <td className="px-3 py-3 text-slate-500">{c.rank}</td>
                            <td className="px-3 py-3 max-w-[200px]">
                              <div className="truncate font-semibold text-slate-900" title={c.name}>
                                {c.name}
                              </div>
                              <div className="font-mono text-[10px] text-slate-400">{c.customer_id}</div>
                            </td>
                            <td className="px-3 py-3 text-center">
                              <Badge variant="outline" className={cn("text-[10px] font-bold", groupBadgeCls(c.risk_level))}>
                                {groupLetter(c.risk_level)}
                              </Badge>
                            </td>
                            <td className="px-3 py-3 text-right tabular-nums font-semibold text-slate-900">
                              {c.risk_score}
                            </td>
                            <td className="px-3 py-3 text-center">
                              <Badge className={cn("text-[10px] font-semibold border whitespace-nowrap", band.cls)}>
                                {band.label}
                              </Badge>
                            </td>
                            <td className="px-3 py-3 text-right tabular-nums text-rose-700 font-medium">
                              {fmtTy(c.outstanding)}
                            </td>
                            <td className="px-3 py-3 text-right tabular-nums text-slate-600">
                              {o90 > 0 ? fmtTy(o90) : "—"}
                            </td>
                            <td className="px-3 py-3">
                              <div className="flex items-center gap-1">
                                <MiniRiskSpark series={c.risk_trend_7} />
                                <span
                                  className={cn(
                                    "text-[10px] font-bold",
                                    t7 > 0 ? "text-rose-600" : t7 < 0 ? "text-emerald-600" : "text-slate-400"
                                  )}
                                >
                                  {t7 === 0 ? "—" : `${t7 > 0 ? "↑" : "↓"}${Math.abs(t7)}%`}
                                </span>
                              </div>
                            </td>
                            <td className="px-3 py-3">
                              <ul className="list-disc space-y-0.5 pl-3 text-[10px] text-slate-600 marker:text-violet-400">
                                {(c.ai_detection_bullets?.length
                                  ? c.ai_detection_bullets
                                  : [c.hint || c.suggestion || "—"]
                                )
                                  .filter(Boolean)
                                  .slice(0, 3)
                                  .map((b, i) => (
                                    <li key={i} className="line-clamp-2">{b}</li>
                                  ))}
                              </ul>
                            </td>
                            <td className="px-3 py-3 text-center">
                              <StatusDropdown
                                current={c.collection_status || "Chờ xử lý"}
                                onPick={(st) => patchRecv.mutate({ customer_id: c.customer_id, status: st })}
                                busy={patchRecv.isPending}
                              />
                            </td>
                            <td className="px-3 py-3">
                              <div className="flex items-center gap-0.5">
                                <Button variant="ghost" size="icon" className="size-7 text-slate-500 hover:text-slate-800" title="Liên hệ">
                                  <Phone className="size-3.5" aria-hidden />
                                </Button>
                                <Button variant="ghost" size="icon" className="size-7" asChild title="Hồ sơ KH">
                                  <Link to={`/admin/accounting/customers/${encodeURIComponent(c.customer_id)}`}>
                                    <UserRound className="size-3.5 text-slate-500 hover:text-slate-800" />
                                  </Link>
                                </Button>
                                <DropdownMenu>
                                  <DropdownMenuTrigger asChild>
                                    <Button variant="ghost" size="icon" className="size-7">
                                      <MoreHorizontal className="size-3.5 text-slate-500" />
                                    </Button>
                                  </DropdownMenuTrigger>
                                  <DropdownMenuContent align="end" className="text-xs">
                                    <DropdownMenuItem asChild>
                                      <Link to={`/admin/accounting/receivables?q=${encodeURIComponent(c.name)}`}>
                                        Danh sách KH (tìm)
                                      </Link>
                                    </DropdownMenuItem>
                                  </DropdownMenuContent>
                                </DropdownMenu>
                              </div>
                            </td>
                          </tr>
                        )
                      })}
                  </tbody>
                </table>
              </div>

              {/* Pagination */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 px-3 py-2 text-[11px] text-slate-500">
                <span>
                  {filtered.length === 0
                    ? "Không có dữ liệu"
                    : `Hiển thị ${(safePage - 1) * pageSize + 1}–${Math.min(safePage * pageSize, filtered.length)} của ${filtered.length} khách hàng`}
                </span>
                <div className="flex items-center gap-1">
                  <Button variant="outline" size="sm" className="h-7 text-xs" disabled={safePage <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>←</Button>
                  {Array.from({ length: Math.min(5, pageCount) }, (_, i) => {
                    const p = i + 1
                    return (
                      <Button key={p} variant={safePage === p ? "default" : "outline"} size="sm" className="h-7 min-w-7 px-2 text-xs" onClick={() => setPage(p)}>
                        {p}
                      </Button>
                    )
                  })}
                  {pageCount > 5 ? <span className="px-1">…</span> : null}
                  <Button variant="outline" size="sm" className="h-7 text-xs" disabled={safePage >= pageCount} onClick={() => setPage((p) => Math.min(pageCount, p + 1))}>→</Button>
                </div>
              </div>
            </div>
          </div>

          {/* Sidebar */}
          <aside className="min-w-0 space-y-4">
            <div className="rounded-xl border border-violet-200 bg-gradient-to-b from-white to-violet-50/40 p-4 shadow-sm">
              <div className="mb-3 flex items-center gap-2 text-violet-900">
                <Bot className="size-4" />
                <h3 className="text-xs font-bold uppercase tracking-wide">AI Risk Intelligence</h3>
              </div>

              <p className="text-[10px] font-bold uppercase text-slate-500">Cảnh báo rủi ro</p>
              <ul className="mt-2 max-h-44 space-y-2 overflow-auto text-[11px]">
                {alP ? (
                  <li className="text-slate-500">Đang tải…</li>
                ) : (
                  alerts.slice(0, 6).map((a) => (
                    <li key={a.id} className="flex gap-2 rounded-md border border-white/80 bg-white/90 p-2 shadow-sm">
                      <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-amber-600" />
                      <span className="leading-snug text-slate-800">{a.title}</span>
                    </li>
                  ))
                )}
              </ul>

              <p className="mt-4 text-[10px] font-bold uppercase text-slate-500">Phân bổ rủi ro</p>
              <div className="mt-2 flex items-center gap-3">
                <div className="relative h-36 w-36 shrink-0">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie data={donutData} dataKey="value" cx="50%" cy="50%" innerRadius={40} outerRadius={58} paddingAngle={2}>
                        {donutData.map((e, i) => <Cell key={i} fill={e.color} />)}
                      </Pie>
                    </PieChart>
                  </ResponsiveContainer>
                  <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
                    <span className="text-[10px] text-slate-500">KH</span>
                    <span className="text-lg font-black text-slate-900">{customers.length}</span>
                  </div>
                </div>
                <ul className="min-w-0 flex-1 space-y-1.5 text-[10px]">
                  {distribution.map((d) => (
                    <li key={d.id} className="flex items-center justify-between gap-1">
                      <span className="flex min-w-0 items-center gap-1.5">
                        <span className="size-2 shrink-0 rounded-full" style={{ backgroundColor: d.color }} />
                        <span className="truncate text-slate-700">{d.label}</span>
                      </span>
                      <span className="shrink-0 tabular-nums font-semibold text-slate-900">
                        {d.count} ({d.pct}%)
                      </span>
                    </li>
                  ))}
                </ul>
              </div>

              <p className="mt-4 text-[10px] font-bold uppercase text-slate-500">Khuyến nghị AI</p>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-[11px] text-slate-800 marker:text-violet-600">
                <li>Ưu tiên {kpis?.ai_high_risk.count ?? 0} KH có điểm &gt;70 và SLA quá hạn.</li>
                <li>Rà soát nhóm điểm rất cao / cao trong biểu đồ phân bổ.</li>
                <li>Cập nhật trạng thái thu hồi qua PATCH /dashboard/receivables/state.</li>
              </ul>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <p className="text-xs font-bold uppercase tracking-wide text-slate-600">Việc hôm nay</p>
              <ul className="mt-3 space-y-2 text-xs text-slate-800">
                {tP ? (
                  <li className="text-slate-500">Đang tải…</li>
                ) : (
                  tasks.slice(0, 5).map((t) => (
                    <li key={t.id} className="flex gap-2">
                      <span className="mt-1 size-1.5 shrink-0 rounded-full bg-violet-500" />
                      <span>{t.title}</span>
                    </li>
                  ))
                )}
              </ul>
              <Link to="/admin/actions/tasks" className="mt-2 inline-block text-xs font-medium text-violet-700 hover:underline">
                Xem tất cả →
              </Link>
            </div>
          </aside>
        </div>

        <p className="text-[10px] text-slate-400">
          Bộ lọc "{period}" đồng bộ toolbar phân tích; dữ liệu bảng lấy từ mart mới nhất (customer-directory).
        </p>
      </div>
    </ErpWorkbenchShell>
  )
}

// ── Sub-components ────────────────────────────────────────────────────────────

function KpiCard({
  title,
  value,
  sub,
  tone,
  icon: Icon,
  extra,
}: {
  title: string
  value: string
  sub: string
  tone: "rose" | "violet" | "amber"
  icon: typeof Flame
  extra?: ReactNode
}) {
  const ring =
    tone === "rose"
      ? "border-rose-100 bg-rose-50/40"
      : tone === "violet"
        ? "border-violet-100 bg-violet-50/40"
        : "border-amber-100 bg-amber-50/40"
  const iconBg =
    tone === "rose" ? "bg-rose-600" : tone === "violet" ? "bg-violet-600" : "bg-amber-600"
  return (
    <div className={cn("rounded-xl border-2 p-4 shadow-sm", ring)}>
      <div className="flex items-start justify-between gap-2">
        <p className="text-[11px] font-bold tracking-wide text-slate-600">{title}</p>
        <div className={cn("rounded-lg p-1.5 text-white shadow", iconBg)}>
          <Icon className="size-3.5" />
        </div>
      </div>
      <p className="mt-2 text-2xl font-black tabular-nums text-slate-900">{value}</p>
      <p className="mt-1 text-[11px] font-medium leading-snug text-slate-500">{sub}</p>
      {extra ? <div className="mt-2">{extra}</div> : null}
    </div>
  )
}

function TabBtn({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "rounded-full border px-3 py-1.5 text-[11px] font-semibold transition-colors",
        active
          ? "border-violet-600 bg-violet-600 text-white shadow-sm"
          : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
      )}
    >
      {children}
    </button>
  )
}

function MiniAvgSpark({ customers }: { customers: CustomerDirectoryRow[] }) {
  const pts = useMemo(() => {
    const acc = Array.from({ length: 7 }, () => 0)
    const cnt = Array.from({ length: 7 }, () => 0)
    for (const c of customers) {
      const s = c.risk_trend_7
      if (!s || s.length < 7) continue
      for (let i = 0; i < 7; i++) { acc[i] += s[i]; cnt[i] += 1 }
    }
    if (!cnt.some((n) => n > 0)) return [45, 48, 52, 56, 60, 64, 68]
    return acc.map((a, i) => (cnt[i] ? a / cnt[i] : 0))
  }, [customers])
  const min = Math.min(...pts); const max = Math.max(...pts)
  const w = 96; const h = 24
  const poly = pts.map((v, i) => {
    const x = 2 + (i / 6) * (w - 4)
    const yn = max === min ? 0.5 : (v - min) / (max - min)
    const y = 2 + (1 - yn) * (h - 4)
    return `${x},${y}`
  }).join(" ")
  return (
    <svg width={w} height={h} className="text-rose-600">
      <polyline fill="none" stroke="currentColor" strokeWidth="1.5" points={poly} />
    </svg>
  )
}

function StatusDropdown({
  current,
  onPick,
  busy,
}: {
  current: string
  onPick: (s: string) => void
  busy: boolean
}) {
  const meta = getStatusMeta(current)

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="outline"
          size="sm"
          className="h-7 w-full max-w-[155px] justify-between gap-1.5 px-2.5 text-[11px] font-medium text-slate-700 border-slate-200 hover:border-slate-300"
          disabled={busy}
        >
          {busy ? (
            <span className="flex items-center gap-1.5">
              <Loader2 className="size-3 animate-spin" />
              <span>Đang lưu…</span>
            </span>
          ) : (
            <span className="flex min-w-0 items-center gap-1.5">
              <span className={cn("size-2 shrink-0 rounded-full", meta.dot)} />
              <span className="truncate">{current}</span>
            </span>
          )}
          <ChevronDown className="size-3 shrink-0 opacity-50" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" sideOffset={4} className="w-52 text-xs">
        {RECV_STATUS.map((s) => {
          const m = getStatusMeta(s)
          const ItemIcon = m.icon
          const isActive = s === current
          return (
            <DropdownMenuItem
              key={s}
              className={cn("flex cursor-pointer items-center gap-2 text-xs", isActive && "bg-violet-50 text-violet-800")}
              onClick={() => onPick(s)}
            >
              <span className={cn("flex size-5 shrink-0 items-center justify-center rounded", isActive ? "bg-violet-100 text-violet-700" : "bg-slate-100 text-slate-500")}>
                <ItemIcon className="size-3" />
              </span>
              <span className="flex-1">{s}</span>
              {isActive && <Check className="size-3 text-violet-600" />}
            </DropdownMenuItem>
          )
        })}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
