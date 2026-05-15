import { useCallback, useEffect, useMemo, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import {
  AlertTriangle,
  Filter,
  Loader2,
  Mail,
  Phone,
  Users,
  Wallet,
  X,
  TrendingUp,
} from "lucide-react"
import {
  Line,
  LineChart,
  Pie,
  PieChart,
  Cell,
  ResponsiveContainer,
  XAxis,
  YAxis,
  Tooltip as RTooltip,
} from "recharts"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { matchesVnSearch } from "@/lib/searchNormalize"
import type { CustomerDirectoryRow, CustomerDirectoryUrgent } from "@/types/dashboard"
import {
  useCustomerDirectory,
  useCustomerPayments,
  usePatchReceivableState,
  useRiskExplain,
} from "@/hooks/useDashboard"

const fmt = (n: number) => new Intl.NumberFormat("vi-VN").format(n)

const statusOptions = [
  "Chờ xử lý",
  "Đã liên hệ",
  "Đã gửi nhắc nợ",
  "Cam kết thanh toán",
  "Escalated",
  "Đã thu",
] as const

const AGING_PIE_COLORS = ["#22c55e", "#eab308", "#f97316", "#dc2626"]

function agingLine(c: CustomerDirectoryRow): string {
  const d = c.aging_display_days ?? c.aging_days_since_last_payment
  if (d != null && typeof d === "number" && d > 0 && d < 5000) return `${d} ngày`
  const u = c.risk_level.toUpperCase()
  if (u === "HIGH") return "Ước > 60 ngày (mức rủi ro)"
  if (u === "MEDIUM") return "Ước 30–60 ngày"
  if (u === "LOW") return "< 30 ngày hoặc ổn định"
  return "—"
}

function riskBadgeClass(score: number): string {
  if (score >= 85) return "bg-rose-600 text-white"
  if (score >= 70) return "bg-orange-500 text-white"
  if (score >= 50) return "bg-amber-400 text-slate-900"
  return "bg-emerald-600 text-white"
}

function KpiCard({
  title,
  value,
  sub,
  icon: Icon,
  tone,
}: {
  title: string
  value: string | number
  sub: string
  icon: typeof Users
  tone: "slate" | "rose" | "violet" | "amber" | "emerald"
}) {
  const ring =
    tone === "rose"
      ? "border-rose-200 bg-rose-50/80"
      : tone === "violet"
        ? "border-violet-200 bg-violet-50/80"
        : tone === "amber"
          ? "border-amber-200 bg-amber-50/80"
          : tone === "emerald"
            ? "border-emerald-200 bg-emerald-50/80"
            : "border-slate-200 bg-white"
  return (
    <div className={cn("rounded-xl border-2 px-4 py-3 shadow-sm", ring)}>
      <div className="flex items-center gap-2 text-slate-600">
        <Icon className="size-4 shrink-0 opacity-80" />
        <span className="text-[10px] font-extrabold uppercase tracking-wide">{title}</span>
      </div>
      <p className="mt-1.5 text-2xl font-black tabular-nums text-slate-900">{value}</p>
      <p className="text-[11px] font-medium text-slate-600 mt-0.5">{sub}</p>
    </div>
  )
}

function DrawerTrend({ series }: { series: number[] }) {
  const data = (series.length ? series : [0]).map((v, i) => ({ i: i + 1, v }))
  return (
    <div className="h-36 w-full mt-2">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 4, right: 4, left: 0, bottom: 0 }}>
          <XAxis dataKey="i" tick={{ fontSize: 10 }} tickLine={false} />
          <YAxis domain={["dataMin - 5", "dataMax + 5"]} tick={{ fontSize: 10 }} width={28} />
          <RTooltip
            formatter={(v) => [typeof v === "number" ? `${v}` : "—", "Risk"]}
          />
          <Line type="monotone" dataKey="v" stroke="#7c3aed" strokeWidth={2} dot={{ r: 3 }} />
        </LineChart>
      </ResponsiveContainer>
      <p className="text-[10px] text-slate-500 mt-1">Xu hướng điểm risk (7 kỳ mart gần nhất)</p>
    </div>
  )
}

function DrawerAgingDonut({ buckets }: { buckets?: Record<string, number> | null }) {
  const b = buckets ?? {}
  const raw = [
    { name: "0–30d", value: Math.max(0, Number(b.b0_30) || 0) },
    { name: "31–60d", value: Math.max(0, Number(b.b31_60) || 0) },
    { name: "61–90d", value: Math.max(0, Number(b.b61_90) || 0) },
    { name: ">90d", value: Math.max(0, Number(b.b91) || 0) },
  ]
  const data = raw.filter((x) => x.value > 0)
  if (!data.length) {
    return <p className="text-xs text-slate-500 py-6 text-center">Chưa có phân bổ aging từ mart</p>
  }
  return (
    <div className="h-40 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie data={data} dataKey="value" innerRadius={40} outerRadius={58} paddingAngle={2}>
            {data.map((_, i) => (
              <Cell key={i} fill={AGING_PIE_COLORS[i % AGING_PIE_COLORS.length]} />
            ))}
          </Pie>
          <RTooltip
            formatter={(v) => [typeof v === "number" ? `${v.toFixed(0)}%` : "—", ""]}
          />
        </PieChart>
      </ResponsiveContainer>
    </div>
  )
}

function workflowSteps(status: string) {
  const order = [
    "Chờ xử lý",
    "Đã liên hệ",
    "Đã gửi nhắc nợ",
    "Cam kết thanh toán",
    "Đã thu",
  ]
  let i = order.indexOf(status)
  if (i < 0) i = 0
  return order.map((label, idx) => ({
    label,
    done: idx < i,
    current: idx === i,
  }))
}

/** Danh sách công nợ / KH — mock FIAM: KPI từ GET /dashboard/customer-directory, đồng bộ mart. */
export default function AccountantReceivablesPage() {
  const [searchParams] = useSearchParams()
  const initialQ = searchParams.get("q") ?? ""

  const { data: dir, isPending, isError, error } = useCustomerDirectory()
  const patchRecv = usePatchReceivableState()

  const [search, setSearch] = useState(initialQ)
  const [level, setLevel] = useState("ALL")
  const [queueF, setQueueF] = useState<"all" | "over_sla" | "high_risk">("all")
  const [statusF, setStatusF] = useState("all")
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [drawerTab, setDrawerTab] = useState<"overview" | "debt" | "history" | "notes">("overview")
  const [noteDraft, setNoteDraft] = useState("")

  useEffect(() => {
    const q = searchParams.get("q")
    if (q != null) setSearch(q)
  }, [searchParams])

  const rows = dir?.customers ?? []
  const kpis = dir?.kpis
  const urgent = dir?.urgent_customers ?? []

  const selected = useMemo(
    () => rows.find((r) => r.customer_id === selectedId) ?? null,
    [rows, selectedId]
  )

  const { data: explain } = useRiskExplain(selectedId)
  const { data: payHistory = [], isPending: payPending } = useCustomerPayments(selected?.customer_id, {
    enabled: !!selected?.customer_id && drawerTab === "history",
  })

  useEffect(() => {
    if (!selected?.customer_id) return
    try {
      const n = localStorage.getItem(`fiam_recv_note_${selected.customer_id}`)
      setNoteDraft(n ?? "")
    } catch {
      setNoteDraft("")
    }
  }, [selected?.customer_id])

  const saveLocalNote = useCallback(() => {
    if (!selected?.customer_id) return
    try {
      localStorage.setItem(`fiam_recv_note_${selected.customer_id}`, noteDraft)
    } catch {
      /* ignore */
    }
  }, [selected?.customer_id, noteDraft])

  const assignees = useMemo(() => {
    const s = new Set<string>()
    for (const r of rows) {
      const a = (r.assignee ?? "").trim()
      if (a) s.add(a)
    }
    return [...s].sort()
  }, [rows])

  const filtered = useMemo(() => {
    let data = [...rows]
    if (search.trim()) {
      data = data.filter((c) =>
        matchesVnSearch(search, [c.name, c.customer_id, c.hint, c.suggestion, c.assignee, c.tax_id])
      )
    }
    if (level !== "ALL") {
      data = data.filter((c) => c.risk_level.toUpperCase() === level)
    }
    if (queueF === "over_sla") {
      data = data.filter((c) => (c.sla_days_overdue ?? 0) > 0)
    }
    if (queueF === "high_risk") {
      data = data.filter((c) => c.risk_score >= 70)
    }
    if (statusF !== "all") {
      data = data.filter((c) => (c.collection_status ?? "Chờ xử lý") === statusF)
    }
    return data
  }, [rows, search, level, queueF, statusF])

  async function saveStatus(customer_id: string, status: string) {
    try {
      await patchRecv.mutateAsync({ customer_id, status })
    } catch {
      /* toast optional */
    }
  }

  async function saveAssignee(customer_id: string, assignee: string) {
    try {
      await patchRecv.mutateAsync({ customer_id, assignee })
    } catch {
      /* ignore */
    }
  }

  function resetFilters() {
    setSearch("")
    setLevel("ALL")
    setQueueF("all")
    setStatusF("all")
  }

  const custExplain = explain?.customer

  return (
    <ErpWorkbenchShell
      breadcrumbs={[
        { label: "Làm việc" },
        { label: "Công nợ & khách hàng" },
        { label: "Danh sách khách hàng" },
      ]}
      title="Danh sách công nợ / khách hàng"
      subtitle="KPI và bảng từ GET /dashboard/customer-directory (mart + task store). Cùng nguồn dữ liệu với /dashboard/risk-customers."
      actions={
        <Link to="/admin/accounting">
          <Button type="button" size="sm" variant="outline" className="text-xs">
            ← Dashboard kế toán
          </Button>
        </Link>
      }
    >
      <div className={cn("relative w-full min-w-0 space-y-4 pr-0", selected && "xl:pr-[432px]")}>
        {kpis ? (
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            <KpiCard
              icon={Users}
              tone="slate"
              title="KH có nợ phải thu"
              value={kpis.overdue_customers.count}
              sub={
                kpis.overdue_customers.delta_vs_prev_month >= 0
                  ? `+${kpis.overdue_customers.delta_vs_prev_month} so với snapshot tháng trước (mart)`
                  : `${kpis.overdue_customers.delta_vs_prev_month} so với tháng trước`
              }
            />
            <KpiCard
              icon={Wallet}
              tone="rose"
              title="Tổng dư nợ"
              value={kpis.total_debt.label}
              sub={`${kpis.total_debt.delta_label} VND vs tháng trước (ước từ collection_gap)`}
            />
            <KpiCard
              icon={AlertTriangle}
              tone="violet"
              title="AI rủi ro cao"
              value={kpis.ai_high_risk.count}
              sub={`${kpis.ai_high_risk.pct_of_tracked}% trên tổng KH đang theo dõi (score ≥ 70)`}
            />
            <KpiCard
              icon={AlertTriangle}
              tone="amber"
              title="Quá SLA"
              value={kpis.over_sla.count}
              sub={`${kpis.over_sla.pct_of_tracked}% (khớp việc có hạn quá hạn)`}
            />
            <KpiCard
              icon={TrendingUp}
              tone="emerald"
              title="Thu hồi (ước tuần)"
              value={kpis.recovery_week.label}
              sub={
                kpis.recovery_week.delta_pct >= 0
                  ? `+${kpis.recovery_week.delta_pct}% vs ước tuần kỳ trước (7/30 × Δ thanh toán)`
                  : `${kpis.recovery_week.delta_pct}% vs kỳ trước`
              }
            />
          </div>
        ) : isPending ? (
          <div className="h-24 rounded-xl border border-slate-200 bg-slate-50 animate-pulse" />
        ) : null}

        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Tìm khách hàng..."
            className="min-w-[180px] flex-1 max-w-md rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm"
          />
          <select
            value={level}
            onChange={(e) => setLevel(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2 py-2 text-xs font-semibold"
          >
            <option value="ALL">Mức rủi ro: tất cả</option>
            <option value="HIGH">Cao</option>
            <option value="MEDIUM">Trung bình</option>
            <option value="LOW">Thấp</option>
          </select>
          <select
            value={queueF}
            onChange={(e) => setQueueF(e.target.value as "all" | "over_sla" | "high_risk")}
            className="rounded-lg border border-slate-200 bg-white px-2 py-2 text-xs font-semibold"
          >
            <option value="all">Ưu tiên queue: tất cả</option>
            <option value="over_sla">Quá SLA (việc)</option>
            <option value="high_risk">Risk ≥ 70</option>
          </select>
          <select
            value={statusF}
            onChange={(e) => setStatusF(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2 py-2 text-xs font-semibold max-w-[160px]"
          >
            <option value="all">Trạng thái: tất cả</option>
            {statusOptions.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </select>
          <Button type="button" variant="outline" size="sm" className="text-xs gap-1" onClick={resetFilters}>
            <Filter className="size-3.5" /> Bộ lọc lại
          </Button>
          {isPending ? (
            <span className="inline-flex items-center gap-1 text-xs text-slate-500">
              <Loader2 className="size-3.5 animate-spin" /> Đang tải…
            </span>
          ) : null}
          {isError ? (
            <span className="text-xs text-rose-600">{(error as Error)?.message ?? "Lỗi tải dữ liệu"}</span>
          ) : null}
        </div>

        {urgent.length > 0 ? (
          <div className="rounded-xl border border-rose-200 bg-gradient-to-r from-rose-50/90 to-white px-4 py-3 shadow-sm">
            <p className="text-[11px] font-black uppercase tracking-wide text-rose-800">
              {urgent.length} khách hàng cần xử lý ngay hôm nay
            </p>
            <div className="mt-2 flex gap-3 overflow-x-auto pb-1 scrollbar-thin">
              {urgent.map((u: CustomerDirectoryUrgent) => (
                <div
                  key={u.customer_id}
                  className="min-w-[220px] rounded-lg border border-rose-100 bg-white p-3 shadow-sm"
                >
                  <div className="text-xs font-bold text-slate-900 line-clamp-2">{u.name}</div>
                  <div className="text-sm font-black text-rose-700 mt-1">{u.outstanding_label}</div>
                  <div className="text-[10px] text-rose-600 font-semibold mt-0.5">{u.sla_caption}</div>
                  <div className="flex items-center justify-between mt-2 gap-2">
                    <span
                      className={cn(
                        "text-[10px] font-bold px-2 py-0.5 rounded-full text-white",
                        riskBadgeClass(u.risk_score)
                      )}
                    >
                      AI {u.risk_score}
                    </span>
                    <button
                      type="button"
                      className="text-[10px] font-bold text-teal-700 hover:underline"
                      onClick={() => {
                        setSelectedId(u.customer_id)
                        setDrawerTab("overview")
                      }}
                    >
                      Chi tiết
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : null}

        <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-sm min-w-[900px]">
              <thead className="bg-slate-50 text-left text-[10px] uppercase text-slate-600 border-b border-slate-100">
                <tr>
                  <th className="px-3 py-2 font-bold w-10">#</th>
                  <th className="px-3 py-2 font-bold">Khách hàng</th>
                  <th className="px-3 py-2 font-bold">Nợ chưa thu</th>
                  <th className="px-3 py-2 font-bold">Aging</th>
                  <th className="px-3 py-2 font-bold">AI Risk</th>
                  <th className="px-3 py-2 font-bold">Trạng thái</th>
                  <th className="px-3 py-2 font-bold">Phụ trách</th>
                  <th className="px-3 py-2 font-bold w-24">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((c, i) => (
                  <tr
                    key={c.customer_id}
                    role="button"
                    tabIndex={0}
                    onClick={() => {
                      setSelectedId(c.customer_id)
                      setDrawerTab("overview")
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault()
                        setSelectedId(c.customer_id)
                        setDrawerTab("overview")
                      }
                    }}
                    className={cn(
                      "border-b border-slate-100 cursor-pointer transition-colors",
                      selectedId === c.customer_id
                        ? "bg-sky-50 ring-1 ring-inset ring-sky-200"
                        : "hover:bg-slate-50/80"
                    )}
                  >
                    <td className="px-3 py-2.5 text-slate-500 tabular-nums">{i + 1}</td>
                    <td className="px-3 py-2.5">
                      <div className="font-semibold text-slate-900">{c.name}</div>
                      <div className="text-[11px] text-slate-500 font-mono">
                        {c.customer_id}
                        {c.tax_id ? ` · MST ${c.tax_id}` : ""}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 font-bold text-rose-600 tabular-nums">{fmt(c.outstanding)}</td>
                    <td className="px-3 py-2.5 text-xs text-slate-700 max-w-[140px]">{agingLine(c)}</td>
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-2">
                        <span
                          className={cn(
                            "inline-flex size-9 items-center justify-center rounded-full text-xs font-black text-white shadow-sm",
                            riskBadgeClass(c.risk_score)
                          )}
                        >
                          {c.risk_score}
                        </span>
                        <span className="text-[11px] font-bold text-slate-600">{c.risk_grade ?? "—"}</span>
                      </div>
                    </td>
                    <td className="px-3 py-2.5" onClick={(e) => e.stopPropagation()}>
                      <select
                        value={c.collection_status ?? "Chờ xử lý"}
                        disabled={patchRecv.isPending}
                        onChange={(e) => {
                          void saveStatus(c.customer_id, e.target.value)
                        }}
                        className="max-w-[150px] rounded-lg border border-slate-200 text-[11px] py-1.5 px-2 bg-white"
                      >
                        {statusOptions.map((o) => (
                          <option key={o} value={o}>
                            {o}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="px-3 py-2.5" onClick={(e) => e.stopPropagation()}>
                      <input
                        key={`${c.customer_id}-${c.assignee ?? ""}`}
                        list={`assignees-${c.customer_id}`}
                        type="text"
                        defaultValue={c.assignee ?? ""}
                        disabled={patchRecv.isPending}
                        onBlur={(e) => {
                          const v = e.target.value.trim()
                          if (v !== (c.assignee ?? "").trim()) void saveAssignee(c.customer_id, v)
                        }}
                        placeholder="Assignee…"
                        className="w-[120px] rounded-lg border border-slate-200 text-[11px] py-1.5 px-2"
                      />
                      <datalist id={`assignees-${c.customer_id}`}>
                        {assignees.map((a) => (
                          <option key={a} value={a} />
                        ))}
                      </datalist>
                    </td>
                    <td className="px-3 py-2.5" onClick={(e) => e.stopPropagation()}>
                      <div className="flex gap-1">
                        <Button size="icon" variant="ghost" className="size-8 text-emerald-600" type="button" asChild>
                          <a href={`tel:`} title="Gọi (nhập SĐT CRM)" aria-label="Gọi" onClick={(ev) => ev.preventDefault()}>
                            <Phone className="size-4" />
                          </a>
                        </Button>
                        <Button size="icon" variant="ghost" className="size-8 text-sky-600" type="button" asChild>
                          <a href={`mailto:`} title="Email" aria-label="Email" onClick={(ev) => ev.preventDefault()}>
                            <Mail className="size-4" />
                          </a>
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!isPending && filtered.length === 0 ? (
            <div className="p-10 text-center text-sm text-slate-500">Không có bản ghi phù hợp.</div>
          ) : null}
        </div>
      </div>

      {/* Drawer chi tiết */}
      {selected ? (
        <>
          <button
            type="button"
            className="fixed inset-0 z-40 bg-slate-900/25 xl:bg-slate-900/10"
            aria-label="Đóng"
            onClick={() => setSelectedId(null)}
          />
          <aside className="fixed top-0 right-0 z-50 h-full w-full max-w-[432px] border-l border-slate-200 bg-white shadow-2xl flex flex-col overflow-hidden">
            <div className="flex items-start justify-between gap-2 p-4 border-b border-slate-100 bg-gradient-to-b from-slate-50 to-white">
              <div className="min-w-0">
                <h2 className="text-sm font-bold text-slate-900 leading-snug">{selected.name}</h2>
                <p className="text-[11px] font-mono text-slate-500 mt-0.5">{selected.customer_id}</p>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {selected.risk_score >= 70 ? (
                  <span className="text-[10px] font-bold px-2 py-0.5 rounded border border-rose-300 bg-rose-50 text-rose-800">
                    RỦI RO CAO
                  </span>
                ) : null}
                <Button size="icon" variant="ghost" className="size-8" onClick={() => setSelectedId(null)}>
                  <X className="size-4" />
                </Button>
              </div>
            </div>

            <div className="flex flex-wrap gap-0.5 p-2 border-b border-slate-100 bg-white">
              {(
                [
                  ["overview", "Tổng quan"],
                  ["debt", "Công nợ chi tiết"],
                  ["history", "Lịch sử"],
                  ["notes", "Ghi chú"],
                ] as const
              ).map(([k, lab]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setDrawerTab(k)}
                  className={cn(
                    "flex-1 min-w-[72px] text-[10px] font-bold py-2 rounded-md transition-colors",
                    drawerTab === k ? "bg-slate-900 text-white shadow" : "text-slate-600 hover:bg-slate-50"
                  )}
                >
                  {lab}
                </button>
              ))}
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-4 text-[12px]">
              {drawerTab === "overview" ? (
                <>
                  <div className="grid grid-cols-2 gap-2 text-xs">
                    <div className="rounded-lg border border-slate-100 bg-slate-50/80 p-2">
                      <div className="text-slate-500">MST</div>
                      <div className="font-semibold">{selected.tax_id || "—"}</div>
                    </div>
                    <div className="rounded-lg border border-slate-100 bg-slate-50/80 p-2">
                      <div className="text-slate-500">Điện thoại</div>
                      <div className="font-semibold">—</div>
                    </div>
                    <div className="rounded-lg border border-slate-100 bg-slate-50/80 p-2 col-span-2">
                      <div className="text-slate-500">Email</div>
                      <div className="font-semibold">—</div>
                    </div>
                    <div className="rounded-lg border border-slate-100 bg-slate-50/80 p-2 col-span-2">
                      <div className="text-slate-500">Tổng dư nợ (mart)</div>
                      <div className="font-bold text-rose-600 text-base">{fmt(selected.outstanding)} VND</div>
                    </div>
                  </div>

                  <div className="rounded-xl border-2 border-violet-200 bg-violet-50/50 p-3">
                    <p className="text-[10px] font-black uppercase text-violet-900 mb-2">AI Insight</p>
                    <div className="flex gap-4 items-center">
                      <div
                        className={cn(
                          "size-20 rounded-full flex flex-col items-center justify-center text-white font-black shadow-md",
                          riskBadgeClass(selected.risk_score)
                        )}
                      >
                        <span className="text-lg leading-none">{selected.risk_score}</span>
                        <span className="text-[9px] opacity-90">/100</span>
                      </div>
                      <div className="flex-1 min-w-0">
                        <p className="text-[11px] font-semibold text-violet-950">
                          Độ tin cậy mô hình (ước): {selected.ai_confidence_pct ?? "—"}%
                        </p>
                        <ul className="mt-2 space-y-1 text-[11px] text-slate-700 list-disc pl-4">
                          {(selected.ai_detection_bullets ?? []).slice(0, 4).map((t, i) => (
                            <li key={i}>{t}</li>
                          ))}
                          {custExplain?.factors?.slice(0, 2).map((f, i) => (
                            <li key={`f-${i}`}>
                              {f.label}: {f.value_hint}
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  </div>

                  <DrawerTrend series={selected.risk_trend_7 ?? []} />

                  <div>
                    <p className="text-[10px] font-bold uppercase text-slate-600 mb-1">Phân bổ aging (ước)</p>
                    <DrawerAgingDonut buckets={selected.aging_buckets_pct} />
                  </div>

                  <div>
                    <p className="text-[10px] font-bold uppercase text-slate-600 mb-2">Tiến trình xử lý</p>
                    <div className="flex flex-wrap gap-2">
                      {workflowSteps(selected.collection_status ?? "Chờ xử lý").map((s) => (
                        <span
                          key={s.label}
                          className={cn(
                            "text-[10px] font-bold px-2 py-1 rounded-full border",
                            s.done
                              ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                              : s.current
                                ? "bg-sky-50 border-sky-300 text-sky-900"
                                : "bg-white border-slate-200 text-slate-400"
                          )}
                        >
                          {s.label}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2 pt-2">
                    <Button
                      type="button"
                      className="h-10 text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white"
                      onClick={() => alert("Thêm SĐT vào CRM để gọi — dữ liệu mart chưa có số điện thoại.")}
                    >
                      Gọi KH
                    </Button>
                    <Button
                      type="button"
                      className="h-10 text-xs font-bold bg-sky-600 hover:bg-sky-700 text-white"
                      onClick={() => alert("Thêm email vào CRM — dữ liệu mart chưa có email.")}
                    >
                      Gửi email
                    </Button>
                    <Button variant="outline" className="h-9 text-[11px] col-span-2" type="button" asChild>
                      <Link
                        to={`/admin/accounting/customers/${encodeURIComponent(selected.customer_id)}`}
                        state={{ customerName: selected.name }}
                      >
                        Action Center đầy đủ →
                      </Link>
                    </Button>
                  </div>
                </>
              ) : null}

              {drawerTab === "debt" ? (
                <section className="space-y-3">
                  <p className="text-xs text-slate-600">
                    Dư nợ chưa thu:{" "}
                    <strong className="text-rose-600 tabular-nums">{fmt(selected.outstanding)}</strong> · Lũy kế bán{" "}
                    {fmt(selected.total_sales)} · Đã thu {fmt(selected.total_payment)}
                  </p>
                  <DrawerAgingDonut buckets={selected.aging_buckets_pct} />
                  <DrawerTrend series={selected.risk_trend_7 ?? []} />
                  <p className="text-[11px] text-slate-500">{selected.hint || selected.suggestion}</p>
                </section>
              ) : null}

              {drawerTab === "history" ? (
                <section>
                  {payPending ? (
                    <Loader2 className="size-6 animate-spin text-slate-400" />
                  ) : payHistory.length === 0 ? (
                    <p className="text-slate-500">Chưa có lịch sử tháng từ mart.</p>
                  ) : (
                    <ul className="space-y-2">
                      {[...payHistory].reverse().map((p) => (
                        <li key={p.month} className="rounded-lg border border-slate-100 bg-slate-50/80 px-3 py-2">
                          <div className="font-mono text-[11px] text-slate-500">{p.month}</div>
                          <div className="text-xs">
                            Bán: {fmt(p.total_sales)} · Thu: {fmt(p.total_payment)} · Gap: {fmt(p.collection_gap)}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              ) : null}

              {drawerTab === "notes" ? (
                <section className="space-y-2">
                  <p className="text-xs text-slate-500">Ghi chú lưu cục bộ trên trình duyệt (chưa đồng bộ server).</p>
                  <textarea
                    value={noteDraft}
                    onChange={(e) => setNoteDraft(e.target.value)}
                    className="w-full min-h-[140px] rounded-lg border border-slate-200 p-2 text-sm"
                    placeholder="Nhập ghi chú…"
                  />
                  <Button type="button" size="sm" className="text-xs" onClick={saveLocalNote}>
                    Lưu ghi chú
                  </Button>
                </section>
              ) : null}
            </div>
          </aside>
        </>
      ) : null}
    </ErpWorkbenchShell>
  )
}
