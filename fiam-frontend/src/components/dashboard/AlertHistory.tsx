import {
  AlertCircle,
  TrendingDown,
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Link as LinkIcon,
  Phone,
  Mail,
  Plus,
  StickyNote,
  Clock,
  ChevronRight,
  X,
  Shield,
  CheckCheck,
  Bell,
  Activity,
  User,
  Zap,
  BarChart2,
} from "lucide-react"
import { useCallback, useEffect, useMemo, useState } from "react"
import { Link } from "react-router-dom"
import { PieChart, Pie, Cell, ResponsiveContainer } from "recharts"
import { cn } from "@/lib/utils"
import { useAlerts, useAIInsight, useCreateCustomTask } from "@/hooks/useDashboard"
import type { AlertItem } from "@/types/dashboard"
import { Button } from "@/components/ui/button"
import {
  loadAlertStatuses,
  saveAlertStatuses,
  type AlertProcessStatus,
} from "@/lib/alertStatusStore"

// ─── icon map (unchanged) ────────────────────────────────────────────────────
const iconMap: Record<
  AlertItem["icon"],
  { Icon: React.ComponentType<{ className?: string }>; iconBg: string; iconColor: string }
> = {
  "alert-circle": { Icon: AlertCircle, iconBg: "bg-rose-50", iconColor: "text-rose-500" },
  "alert-triangle": { Icon: AlertTriangle, iconBg: "bg-amber-50", iconColor: "text-amber-500" },
  "trending-down": { Icon: TrendingDown, iconBg: "bg-orange-50", iconColor: "text-orange-500" },
  "check-circle": { Icon: CheckCircle2, iconBg: "bg-sky-50", iconColor: "text-sky-500" },
}

// ─── legacy level colors (widget variant) ───────────────────────────────────
const levelColors: Record<AlertItem["level"], string> = {
  Cao: "bg-rose-100 text-rose-700",
  "Trung bình": "bg-amber-100 text-amber-700",
  Thấp: "bg-slate-100 text-slate-600",
}

const statusLabel: Record<AlertProcessStatus, string> = {
  pending: "Chưa xử lý",
  processing: "Đang xử lý",
  done: "Đã xử lý",
}

const statusBadge: Record<AlertProcessStatus, string> = {
  pending: "bg-slate-100 text-slate-800 border-slate-200",
  processing: "bg-sky-100 text-sky-900 border-sky-200",
  done: "bg-emerald-100 text-emerald-900 border-emerald-200",
}

// ─── severity derivation ─────────────────────────────────────────────────────
type SeverityLevel = "critical" | "high" | "medium" | "low"
type SeverityFilter = "all" | SeverityLevel

function deriveSeverity(a: AlertItem): SeverityLevel {
  if (a.level === "Cao" && a.icon === "alert-circle") return "critical"
  if (a.level === "Cao") return "high"
  if (a.level === "Trung bình") return "medium"
  return "low"
}

function deriveRiskScore(a: AlertItem): number {
  const s = deriveSeverity(a)
  const hash = a.id.split("").reduce((acc, c) => acc + c.charCodeAt(0), 0)
  if (s === "critical") return 85 + (hash % 15)
  if (s === "high") return 65 + (hash % 20)
  if (s === "medium") return 35 + (hash % 30)
  return 10 + (hash % 25)
}

const severityConfig = {
  critical: {
    label: "Critical",
    badge: "bg-rose-100 text-rose-700 border border-rose-200",
    glyph: "bg-rose-500",
    rowHover: "hover:bg-rose-50/30",
    rowSelected: "bg-rose-50/60 border-l-[3px] border-l-rose-400",
    scoreColor: "text-rose-600",
    donutColor: "#f43f5e",
    kpiAccent: "bg-rose-500",
    kpiBorder: "border-rose-100",
  },
  high: {
    label: "High",
    badge: "bg-orange-100 text-orange-700 border border-orange-200",
    glyph: "bg-orange-500",
    rowHover: "hover:bg-orange-50/30",
    rowSelected: "bg-orange-50/60 border-l-[3px] border-l-orange-400",
    scoreColor: "text-orange-600",
    donutColor: "#f97316",
    kpiAccent: "bg-orange-500",
    kpiBorder: "border-orange-100",
  },
  medium: {
    label: "Medium",
    badge: "bg-amber-100 text-amber-700 border border-amber-200",
    glyph: "bg-amber-400",
    rowHover: "hover:bg-amber-50/30",
    rowSelected: "bg-amber-50/60 border-l-[3px] border-l-amber-400",
    scoreColor: "text-amber-600",
    donutColor: "#f59e0b",
    kpiAccent: "bg-amber-500",
    kpiBorder: "border-amber-100",
  },
  low: {
    label: "Low",
    badge: "bg-slate-100 text-slate-600 border border-slate-200",
    glyph: "bg-slate-400",
    rowHover: "hover:bg-slate-50/30",
    rowSelected: "bg-slate-50/60 border-l-[3px] border-l-slate-300",
    scoreColor: "text-slate-500",
    donutColor: "#94a3b8",
    kpiAccent: "bg-slate-500",
    kpiBorder: "border-slate-100",
  },
} as const

// ─── tab types (unchanged business logic) ────────────────────────────────────
type AlertTab = "all" | "alert" | "recommendation" | "system"

function alertCategory(a: AlertItem): Exclude<AlertTab, "all"> {
  if (a.id === "r5_summary") return "system"
  if (a.id === "r3_revenue_drop" || a.id === "r4_risk_increase") return "recommendation"
  return "alert"
}

// ─── helpers (unchanged) ─────────────────────────────────────────────────────
function extractEntity(title: string): string {
  const m = title.match(/^(.+?)\s+nợ\s+[\d.]+/)
  if (m) return m[1].trim()
  if (title.trim().toLowerCase().startsWith("doanh thu")) return "Doanh thu"
  if (title.includes("Số KH rủi ro")) return "Danh mục KH"
  if (title.toLowerCase().includes("theo dõi")) return "Toàn hệ thống"
  if (title.length > 36) return `${title.slice(0, 34)}…`
  return title
}

function parsePeriodKey(timeField: string): string | null {
  const t = timeField.trim()
  const m = t.match(/^(\d{4}-\d{2})/)
  return m ? m[1] : null
}

// ─── DonutScore ──────────────────────────────────────────────────────────────
function DonutScore({ score, severity }: { score: number; severity: SeverityLevel }) {
  const cfg = severityConfig[severity]
  const data = [{ v: score }, { v: 100 - score }]
  return (
    <div className="relative w-20 h-20 flex-shrink-0">
      <ResponsiveContainer width="100%" height="100%">
        <PieChart>
          <Pie
            data={data}
            dataKey="v"
            cx="50%"
            cy="50%"
            innerRadius="62%"
            outerRadius="82%"
            startAngle={90}
            endAngle={-270}
            strokeWidth={0}
          >
            <Cell fill={cfg.donutColor} />
            <Cell fill="#f1f5f9" />
          </Pie>
        </PieChart>
      </ResponsiveContainer>
      <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
        <span className={cn("text-lg font-bold tabular-nums leading-none", cfg.scoreColor)}>{score}</span>
        <span className="text-[9px] text-slate-400 font-medium uppercase tracking-wide">risk</span>
      </div>
    </div>
  )
}

// ─── KpiCard ─────────────────────────────────────────────────────────────────
function KpiCard({
  label,
  value,
  icon: Ico,
  accentBg,
  borderColor,
}: {
  label: string
  value: number
  icon: React.ComponentType<{ className?: string }>
  accentBg: string
  borderColor: string
}) {
  return (
    <div className={cn("rounded-2xl bg-white border shadow-sm p-4 flex items-center gap-3 min-w-0", borderColor)}>
      <div className={cn("w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0", accentBg)}>
        <Ico className="w-5 h-5 text-white" />
      </div>
      <div className="min-w-0">
        <p className="text-2xl font-bold tabular-nums text-gray-900 leading-none">{value}</p>
        <p className="text-xs text-gray-500 mt-0.5 leading-tight truncate">{label}</p>
      </div>
    </div>
  )
}

// ─── AlertDetailPanel ────────────────────────────────────────────────────────
function AlertDetailPanel({
  alert,
  status,
  onStatusChange,
  insightRootCause,
  insightSuggestions,
  onCreateTask,
  onClose,
}: {
  alert: AlertItem
  status: AlertProcessStatus
  onStatusChange: (id: string, s: AlertProcessStatus) => void
  insightRootCause: string | undefined
  insightSuggestions: string[] | undefined
  onCreateTask: (title: string) => void
  onClose: () => void
}) {
  const style = iconMap[alert.icon] ?? iconMap["alert-circle"]
  const Icon = style.Icon
  const sev = deriveSeverity(alert)
  const cfg = severityConfig[sev]
  const score = deriveRiskScore(alert)
  const entity = extractEntity(alert.title)
  const [showNote, setShowNote] = useState(false)
  const [note, setNote] = useState("")

  return (
    <div className="flex flex-col h-full bg-white overflow-hidden">
      {/* panel header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-gray-100 bg-gradient-to-r from-violet-50/60 to-white flex-shrink-0">
        <div className="flex items-center gap-2">
          <div className={cn("w-7 h-7 rounded-lg flex items-center justify-center", style.iconBg)}>
            <Icon className={cn("w-3.5 h-3.5", style.iconColor)} />
          </div>
          <span className={cn("text-[11px] font-bold px-2 py-0.5 rounded-full", cfg.badge)}>{cfg.label}</span>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="text-gray-400 hover:text-gray-600 p-1 rounded-lg hover:bg-gray-100 transition-colors"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* scrollable body */}
      <div className="flex-1 overflow-y-auto px-4 py-3 space-y-4 min-h-0">
        {/* entity + title */}
        <div className="space-y-1">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold text-violet-600 uppercase tracking-wide">
            <User className="w-3.5 h-3.5" />
            {entity}
          </div>
          <p className="text-sm font-semibold text-gray-900 leading-snug">{alert.title}</p>
        </div>

        {/* donut + meta */}
        <div className="rounded-xl bg-gradient-to-br from-slate-50 to-violet-50/30 border border-slate-100 p-3 flex items-center gap-4">
          <DonutScore score={score} severity={sev} />
          <div className="flex-1 grid grid-cols-1 gap-1.5 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-gray-500">Severity</span>
              <span className={cn("font-bold px-2 py-0.5 rounded-full text-[11px]", cfg.badge)}>{cfg.label}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-gray-500">Phát hiện</span>
              <span className="font-medium text-gray-800 tabular-nums">{alert.time}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-gray-500">Trạng thái</span>
              <span className={cn("font-semibold px-2 py-0.5 rounded border text-[11px]", statusBadge[status])}>
                {statusLabel[status]}
              </span>
            </div>
          </div>
        </div>

        {/* AI Analysis */}
        {insightRootCause && (
          <div>
            <div className="flex items-center gap-1.5 mb-1.5">
              <Zap className="w-3.5 h-3.5 text-violet-500" />
              <span className="text-[11px] font-bold text-gray-700 uppercase tracking-wide">AI Phân tích</span>
            </div>
            <p className="text-xs text-gray-600 leading-relaxed bg-violet-50/50 rounded-xl px-3 py-2 border border-violet-100/70">
              {insightRootCause}
            </p>
          </div>
        )}

        {/* AI Recommendations */}
        {insightSuggestions && insightSuggestions.length > 0 && (
          <div>
            <div className="flex items-center gap-1.5 mb-1.5">
              <Shield className="w-3.5 h-3.5 text-blue-500" />
              <span className="text-[11px] font-bold text-gray-700 uppercase tracking-wide">Khuyến nghị</span>
            </div>
            <ul className="space-y-1.5">
              {insightSuggestions.slice(0, 3).map((s, i) => (
                <li key={i} className="flex items-start gap-2 text-xs text-gray-600 leading-relaxed">
                  <ChevronRight className="w-3 h-3 text-blue-400 mt-0.5 flex-shrink-0" />
                  {s}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Activity timeline */}
        <div>
          <div className="flex items-center gap-1.5 mb-2">
            <Activity className="w-3.5 h-3.5 text-gray-400" />
            <span className="text-[11px] font-bold text-gray-700 uppercase tracking-wide">Timeline</span>
          </div>
          <div className="pl-3 border-l-2 border-slate-100 space-y-2">
            <div className="flex items-center gap-2 text-[11px] text-gray-500">
              <Clock className="w-3 h-3 flex-shrink-0" />
              <span>{alert.time} — Cảnh báo phát hiện</span>
            </div>
            {status === "processing" && (
              <div className="flex items-center gap-2 text-[11px] text-sky-600">
                <Loader2 className="w-3 h-3 flex-shrink-0 animate-spin" />
                <span>Đang xử lý</span>
              </div>
            )}
            {status === "done" && (
              <div className="flex items-center gap-2 text-[11px] text-emerald-600">
                <CheckCircle2 className="w-3 h-3 flex-shrink-0" />
                <span>Đã xử lý xong</span>
              </div>
            )}
          </div>
        </div>

        {/* Status change */}
        <div>
          <span className="text-[11px] font-bold text-gray-700 uppercase tracking-wide block mb-1.5">Cập nhật trạng thái</span>
          <select
            className={cn(
              "w-full text-xs font-medium rounded-lg border px-2 py-1.5 bg-white transition-colors",
              statusBadge[status]
            )}
            value={status}
            onChange={(e) => onStatusChange(alert.id, e.target.value as AlertProcessStatus)}
          >
            <option value="pending">{statusLabel.pending}</option>
            <option value="processing">{statusLabel.processing}</option>
            <option value="done">{statusLabel.done}</option>
          </select>
        </div>

        {/* Note textarea */}
        {showNote && (
          <div className="space-y-2">
            <textarea
              className="w-full text-xs border border-gray-200 rounded-xl px-3 py-2 resize-none focus:outline-none focus:ring-1 focus:ring-violet-300 placeholder:text-gray-300"
              rows={3}
              placeholder="Thêm ghi chú..."
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
            <div className="flex gap-2">
              <Button
                type="button"
                size="sm"
                className="text-xs h-7 bg-violet-600 hover:bg-violet-700"
                onClick={() => { setShowNote(false); setNote("") }}
              >
                Lưu ghi chú
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                className="text-xs h-7"
                onClick={() => { setShowNote(false); setNote("") }}
              >
                Hủy
              </Button>
            </div>
          </div>
        )}
      </div>

      {/* footer quick actions */}
      <div className="flex-shrink-0 px-4 py-3 border-t border-gray-100 space-y-3 bg-gray-50/50">
        <div className="grid grid-cols-4 gap-1.5">
          {(
            [
              { Ico: Phone, label: "Gọi", cls: "text-emerald-600 bg-emerald-50 hover:bg-emerald-100", fn: () => window.alert(`Gọi cho: ${entity}`) },
              { Ico: Mail, label: "Email", cls: "text-blue-600 bg-blue-50 hover:bg-blue-100", fn: () => window.alert(`Gửi email: ${entity}`) },
              { Ico: Plus, label: "Tạo việc", cls: "text-violet-600 bg-violet-50 hover:bg-violet-100", fn: () => onCreateTask(`Xử lý cảnh báo: ${alert.title}`) },
              { Ico: StickyNote, label: "Ghi chú", cls: "text-amber-600 bg-amber-50 hover:bg-amber-100", fn: () => setShowNote(true) },
            ] as const
          ).map(({ Ico, label, cls, fn }) => (
            <button
              key={label}
              type="button"
              onClick={fn}
              className={cn(
                "flex flex-col items-center gap-1 py-2 rounded-xl transition-colors text-[10px] font-medium",
                cls
              )}
            >
              <Ico className="w-4 h-4" />
              {label}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={() => onStatusChange(alert.id, status === "done" ? "pending" : "done")}
          className={cn(
            "w-full flex items-center justify-center gap-2 py-2 rounded-xl text-xs font-bold transition-all",
            status === "done"
              ? "bg-emerald-100 text-emerald-700 hover:bg-emerald-200"
              : "bg-violet-600 text-white hover:bg-violet-700 shadow-sm shadow-violet-200"
          )}
        >
          <CheckCheck className="w-4 h-4" />
          {status === "done" ? "✓ Đã xử lý" : "Đánh dấu đã xử lý"}
        </button>
      </div>
    </div>
  )
}

// ─── AlertHistory ─────────────────────────────────────────────────────────────
type AlertHistoryProps = {
  /** `widget`: danh sách gọn cho dashboard · `page`: bảng enterprise đầy đủ */
  variant?: "widget" | "page"
}

export default function AlertHistory({ variant = "widget" }: AlertHistoryProps) {
  const limit = variant === "page" ? 80 : 10
  const { data: alerts, isLoading, isPending, isError } = useAlerts(limit)
  const { data: insight } = useAIInsight()
  const createTask = useCreateCustomTask()

  const [tab, setTab] = useState<AlertTab>("all")
  const [severityFilter, setSeverityFilter] = useState<SeverityFilter>("all")
  const [period, setPeriod] = useState<string>("all")
  const [statusFilter, setStatusFilter] = useState<"all" | AlertProcessStatus>("all")
  const [statusMap, setStatusMap] = useState<Record<string, AlertProcessStatus>>({})
  const [selectedId, setSelectedId] = useState<string | null>(null)

  useEffect(() => {
    setStatusMap(loadAlertStatuses())
  }, [])

  const setStatus = useCallback((id: string, s: AlertProcessStatus) => {
    setStatusMap((prev) => {
      const next = { ...prev, [id]: s }
      saveAlertStatuses(next)
      return next
    })
  }, [])

  const handleCreateTask = useCallback(
    (title: string) => {
      createTask.mutate({ title })
    },
    [createTask]
  )

  const periods = useMemo(() => {
    const set = new Set<string>()
    ;(alerts ?? []).forEach((a) => {
      const k = parsePeriodKey(a.time)
      if (k) set.add(k)
    })
    return Array.from(set).sort().reverse()
  }, [alerts])

  const kpiCounts = useMemo(() => {
    const base = { total: 0, critical: 0, high: 0, done: 0 }
    ;(alerts ?? []).forEach((a) => {
      base.total++
      const sev = deriveSeverity(a)
      if (sev === "critical") base.critical++
      if (sev === "high") base.high++
      if ((statusMap[a.id] ?? "pending") === "done") base.done++
    })
    return base
  }, [alerts, statusMap])

  const tabCounts = useMemo(() => {
    const base = { all: 0, critical: 0, high: 0, medium: 0, low: 0, recommendation: 0 }
    ;(alerts ?? []).forEach((a) => {
      base.all++
      const sev = deriveSeverity(a)
      base[sev]++
      if (alertCategory(a) === "recommendation") base.recommendation++
    })
    return base
  }, [alerts])

  const filtered = useMemo(() => {
    let rows = alerts ?? []
    if (tab !== "all") rows = rows.filter((a) => alertCategory(a) === tab)
    if (severityFilter !== "all") rows = rows.filter((a) => deriveSeverity(a) === severityFilter)
    if (statusFilter !== "all") rows = rows.filter((a) => (statusMap[a.id] ?? "pending") === statusFilter)
    if (period !== "all") rows = rows.filter((a) => parsePeriodKey(a.time) === period)
    return rows
  }, [alerts, tab, severityFilter, statusFilter, period, statusMap])

  const pageSize = variant === "page" ? 20 : 5
  const [page, setPage] = useState(0)
  const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize))
  const pageSafe = Math.min(page, totalPages - 1)
  const pageRows = filtered.slice(pageSafe * pageSize, pageSafe * pageSize + pageSize)

  useEffect(() => {
    setPage(0)
  }, [tab, severityFilter, statusFilter, period, filtered.length])

  const selectedAlert = useMemo(() => {
  if (selectedId) return (alerts ?? []).find((a) => a.id === selectedId) ?? null
  return pageRows[0] ?? filtered[0] ?? null
}, [selectedId, alerts, pageRows, filtered])

  // ── widget variant (unchanged logic, minimal style touch) ──────────────────
  if (variant === "widget") {
    return (
      <div className="bg-white rounded-xl border border-gray-200 p-5 h-full">
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-base font-semibold text-gray-900">Cảnh báo gần đây</h3>
          <Link
            to="/admin/ai/alerts"
            className="text-xs font-medium text-blue-600 hover:text-blue-700 transition-colors"
          >
            Trung tâm cảnh báo →
          </Link>
        </div>

        {(isLoading || isPending) && (
          <div className="flex items-center justify-center py-8">
            <Loader2 className="w-5 h-5 text-blue-600 animate-spin" />
            <span className="ml-2 text-sm text-gray-500">Đang tải...</span>
          </div>
        )}

        {isError && (
          <div className="flex items-center justify-center py-8 text-sm text-rose-500">
            Không thể tải lịch sử cảnh báo
          </div>
        )}

        {!isLoading && !isPending && !isError && (!alerts || alerts.length === 0) && (
          <div className="flex items-center justify-center py-8 text-sm text-gray-400">
            Chưa có cảnh báo nào
          </div>
        )}

        {!isLoading && !isPending && !isError && alerts && alerts.length > 0 && (
          <ul className="space-y-3">
            {alerts.slice(0, 4).map((a) => {
              const style = iconMap[a.icon] ?? iconMap["alert-circle"]
              const Icon = style.Icon
              const st = statusMap[a.id] ?? "pending"
              return (
                <li
                  key={a.id}
                  className="flex items-start gap-3 p-2 -mx-2 rounded-lg hover:bg-gray-50 transition-colors"
                >
                  <div
                    className={cn(
                      "w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0",
                      style.iconBg
                    )}
                  >
                    <Icon className={cn("w-4 h-4", style.iconColor)} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-gray-900 line-clamp-2">{a.title}</p>
                    <p className="text-xs text-gray-500 mt-0.5">{a.time}</p>
                    <p className="text-[10px] text-gray-400 mt-1">
                      {extractEntity(a.title)} ·{" "}
                      <span className={cn("font-medium px-1.5 py-0.5 rounded border", statusBadge[st])}>
                        {statusLabel[st]}
                      </span>
                    </p>
                  </div>
                  <span
                    className={cn(
                      "text-[10px] font-medium px-2 py-0.5 rounded-full flex-shrink-0",
                      levelColors[a.level]
                    )}
                  >
                    {a.level}
                  </span>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    )
  }

  // ── page variant — enterprise AI Risk Center ───────────────────────────────

  const unifiedTabs: {
    id: string
    label: string
    count: number
    onSelect: () => void
    active: boolean
  }[] = [
    {
      id: "all",
      label: "Tất cả",
      count: tabCounts.all,
      active: tab === "all" && severityFilter === "all",
      onSelect: () => { setTab("all"); setSeverityFilter("all") },
    },
    {
      id: "critical",
      label: "Critical",
      count: tabCounts.critical,
      active: severityFilter === "critical",
      onSelect: () => { setTab("all"); setSeverityFilter("critical") },
    },
    {
      id: "high",
      label: "High",
      count: tabCounts.high,
      active: severityFilter === "high",
      onSelect: () => { setTab("all"); setSeverityFilter("high") },
    },
    {
      id: "medium",
      label: "Medium",
      count: tabCounts.medium,
      active: severityFilter === "medium",
      onSelect: () => { setTab("all"); setSeverityFilter("medium") },
    },
    {
      id: "low",
      label: "Low",
      count: tabCounts.low,
      active: severityFilter === "low",
      onSelect: () => { setTab("all"); setSeverityFilter("low") },
    },
    {
      id: "recommendation",
      label: "Khuyến nghị",
      count: tabCounts.recommendation,
      active: tab === "recommendation",
      onSelect: () => { setTab("recommendation"); setSeverityFilter("all") },
    },
  ]

  return (
    <div className="space-y-4 w-full max-w-none min-w-0">
      {/* KPI cards */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <KpiCard
          label="Tổng cảnh báo"
          value={kpiCounts.total}
          icon={Bell}
          accentBg="bg-violet-600"
          borderColor="border-violet-100"
        />
        <KpiCard
          label="Critical"
          value={kpiCounts.critical}
          icon={AlertCircle}
          accentBg={severityConfig.critical.kpiAccent}
          borderColor={severityConfig.critical.kpiBorder}
        />
        <KpiCard
          label="High"
          value={kpiCounts.high}
          icon={AlertTriangle}
          accentBg={severityConfig.high.kpiAccent}
          borderColor={severityConfig.high.kpiBorder}
        />
        <KpiCard
          label="Đã xử lý"
          value={kpiCounts.done}
          icon={CheckCheck}
          accentBg="bg-emerald-600"
          borderColor="border-emerald-100"
        />
      </div>

      {/* main panel */}
      <div
  className={cn(
    "w-full rounded-2xl border border-gray-200 bg-white shadow-sm overflow-hidden",
    "grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_440px]"
  )}
>
        {/* left: filter bar + table */}
        <div className="flex flex-col min-w-0 overflow-hidden">
          {/* filter tabs */}
          <div className="px-4 pt-3 pb-0 border-b border-gray-100">
            <div className="flex flex-wrap gap-1.5 pb-3">
              {unifiedTabs.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={t.onSelect}
                  className={cn(
                    "px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all",
                    t.active
                      ? "border-violet-500 bg-violet-50 text-violet-800 shadow-sm"
                      : "border-gray-200 text-gray-600 hover:bg-gray-50 hover:border-gray-300"
                  )}
                >
                  {t.label}{" "}
                  <span className="tabular-nums opacity-60">({t.count})</span>
                </button>
              ))}
            </div>
          </div>

          {/* filter dropdowns */}
          <div className="px-4 py-2.5 flex flex-wrap gap-3 border-b border-gray-100 bg-gray-50/60">
            <label className="flex items-center gap-2 text-[11px] font-medium text-gray-600">
              <BarChart2 className="w-3.5 h-3.5 text-gray-400" />
              Severity
              <select
                className="border border-gray-200 rounded-lg px-2 py-1 text-xs bg-white min-w-[120px]"
                value={severityFilter}
                onChange={(e) => setSeverityFilter(e.target.value as SeverityFilter)}
              >
                <option value="all">Tất cả</option>
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </select>
            </label>
            <label className="flex items-center gap-2 text-[11px] font-medium text-gray-600">
              <CheckCircle2 className="w-3.5 h-3.5 text-gray-400" />
              Trạng thái
              <select
                className="border border-gray-200 rounded-lg px-2 py-1 text-xs bg-white min-w-[130px]"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
              >
                <option value="all">Tất cả</option>
                <option value="pending">{statusLabel.pending}</option>
                <option value="processing">{statusLabel.processing}</option>
                <option value="done">{statusLabel.done}</option>
              </select>
            </label>
            <label className="flex items-center gap-2 text-[11px] font-medium text-gray-600">
              <Clock className="w-3.5 h-3.5 text-gray-400" />
              Kỳ
              <select
                className="border border-gray-200 rounded-lg px-2 py-1 text-xs bg-white min-w-[130px]"
                value={period}
                onChange={(e) => setPeriod(e.target.value)}
              >
                <option value="all">Tất cả kỳ</option>
                {periods.map((p) => (
                  <option key={p} value={p}>{p}</option>
                ))}
              </select>
            </label>
            {(severityFilter !== "all" || statusFilter !== "all" || period !== "all") && (
              <button
                type="button"
                onClick={() => { setSeverityFilter("all"); setStatusFilter("all"); setPeriod("all") }}
                className="flex items-center gap-1 text-[11px] text-gray-500 hover:text-gray-700 transition-colors"
              >
                <X className="w-3 h-3" /> Xóa bộ lọc
              </button>
            )}
          </div>

          {/* loading / error / empty */}
          {(isLoading || isPending) && (
            <div className="flex items-center justify-center py-16">
              <Loader2 className="w-5 h-5 text-violet-500 animate-spin" />
              <span className="ml-2 text-sm text-gray-500">Đang tải dữ liệu...</span>
            </div>
          )}

          {isError && (
            <div className="px-6 py-8 text-sm text-rose-600">Không tải được danh sách từ API.</div>
          )}

          {!isLoading && !isPending && !isError && filtered.length === 0 && (
            <div className="py-16 text-sm text-gray-500 text-center">
              Không có bản ghi khớp bộ lọc.
            </div>
          )}

          {/* table */}
          {!isLoading && !isPending && !isError && pageRows.length > 0 && (
            <div className="overflow-x-auto flex-1">
              <table className="w-full text-sm">
                <thead className="sticky top-0 z-10">
                  <tr className="text-left text-[11px] font-semibold uppercase text-gray-500 border-b border-gray-100 bg-gray-50/90 backdrop-blur-sm">
                    <th className="px-4 py-2.5 w-28">Severity</th>
                    <th className="px-4 py-2.5">Nội dung</th>
                    <th className="px-4 py-2.5 w-36">Liên quan</th>
                    <th className="px-4 py-2.5 w-24 text-right">Risk</th>
                    <th className="px-4 py-2.5 w-32">Phát hiện</th>
                    <th className="px-4 py-2.5 w-32">Hạn xử lý</th>
                    <th className="px-4 py-2.5 w-36">Trạng thái</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {pageRows.map((a) => {
                    const style = iconMap[a.icon] ?? iconMap["alert-circle"]
                    const Icon = style.Icon
                    const st = statusMap[a.id] ?? "pending"
                    const sev = deriveSeverity(a)
                    const cfg = severityConfig[sev]
                    const score = deriveRiskScore(a)
                    const entity = extractEntity(a.title)
                    const isSelected = selectedId === a.id
                    return (
                      <tr
                        key={a.id}
                        onClick={() => setSelectedId(a.id)}
                        className={cn(
                          "align-middle cursor-pointer transition-colors",
                          isSelected ? cfg.rowSelected : cfg.rowHover
                        )}
                      >
                        {/* Severity */}
                        <td className="px-4 py-2.5">
                          <div className="flex items-center gap-1.5">
                            <span className={cn("w-1.5 h-1.5 rounded-full flex-shrink-0", cfg.glyph)} />
                            <span className={cn("text-[11px] font-semibold px-2 py-0.5 rounded-full", cfg.badge)}>
                              {cfg.label}
                            </span>
                          </div>
                        </td>
                        {/* Nội dung */}
                        <td className="px-4 py-2.5">
                          <div className="flex items-center gap-2.5 min-w-0">
                            <div className={cn("w-7 h-7 rounded-lg flex items-center justify-center flex-shrink-0", style.iconBg)}>
                              <Icon className={cn("w-3.5 h-3.5", style.iconColor)} />
                            </div>
                            <p className="text-sm font-medium text-gray-900 leading-snug line-clamp-2 min-w-0">
                              {a.title}
                            </p>
                          </div>
                        </td>
                        {/* Liên quan */}
                        <td className="px-4 py-2.5">
                          <span className="inline-flex items-center gap-1 text-xs text-gray-700 bg-gray-50 border border-gray-100 rounded-lg px-2 py-1 max-w-[140px] truncate">
                            <LinkIcon className="w-3 h-3 text-gray-400 flex-shrink-0" />
                            {entity}
                          </span>
                        </td>
                        {/* Risk score */}
                        <td className="px-4 py-2.5 text-right">
                          <span className={cn("text-sm font-bold tabular-nums", cfg.scoreColor)}>{score}</span>
                        </td>
                        {/* Phát hiện */}
                        <td className="px-4 py-2.5 text-xs text-gray-500 tabular-nums whitespace-nowrap">
                          {a.time}
                        </td>
                        {/* Hạn xử lý */}
                        <td className="px-4 py-2.5 text-xs text-gray-500 tabular-nums whitespace-nowrap">
                          {(() => {
                            const pk = parsePeriodKey(a.time)
                            if (!pk) {
                              if (sev === "critical") return <span className="text-rose-600 font-medium">Hôm nay</span>
                              if (sev === "high") return <span className="text-orange-600 font-medium">3 ngày</span>
                              if (sev === "medium") return <span className="text-amber-600">7 ngày</span>
                              return <span className="text-slate-500">14 ngày</span>
                            }
                            return pk
                          })()}
                        </td>
                        {/* Trạng thái */}
                        <td className="px-4 py-2.5" onClick={(e) => e.stopPropagation()}>
                          <select
                            className={cn(
                              "w-full text-[11px] font-semibold rounded-lg border px-2 py-1 bg-white transition-colors cursor-pointer",
                              statusBadge[st]
                            )}
                            value={st}
                            onChange={(e) => setStatus(a.id, e.target.value as AlertProcessStatus)}
                          >
                            <option value="pending">{statusLabel.pending}</option>
                            <option value="processing">{statusLabel.processing}</option>
                            <option value="done">{statusLabel.done}</option>
                          </select>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}

          {/* pagination */}
          {!isLoading && !isPending && !isError && filtered.length > 0 && (
            <div className="flex items-center justify-between px-4 py-3 border-t border-gray-100 bg-gray-50/50 text-xs flex-shrink-0">
              <span className="text-gray-500 tabular-nums">
                Trang {pageSafe + 1}/{totalPages} · {filtered.length} bản ghi
              </span>
              <div className="flex gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-7 text-xs px-3"
                  disabled={pageSafe <= 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                >
                  Trước
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-7 text-xs px-3"
                  disabled={pageSafe >= totalPages - 1}
                  onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
                >
                  Sau
                </Button>
              </div>
            </div>
          )}
        </div>

        {/* right: sticky detail panel */}
        {selectedAlert && (
          <div className="border-l border-gray-100 xl:sticky xl:top-4 xl:max-h-[calc(100vh-8rem)] xl:overflow-hidden flex flex-col min-w-0">
            <AlertDetailPanel
              alert={selectedAlert}
              status={statusMap[selectedAlert.id] ?? "pending"}
              onStatusChange={setStatus}
              insightRootCause={insight?.root_cause}
              insightSuggestions={insight?.suggestions}
              onCreateTask={handleCreateTask}
              onClose={() => setSelectedId(null)}
            />
          </div>
        )}
      </div>
    </div>
  )
}
