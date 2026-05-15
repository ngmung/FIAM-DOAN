import type { ComponentType } from "react"
import { useEffect, useMemo, useState } from "react"
import { Link } from "react-router-dom"
import {
  Mail,
  Phone,
  FileText,
  Clock,
  AlertCircle,
  Loader2,
  MoreHorizontal,
  Sparkles,
  Zap,
  ChevronRight,
  Flame,
  PhoneCall,
  Banknote,
  CalendarPlus,
  TrendingUp,
  AlertTriangle,
  UserCog,
  CheckCircle2,
  Circle,
  GitBranch,
  X,
  ChevronDown,
  Filter,
} from "lucide-react"
import { cn } from "@/lib/utils"
import { useTasks, usePatchTaskState, useCreateRecoveryTasks, useKPI, useRiskCustomers, useCollectReceivablePayment } from "@/hooks/useDashboard"
import type { KPIData, RiskCustomerMartRow, TaskItem } from "@/types/dashboard"
import RiskExplainPanel from "@/components/dashboard/RiskExplainPanel"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import TaskAssignModal from "@/components/dashboard/TaskAssignModal"
import {
  deriveAiRationale,
  parseAmountToBillion,
  TASK_STATUS_SELECT,
  isDoneStatus,
  isInFlightStatus,
  isPendingStatus,
  slaDaysOverdue,
  normalizeCustomerKey,
  taskWorkflowStageLabel,
  taskWorkflowProgressPct,
  buildWorkflowTimeline,
  taskWorkflowStagePillClass,
  isTaskStillOpen,
} from "@/components/dashboard/taskUtils"
import { useAuthStore } from "@/stores/authStore"

const iconMap: Record<
  TaskItem["icon"],
  { Icon: ComponentType<{ className?: string }>; iconBg: string; iconColor: string }
> = {
  "alert-circle": { Icon: AlertCircle, iconBg: "bg-rose-50", iconColor: "text-rose-500" },
  mail: { Icon: Mail, iconBg: "bg-amber-50", iconColor: "text-amber-500" },
  phone: { Icon: Phone, iconBg: "bg-blue-50", iconColor: "text-blue-500" },
  "file-text": { Icon: FileText, iconBg: "bg-violet-50", iconColor: "text-violet-500" },
  clock: { Icon: Clock, iconBg: "bg-sky-50", iconColor: "text-sky-500" },
}

const priorityColors: Record<TaskItem["priority"], string> = {
  Cao: "bg-rose-100 text-rose-800 border-rose-200",
  "Trung bình": "bg-amber-100 text-amber-900 border-amber-200",
  Thấp: "bg-slate-100 text-slate-700 border-slate-200",
}

function statusBadgeClasses(status: string) {
  const s = status.toLowerCase()
  if (s.includes("thất")) return "bg-rose-100 text-rose-900 border-rose-200"
  if (s.includes("hoàn") || s.includes("xong")) return "bg-emerald-100 text-emerald-800 border-emerald-200"
  if (s.includes("cam kết")) return "bg-indigo-100 text-indigo-900 border-indigo-200"
  if (s.includes("tranh chấp") || s.includes("disput")) return "bg-fuchsia-100 text-fuchsia-900 border-fuchsia-200"
  if (s.includes("leo thang") || s.includes("escalat")) return "bg-orange-100 text-orange-900 border-orange-200"
  if (s.includes("chờ phản")) return "bg-amber-100 text-amber-900 border-amber-200"
  if (s.includes("đã gửi email")) return "bg-cyan-100 text-cyan-900 border-cyan-200"
  if (s.includes("đã gọi")) return "bg-sky-100 text-sky-900 border-sky-200"
  if (s.includes("đang liên")) return "bg-sky-100 text-sky-900 border-sky-200"
  if (s.includes("đang")) return "bg-blue-100 text-blue-800 border-blue-200"
  if (s.includes("giao")) return "bg-violet-100 text-violet-800 border-violet-200"
  return "bg-slate-100 text-slate-700 border-slate-200"
}

type QueuePreset = "urgent" | "followup" | "large"

const FOLLOWUP_STATUSES = new Set([
  "Chờ phản hồi KH",
  "Chờ phản hồi",
  "Đã gọi điện",
  "Đã gửi email",
  "Đang liên hệ",
])

function inferTaskSource(task: TaskItem): string {
  const log = task.activity_log ?? []
  const blob = [
    ...log.map((l) => l.text),
    task.title,
    task.reason || "",
    task.description || "",
  ]
    .join(" ")
    .toLowerCase()
  const hasAi =
    (task.ai_rationale && task.ai_rationale.length > 0) ||
    blob.includes("ai ") ||
    blob.includes("batch") ||
    blob.includes("top risk") ||
    blob.includes("mart")
  if (hasAi) return "Ưu tiên từ AI / mart (queue tự động)"
  if (log.some((l) => /giao cho/i.test(l.text))) return "Giao bởi quản lý / quản trị (có chỉ định trong log)"
  return "Cập nhật thủ công trên hàng đợi"
}

function agingBucketIndex(days: number | null | undefined): number {
  if (days == null || !Number.isFinite(days) || days < 0) return -1
  if (days <= 30) return 0
  if (days <= 60) return 1
  if (days <= 90) return 2
  return 3
}

function formatOutstandingTy(outstanding: number): string {
  if (!Number.isFinite(outstanding)) return "—"
  return `${(outstanding / 1e9).toFixed(2)} tỷ VNĐ`
}

function riskLevelBadge(
  level: string,
  score: number
): { label: string; cls: string } {
  const l = (level || "").toLowerCase()
  if (l.includes("cao") || score >= 70) {
    return { label: "Rủi ro cao", cls: "bg-rose-100 text-rose-800 border-rose-200" }
  }
  if (l.includes("trung") || score >= 40) {
    return { label: "Rủi ro TB", cls: "bg-amber-100 text-amber-900 border-amber-200" }
  }
  return { label: "Rủi ro thấp", cls: "bg-emerald-100 text-emerald-800 border-emerald-200" }
}

function fmtApiTrendPct(n: number | null | undefined): string | null {
  if (n == null || !Number.isFinite(n)) return null
  const sign = n > 0 ? "+" : ""
  return `${sign}${n.toFixed(1)}% so với kỳ trước`
}

/** Delta % từ 2 điểm cuối sparkline KPI (dữ liệu API thật). */
function kpiSparkDeltaPct(sp: number[] | undefined): string | null {
  if (!sp?.length || sp.length < 2) return null
  const a = sp[sp.length - 2]
  const b = sp[sp.length - 1]
  if (!Number.isFinite(a) || !Number.isFinite(b)) return null
  if (a === 0) return b !== 0 ? `${b > a ? "+" : ""}${((b - a) * 100).toFixed(1)}%` : null
  const pct = ((b - a) / Math.abs(a)) * 100
  if (!Number.isFinite(pct)) return null
  const sign = pct > 0 ? "+" : ""
  return `${sign}${pct.toFixed(1)}%`
}

function AgingBucketBar({ days }: { days: number | null | undefined }) {
  const idx = agingBucketIndex(days)
  const labels = ["0–30", "31–60", "61–90", "90+"] as const
  return (
    <div className="mt-2">
      <p className="text-[10px] font-bold uppercase text-slate-500">Phân khúc tuổi nợ (mart)</p>
      <div className="flex gap-0.5 h-2.5 rounded-md overflow-hidden mt-1.5 bg-slate-100">
        {labels.map((_, i) => (
          <div
            key={i}
            title={labels[i]}
            className={cn(
              "flex-1 min-w-0 transition-colors",
              idx < 0
                ? "bg-slate-200"
                : i < idx
                  ? "bg-amber-300/90"
                  : i === idx
                    ? "bg-rose-500"
                    : "bg-slate-200"
            )}
          />
        ))}
      </div>
      <div className="flex justify-between gap-1 text-[9px] text-slate-500 mt-1 font-medium">
        {labels.map((l) => (
          <span key={l}>{l}</span>
        ))}
      </div>
      {days != null && Number.isFinite(days) ? (
        <p className="text-[11px] text-slate-600 mt-1.5">
          Ngày kể từ thanh toán cuối (mart): <span className="font-bold tabular-nums">{Math.round(days)}</span>
        </p>
      ) : (
        <p className="text-[11px] text-slate-400 mt-1.5">Chưa có dòng mart khớp tên — không hiển thị tuổi nợ.</p>
      )}
    </div>
  )
}

function WorkspaceAiInsightBlock({
  task,
  riskMatch,
  kpi,
}: {
  task: TaskItem
  riskMatch: RiskCustomerMartRow | null
  kpi: KPIData | undefined
}) {
  const score = riskMatch
    ? Math.round(riskMatch.risk_score)
    : task.priority === "Cao"
      ? 72
      : task.priority === "Trung bình"
        ? 48
        : 28
  const sla = slaDaysOverdue(task.due_at)
  const hrTrend = kpi?.high_risk_count.trend
  const debtTrend = kpi?.debt.trend
  const trendParts: string[] = []
  if (hrTrend != null && Number.isFinite(hrTrend)) {
    trendParts.push(
      hrTrend > 0
        ? `Cảnh báo mart ↑ ${hrTrend.toFixed(1)}%`
        : `Cảnh báo mart ↓ ${Math.abs(hrTrend).toFixed(1)}%`
    )
  }
  if (debtTrend != null && Number.isFinite(debtTrend) && debtTrend !== 0) {
    trendParts.push(
      debtTrend > 0
        ? `Tổng công nợ ↑ ${debtTrend.toFixed(1)}%`
        : `Tổng công nợ ↓ ${Math.abs(debtTrend).toFixed(1)}%`
    )
  }
  if (riskMatch && riskMatch.risk_score >= 65) {
    trendParts.push("Điểm rủi ro mart cao")
  }
  const trendSummary =
    trendParts.length > 0
      ? trendParts.join(" · ")
      : sla != null
        ? "Áp lực SLA — ưu tiên chốt trong ngày"
        : "Theo dõi điểm rủi ro & SLA trên queue"

  const bullets: string[] = []
  const pushUnique = (s: string) => {
    const t = s.trim()
    if (!t || bullets.includes(t)) return
    bullets.push(t)
  }
  if (riskMatch?.hint?.trim()) pushUnique(riskMatch.hint)
  if (riskMatch?.suggestion?.trim()) pushUnique(riskMatch.suggestion)
  for (const x of deriveAiRationale(task)) pushUnique(x)
  if (sla != null) pushUnique(`Quá SLA ${sla} ngày — nên chủ động gọi trong 24h`)
  if (
    riskMatch &&
    riskMatch.aging_days_since_last_payment != null &&
    riskMatch.aging_days_since_last_payment > 90
  ) {
    pushUnique("Tuổi nợ 90+ — đề xuất cam kết hoặc Escalated nếu trễ")
  }

  const recShort =
    riskMatch?.suggestion?.trim()?.slice(0, 140) ||
    deriveAiRationale(task)[0] ||
    "Ưu tiên liên hệ đa kênh và ghi nhận nhật ký (API) sau mỗi touchpoint."

  return (
    <div className="rounded-xl border-2 border-violet-500/80 bg-gradient-to-br from-violet-100/95 via-white to-indigo-50/90 p-3 shadow-[0_8px_24px_-6px_rgba(109,40,217,0.35)]">
      <div className="flex items-center gap-2 border-b border-violet-200/80 pb-2 mb-3">
        <Sparkles className="w-5 h-5 text-violet-700 shrink-0" />
        <div>
          <p className="text-[10px] font-black uppercase tracking-wider text-violet-950">AI Intelligence</p>
          <p className="text-[10px] font-semibold text-violet-800/90">Điểm · xu hướng · khuyến nghị (mart + KPI)</p>
        </div>
      </div>
      <div className="flex flex-col sm:flex-row gap-3 items-stretch">
        <div className="flex flex-row sm:flex-col items-center justify-center gap-2 sm:gap-1 shrink-0 sm:w-[100px]">
          <div
            className="relative w-[76px] h-[76px] rounded-full shrink-0"
            style={{
              background: `conic-gradient(rgb(79 70 229) ${Math.min(100, score) * 3.6}deg, rgb(226 232 240) 0deg)`,
            }}
          >
            <div className="absolute inset-[6px] rounded-full bg-white flex flex-col items-center justify-center shadow-inner border border-violet-100">
              <span className="text-xl font-black text-indigo-950 tabular-nums leading-none">{score}</span>
              <span className="text-[9px] font-bold text-slate-500">/100</span>
            </div>
          </div>
          <p className="text-[9px] font-black uppercase text-violet-900 text-center">AI Score</p>
        </div>
        <div className="flex-1 grid grid-cols-1 sm:grid-cols-2 gap-2 min-w-0">
          <div className="rounded-lg border-2 border-amber-400/80 bg-gradient-to-b from-amber-50 to-white px-2 py-2 shadow-sm">
            <p className="text-[9px] font-extrabold uppercase text-amber-900 tracking-wide">Risk trend</p>
            <p className="text-[11px] font-bold text-amber-950 leading-snug mt-1.5 line-clamp-4">{trendSummary}</p>
            {fmtApiTrendPct(kpi?.overdue_rate.trend) ? (
              <p className="text-[9px] font-bold text-amber-800 mt-1">
                SLA danh mục: {fmtApiTrendPct(kpi?.overdue_rate.trend)}
              </p>
            ) : null}
          </div>
          <div className="rounded-lg border-2 border-emerald-400/70 bg-gradient-to-b from-emerald-50/90 to-white px-2 py-2 shadow-sm">
            <p className="text-[9px] font-extrabold uppercase text-emerald-900 tracking-wide">Khuyến nghị</p>
            <p className="text-[11px] font-bold text-emerald-950 leading-snug mt-1.5 line-clamp-5">{recShort}</p>
          </div>
        </div>
      </div>
      <div className="mt-3 rounded-lg border-2 border-violet-300/80 bg-white/90 px-2.5 py-2">
        <p className="text-[9px] font-black uppercase text-violet-900 mb-1.5 flex items-center gap-1">
          <Flame className="w-3 h-3" />
          Đánh giá nhanh
        </p>
        <ul className="space-y-1 text-[11px] font-semibold text-slate-800 leading-snug">
          {bullets.slice(0, 5).map((b, i) => (
            <li key={`${i}-${b.slice(0, 48)}`} className="flex gap-1.5">
              <span className="text-violet-600 shrink-0">▸</span>
              <span>{b}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}

export type TasksPanelVariant = "default" | "analytics"

type ListTab =
  | "all"
  | "overdue"
  | "processing"
  | "wait_customer"
  | "commitment"
  | "done"
  | "failed"

type WorkspaceRightTab = "detail" | "workflow" | "history" | "docs" | "notes"

export type WorkspaceToolbarStatusFilter = "ALL" | "PENDING" | "OVERDUE"

type PanelProps = {
  limit?: number
  variant?: TasksPanelVariant
  /** `workspace`: trang full — KPI, bộ lọc, AI insight, panel chi tiết, modal giao việc */
  layout?: "compact" | "workspace"
  /** Lọc task theo tên KH (substring, không phân biệt hoa thường) — Customer Action Center */
  customerNameFilter?: string | null
  /** Mặc định true (trang Ưu tiên / nhúng). Trang Việc cần làm đặt false vì đã có lối tắt trên shell. */
  workspaceShowAutomationStrip?: boolean
  /**
   * Phòng ban UX: inbox = Việc cần làm (toàn bộ tác vụ); followup = Follow-up / ưu tiên thu hồi (mart + chạm KH).
   */
  workspacePurpose?: "inbox" | "followup"
  /** Đồng bộ dropdown trên trang phân tích Follow-up — lọc thêm trên queue. */
  analyticsToolbarFilter?: WorkspaceToolbarStatusFilter
  /** Hiển thị trong banner Follow-up (vd. phạm vi tháng). */
  analyticsScopeLabel?: string
}

function displayCustomerName(task: TaskItem) {
  return (
    task.customer_name ||
    task.title.replace(/^.*?cho\s+/i, "").replace(/^.*?của\s+/i, "").trim() ||
    "—"
  )
}

function isProcessingTabStatus(stRaw: string): boolean {
  const st = stRaw.trim()
  return (
    st === "Đang xử lý" ||
    st === "Đang liên hệ" ||
    st === "Đã gọi điện" ||
    st === "Đã gửi email" ||
    st === "Đã giao"
  )
}

function taskMatchesListTab(task: TaskItem, tab: ListTab): boolean {
  const st = (task.status ?? "Chờ xử lý").trim()
  const sla = slaDaysOverdue(task.due_at)
  const waiting = st === "Chờ phản hồi KH" || st === "Chờ phản hồi"
  const done = isDoneStatus(st)
  const failed = st === "Thất bại"
  const overdue = sla != null && !done && !failed

  if (tab === "all") return true
  if (tab === "done") return done
  if (tab === "failed") return failed
  if (tab === "wait_customer") return waiting
  if (tab === "overdue") return overdue
  if (tab === "commitment") return st === "Cam kết thanh toán"
  if (tab === "processing") return isProcessingTabStatus(st)
  return true
}

function isFollowupCandidateTask(task: TaskItem): boolean {
  const cid = String(task.customer_id || "").trim()
  if (cid) return true
  const cname = String(task.customer_name || "").trim()
  if (cname.length >= 3) return true
  const title = (task.title || "").toLowerCase()
  const reason = (task.reason || "").toLowerCase()
  const amountBn = parseAmountToBillion(task.amount)
  const debtSignal =
    title.includes("thu hồi") ||
    title.includes("nhắc nợ") ||
    title.includes("công nợ") ||
    reason.includes("thu hồi") ||
    reason.includes("công nợ")
  const generatedDebtTask = /^t1_|^t2_/i.test(task.id || "")
  return amountBn > 0 || debtSignal || generatedDebtTask
}

function TaskKpiCard({
  label,
  value,
  sub,
  trend,
  accent,
}: {
  label: string
  value: string | number
  sub?: string
  /** Xu hướng từ API KPI (thật), ví dụ % công nợ */
  trend?: string | null
  accent?: "default" | "amber" | "rose" | "emerald" | "violet" | "blue" | "indigo"
}) {
  const ring =
    accent === "amber"
      ? "border-2 border-amber-300/90 bg-gradient-to-br from-amber-50 to-white shadow-md"
      : accent === "rose"
        ? "border-2 border-rose-300/90 bg-gradient-to-br from-rose-50 to-white shadow-md"
        : accent === "emerald"
          ? "border-2 border-emerald-300/90 bg-gradient-to-br from-emerald-50 to-white shadow-md"
          : accent === "violet"
            ? "border-2 border-violet-300/90 bg-gradient-to-br from-violet-50 to-white shadow-md"
            : accent === "blue"
              ? "border-2 border-sky-400/90 bg-gradient-to-br from-sky-50 to-white shadow-md"
              : accent === "indigo"
                ? "border-2 border-indigo-300/90 bg-gradient-to-br from-indigo-50 to-white shadow-md"
                : "border-2 border-slate-300 bg-white shadow-md"
  const valueClass =
    accent === "amber"
      ? "text-amber-900"
      : accent === "rose"
        ? "text-rose-700"
        : accent === "emerald"
          ? "text-emerald-800"
          : accent === "violet"
            ? "text-violet-800"
            : accent === "blue"
              ? "text-sky-900"
              : accent === "indigo"
                ? "text-indigo-900"
                : "text-slate-900"
  return (
    <div className={cn("rounded-xl px-4 py-3.5", ring)}>
      <p className="text-[10px] font-extrabold uppercase tracking-wide text-slate-600">{label}</p>
      <p
        className={cn(
          "text-[22px] leading-tight font-extrabold tabular-nums tracking-tight mt-1.5",
          valueClass
        )}
      >
        {value}
      </p>
      {trend ? (
        <p className="text-[10px] font-bold text-slate-700 mt-1">↳ {trend}</p>
      ) : null}
      {sub ? <p className="text-[11px] font-medium text-slate-600 mt-1">{sub}</p> : null}
    </div>
  )
}

export default function TasksPanel({
  limit = 10,
  variant = "default",
  layout = "compact",
  customerNameFilter,
  workspaceShowAutomationStrip = true,
  workspacePurpose = "inbox",
  analyticsToolbarFilter = "ALL",
  analyticsScopeLabel,
}: PanelProps) {
  const effLimit = layout === "workspace" ? Math.max(limit, 40) : limit
  const { data: tasks, isLoading, isPending, isError } = useTasks(effLimit)
  const patch = usePatchTaskState()
  const collectPayment = useCollectReceivablePayment()
  const recovery = useCreateRecoveryTasks()
  const user = useAuthStore((s) => s.user)

  const [feedback, setFeedback] = useState<string | null>(null)
  const [listTab, setListTab] = useState<ListTab>("all")
  const [prioFilter, setPrioFilter] = useState<"all" | TaskItem["priority"]>("all")
  const [assigneeQ, setAssigneeQ] = useState("")
  const [queuePreset, setQueuePreset] = useState<QueuePreset | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [assignOpen, setAssignOpen] = useState(false)
  const [assignTask, setAssignTask] = useState<TaskItem | null>(null)
  const [workspaceRightTab, setWorkspaceRightTab] = useState<WorkspaceRightTab>("workflow")
  const [workspaceExtraFiltersOpen, setWorkspaceExtraFiltersOpen] = useState(false)
  const [detailProfileOpen, setDetailProfileOpen] = useState(true)
  const [panelDismissed, setPanelDismissed] = useState(false)
  const { data: kpiApi } = useKPI()
  const { data: riskCustomers = [] } = useRiskCustomers({ enabled: layout === "workspace" })

  useEffect(() => {
    setWorkspaceRightTab("workflow")
    setDetailProfileOpen(true)
  }, [selectedId])

  useEffect(() => {
    if (workspacePurpose !== "followup") return
    setWorkspaceRightTab((t) => (t === "docs" || t === "notes" ? "workflow" : t))
  }, [workspacePurpose])

  /** Mặc định chọn dòng đầu; nút X đặt panelDismissed để không tự mở lại. */
  useEffect(() => {
    if (layout !== "workspace") return
    const list = tasks ?? []
    if (!list.length) return
    if (selectedId != null && list.some((t) => t.id === selectedId)) return
    if (selectedId == null && panelDismissed) return
    setPanelDismissed(false)
    setSelectedId(list[0].id)
  }, [layout, tasks, selectedId, panelDismissed])

  const runPatch = (
    taskId: string,
    patchBody: {
      status?: string
      assignee?: string
      due_at?: string
      note?: string
      activity_append?: string
    },
    labelOk: string
  ) => {
    setFeedback(null)
    patch.mutate(
      { task_id: taskId, ...patchBody },
      {
        onSuccess: () => setFeedback(labelOk),
        onError: () => setFeedback("Không lưu được — kiểm tra đăng nhập hoặc thử lại."),
      }
    )
  }

  const runCollectAndComplete = (
    task: TaskItem,
    riskRow: RiskCustomerMartRow | null,
    sourceLabel: string
  ) => {
    const displayName = displayCustomerName(task)
    const suggestedVnd = Math.max(
      0,
      Math.round((riskRow?.outstanding ?? parseAmountToBillion(task.amount) * 1e9) || 0)
    )
    const raw = window.prompt(
      `Nhập số tiền đã thu (VND) cho ${displayName}:`,
      suggestedVnd > 0 ? String(suggestedVnd) : ""
    )
    if (raw == null) return
    const normalized = raw
      .trim()
      .replace(/\s+/g, "")
      .replace(/[₫đ]/gi, "")
      .replace(/\./g, "")
      .replace(",", ".")
    const amount = Number(normalized)
    if (!Number.isFinite(amount) || amount <= 0) {
      setFeedback("Số tiền không hợp lệ. Vui lòng nhập số > 0 (đơn vị VND).")
      return
    }

    setFeedback(null)
    collectPayment.mutate(
      {
        task_id: task.id,
        customer_id: riskRow?.customer_id ?? undefined,
        customer_name: displayName,
        amount_vnd: Math.round(amount),
        note: `Thu tiền từ ${sourceLabel}`,
      },
      {
        onSuccess: (res) => {
          setFeedback(
            `Đã ghi nhận thu ${res.amount_applied.toLocaleString("vi-VN")} VND cho ${res.customer_name}. Dư nợ còn ${res.outstanding_after.toLocaleString("vi-VN")} VND.`
          )
        },
        onError: () =>
          setFeedback("Không ghi nhận thu tiền được. Kiểm tra khách hàng/số tiền rồi thử lại."),
      }
    )
  }

  const scopedRows = useMemo(() => {
    const rows = tasks ?? []
    if (workspacePurpose !== "followup") return rows
    // Follow-up chỉ chứa tác vụ thu hồi/chăm sóc công nợ theo khách hàng.
    return rows.filter((t) => isFollowupCandidateTask(t))
  }, [tasks, workspacePurpose])

  const filtered = useMemo(() => {
    let rows = scopedRows
    rows = rows.filter((t) => taskMatchesListTab(t, listTab))
    if (prioFilter !== "all") rows = rows.filter((t) => t.priority === prioFilter)
    if (assigneeQ.trim()) {
      const q = assigneeQ.trim().toLowerCase()
      rows = rows.filter((t) => (t.assignee || "").toLowerCase().includes(q))
    }
    if (customerNameFilter?.trim()) {
      const q = customerNameFilter.trim().toLowerCase()
      rows = rows.filter((t) => displayCustomerName(t).toLowerCase().includes(q))
    }
    if (queuePreset === "urgent") rows = rows.filter((t) => t.priority === "Cao")
    if (queuePreset === "followup") {
      rows = rows.filter((t) => FOLLOWUP_STATUSES.has((t.status ?? "Chờ xử lý").trim()))
    }
    if (queuePreset === "large") {
      rows = rows.filter((t) => parseAmountToBillion(t.amount) >= 3)
    }
    if (analyticsToolbarFilter === "PENDING") {
      rows = rows.filter((t) => isPendingStatus((t.status ?? "Chờ xử lý").trim()))
    } else if (analyticsToolbarFilter === "OVERDUE") {
      rows = rows.filter((t) => {
        const st = (t.status ?? "Chờ xử lý").trim()
        if (isDoneStatus(st) || st === "Thất bại") return false
        return slaDaysOverdue(t.due_at) != null
      })
    }
    return rows
  }, [scopedRows, listTab, prioFilter, assigneeQ, customerNameFilter, queuePreset, analyticsToolbarFilter])

  const kpis = useMemo(() => {
    const rows = scopedRows
    const open = rows.filter((t) => isTaskStillOpen(t.status)).length
    const pending = rows.filter((t) => isPendingStatus((t.status ?? "Chờ xử lý").trim())).length
    const assigned = rows.filter((t) => (t.status ?? "").trim() === "Đã giao").length
    const inProg = rows.filter((t) => isInFlightStatus((t.status ?? "").trim())).length
    const done = rows.filter((t) => isDoneStatus((t.status ?? "").trim())).length
    const failed = rows.filter((t) => (t.status ?? "").trim() === "Thất bại").length
    const valueOpen = rows
      .filter((t) => {
        const st = (t.status ?? "Chờ xử lý").trim()
        return !isDoneStatus(st) && st !== "Thất bại"
      })
      .reduce((s, t) => s + parseAmountToBillion(t.amount), 0)
    return {
      total: rows.length,
      open,
      pending,
      assigned,
      inProg,
      done,
      failed,
      valueOpen,
    }
  }, [scopedRows])

  const tabCounts = useMemo(() => {
    const rows = scopedRows
    let overdue = 0
    let processing = 0
    let wait = 0
    let commitment = 0
    let done = 0
    let failed = 0
    for (const t of rows) {
      const st = (t.status ?? "Chờ xử lý").trim()
      const sla = slaDaysOverdue(t.due_at)
      const waiting = st === "Chờ phản hồi KH" || st === "Chờ phản hồi"
      const isDone = isDoneStatus(st)
      const isFailed = st === "Thất bại"
      if (isFailed) failed++
      if (isDone) done++
      if (waiting) wait++
      if (st === "Cam kết thanh toán") commitment++
      if (isProcessingTabStatus(st)) processing++
      if (sla != null && !isDone && !isFailed) overdue++
    }
    return {
      all: rows.length,
      overdue,
      processing,
      wait_customer: wait,
      commitment,
      done,
      failed,
    }
  }, [scopedRows])

  const processingCount = useMemo(
    () => scopedRows.filter((t) => isProcessingTabStatus((t.status ?? "").trim())).length,
    [scopedRows]
  )

  const overdueSla = useMemo(() => {
    const rows = scopedRows
    return rows.filter((t) => {
      const st = (t.status ?? "Chờ xử lý").trim()
      if (isDoneStatus(st) || st === "Thất bại") return false
      const o = slaDaysOverdue(t.due_at)
      return o != null && o >= 1
    }).length
  }, [scopedRows])

  /** Việc hoàn tất có dòng nhật ký “hoàn thành” trong 7 ngày (theo `activity_log.at`) + tổng giá trị task (tỷ). */
  const recoveryThisWeek = useMemo(() => {
    const list = scopedRows
    const cutoff = Date.now() - 7 * 86400000
    let n = 0
    let billionTy = 0
    for (const t of list) {
      if (!isDoneStatus((t.status ?? "").trim())) continue
      const log = t.activity_log ?? []
      let hit = false
      for (const e of log) {
        const ts = Date.parse(e.at)
        if (Number.isNaN(ts) || ts < cutoff) continue
        if (/hoàn thành|hoàn tất|đánh dấu hoàn|đóng việc/i.test(e.text)) {
          hit = true
          break
        }
      }
      if (hit) {
        n++
        billionTy += parseAmountToBillion(t.amount)
      }
    }
    return { count: n, billionTy }
  }, [scopedRows])

  const martHighRiskSpark = useMemo(
    () => kpiSparkDeltaPct(kpiApi?.high_risk_count.sparkline),
    [kpiApi]
  )

  const riskByNorm = useMemo(() => {
    const m = new Map<string, RiskCustomerMartRow>()
    for (const r of riskCustomers) {
      const k = normalizeCustomerKey(r.name)
      if (k) m.set(k, r)
    }
    return m
  }, [riskCustomers])

  const riskByCustomerId = useMemo(() => {
    const m = new Map<string, RiskCustomerMartRow>()
    for (const r of riskCustomers) {
      const id = String(r.customer_id || "").trim()
      if (id) m.set(id, r)
    }
    return m
  }, [riskCustomers])

  const resolveRiskForTask = (task: TaskItem): RiskCustomerMartRow | null => {
    const id = String(task.customer_id || "").trim()
    if (id && riskByCustomerId.has(id)) return riskByCustomerId.get(id) ?? null
    const k = normalizeCustomerKey(displayCustomerName(task))
    if (!k) return null
    return riskByNorm.get(k) ?? null
  }

  const selected = useMemo(
    () => filtered.find((t) => t.id === selectedId) ?? tasks?.find((t) => t.id === selectedId) ?? null,
    [filtered, tasks, selectedId]
  )

  const riskMatch = useMemo(() => {
    if (!selected) return null
    return resolveRiskForTask(selected)
  }, [selected, riskByCustomerId, riskByNorm])

  const selectedRiskBadge = useMemo(() => {
    if (!riskMatch) return null
    return riskLevelBadge(riskMatch.risk_level, riskMatch.risk_score)
  }, [riskMatch])

  const selectedWorkflowSteps = useMemo(() => {
    if (!selected) return []
    return buildWorkflowTimeline(selected)
  }, [selected])

  const defaultAssignees = useMemo(
    () => [user?.name || "Người phụ trách", "Kế toán trưởng", "Phòng kế toán", "CSKH"].filter(
      Boolean
    ) as string[],
    [user?.name]
  )

  const openAssign = (task: TaskItem) => {
    setAssignTask(task)
    setAssignOpen(true)
  }

  const renderTableRows = () =>
    filtered.map((task) => {
      const style = iconMap[task.icon] ?? iconMap["alert-circle"]
      const Icon = style.Icon
      const displayName = displayCustomerName(task)
      const subtitle = task.reason || task.description || task.title
      const st = task.status ?? "Chờ xử lý"
      const isSel = selectedId === task.id
      const sla = slaDaysOverdue(task.due_at)
      const wfLabel = taskWorkflowStageLabel(st)
      const wfPct = taskWorkflowProgressPct(st)
      const rk = resolveRiskForTask(task)
      const riskBadge = rk ? riskLevelBadge(rk.risk_level, rk.risk_score) : null

      return (
        <tr
          key={task.id}
          className={cn(
            "hover:bg-slate-50/90 align-top cursor-pointer border-b border-slate-100 transition-colors",
            isSel && "bg-sky-50/90 ring-1 ring-inset ring-blue-400/60 border-l-[3px] border-l-blue-600"
          )}
          onClick={() => {
            setPanelDismissed(false)
            setSelectedId(task.id)
          }}
        >
          <td className="w-10 py-2.5 pl-3 pr-1 align-middle" onClick={(e) => e.stopPropagation()}>
            <input
              type="checkbox"
              className="rounded border-slate-300 text-violet-600 focus:ring-violet-500"
              checked={isSel}
              onChange={() => {
                setPanelDismissed(false)
                setSelectedId(task.id)
              }}
              aria-label={`Chọn việc ${displayName}`}
            />
          </td>
          <td className="py-2.5 px-3 max-w-[min(280px,28vw)] min-w-0">
            <div className="flex gap-2">
              <div
                className={cn(
                  "w-8 h-8 rounded-md flex items-center justify-center flex-shrink-0",
                  style.iconBg
                )}
              >
                <Icon className={cn("w-4 h-4", style.iconColor)} />
              </div>
              <div className="min-w-0">
                <div className="text-sm font-bold text-slate-900 line-clamp-2">{displayName}</div>
                <div className="text-[11px] text-slate-600 mt-0.5 line-clamp-1 leading-snug">{subtitle}</div>
                {sla != null ? (
                  <p className="text-[10px] font-bold text-rose-700 mt-0.5">
                    Nợ quá hạn (SLA) · {sla} ngày
                  </p>
                ) : rk?.aging_days_since_last_payment != null ? (
                  <p className="text-[10px] font-semibold text-slate-600 mt-0.5">
                    Tuổi nợ mart · {Math.round(rk.aging_days_since_last_payment)} ngày
                  </p>
                ) : null}
                <div className="flex flex-wrap gap-1 mt-1.5">
                  {rk ? (
                    <>
                      <span className="inline-flex items-center px-1.5 py-0.5 rounded-md border-2 border-indigo-300 bg-indigo-50 text-[9px] font-black text-indigo-950 tabular-nums">
                        AI {Math.round(rk.risk_score)}
                      </span>
                      <span
                        className={cn(
                          "inline-flex items-center px-1.5 py-0.5 rounded-md border text-[9px] font-bold max-w-[200px] truncate",
                          rk.risk_score >= 65
                            ? "border-rose-300 bg-rose-50 text-rose-900"
                            : "border-slate-200 bg-white text-slate-700"
                        )}
                        title={rk.suggestion || rk.hint || ""}
                      >
                        {sla != null ? "SLA ⚠ " : ""}
                        {rk.hint?.trim()
                          ? rk.hint.trim().slice(0, 42) + (rk.hint.length > 42 ? "…" : "")
                          : rk.suggestion?.trim()
                            ? rk.suggestion.trim().slice(0, 42) + (rk.suggestion.length > 42 ? "…" : "")
                            : "Khuyến nghị mart"}
                      </span>
                    </>
                  ) : (
                    <span className="inline-flex px-1.5 py-0.5 rounded border border-dashed border-slate-300 text-[9px] font-semibold text-slate-500">
                      AI — chưa khớp mart
                    </span>
                  )}
                </div>
              </div>
            </div>
          </td>
          <td className="py-2.5 px-3 whitespace-nowrap">
            {riskBadge ? (
              <div className="flex flex-col gap-0.5 items-start">
                <span
                  className={cn(
                    "inline-flex px-2 py-0.5 rounded border-2 text-[10px] font-extrabold",
                    riskBadge.cls
                  )}
                >
                  {riskBadge.label}
                </span>
                {martHighRiskSpark ? (
                  <span className="text-[10px] font-black text-rose-700 tabular-nums">
                    {martHighRiskSpark} · HR mart
                  </span>
                ) : kpiApi != null && fmtApiTrendPct(kpiApi.overdue_rate.trend) ? (
                  <span className="text-[10px] font-bold text-amber-800 max-w-[140px] leading-snug">
                    {fmtApiTrendPct(kpiApi.overdue_rate.trend)} (SLA danh mục)
                  </span>
                ) : null}
              </div>
            ) : (
              <span className="text-[11px] font-semibold text-slate-400">Chưa khớp mart</span>
            )}
          </td>
          <td className="py-2.5 px-3 text-right font-extrabold text-blue-900 whitespace-nowrap tabular-nums tracking-tight">
            {task.amount ?? "—"}
          </td>
          <td className="py-2.5 px-3 text-[11px] whitespace-nowrap">
            {sla != null ? (
              <span className="inline-flex items-center gap-1 font-extrabold text-rose-700">
                <AlertTriangle className="w-3.5 h-3.5 shrink-0" aria-hidden />
                Quá {sla} ngày
              </span>
            ) : (
              <span className="text-emerald-800 font-extrabold">Trong hạn</span>
            )}
            <div className="text-[10px] font-semibold text-slate-600 mt-0.5">{task.due_at ?? "—"}</div>
          </td>
          <td className="py-2.5 px-3 min-w-[140px] max-w-[210px]">
            <span
              className={cn(
                "inline-flex px-2 py-0.5 rounded-md border-2 text-[10px] font-black leading-tight",
                taskWorkflowStagePillClass(st)
              )}
            >
              {wfLabel}
            </span>
            <div className="mt-1.5 h-2 rounded-full bg-slate-200 border border-slate-300/80 overflow-hidden">
              <div
                className="h-full rounded-full bg-gradient-to-r from-blue-600 via-violet-600 to-indigo-600 transition-all shadow-sm"
                style={{ width: `${Math.max(wfPct, 3)}%` }}
              />
            </div>
            <div className="text-[9px] font-bold text-slate-600 mt-0.5 tabular-nums">{wfPct}% pipeline</div>
          </td>
          <td className="py-2.5 px-3 whitespace-nowrap">
            <span
              className={cn(
                "inline-flex px-2 py-0.5 rounded-md border text-[10px] font-extrabold",
                priorityColors[task.priority]
              )}
            >
              {task.priority}
            </span>
          </td>
          <td className="py-2.5 px-3 text-slate-900 text-[11px] font-semibold max-w-[120px]">{task.assignee ?? "—"}</td>
          <td className="py-2.5 px-2 text-right" onClick={(e) => e.stopPropagation()}>
            <div className="inline-flex items-center justify-end gap-0.5">
              <Button
                type="button"
                size="xs"
                variant="outline"
                disabled={patch.isPending || collectPayment.isPending}
                className="h-7 px-2 text-[10px] normal-case tracking-normal font-bold border-emerald-300 text-emerald-800 bg-emerald-50 hover:bg-emerald-100"
                title="Ghi nhận thu tiền và hoàn thành"
                onClick={() => runCollectAndComplete(task, rk ?? null, "bảng việc")}
              >
                Thu tiền + xong
              </Button>
              <Button
                type="button"
                size="icon-xs"
                variant="outline"
                disabled={patch.isPending}
                className="h-7 w-7 rounded-md border-gray-200"
                title="Giao việc"
                onClick={() => openAssign(task)}
              >
                <UserCog className="w-3.5 h-3.5" />
              </Button>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button
                    type="button"
                    size="icon-xs"
                    variant="outline"
                    className="h-7 w-7 rounded-md border-gray-200"
                    aria-label="Thêm thao tác"
                  >
                    <MoreHorizontal className="w-4 h-4" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-52">
                  <DropdownMenuItem
                    onClick={() =>
                      setFeedback("Gọi KH — tích hợp click-to-call khi có CRM / số trong mart.")
                    }
                  >
                    Gọi khách hàng
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onClick={() => {
                      const name = displayName !== "—" ? displayName : task.title
                      window.location.href = `mailto:?subject=${encodeURIComponent(`Nhắc nợ — ${name}`)}`
                      setFeedback("Đã mở ứng dụng email.")
                    }}
                  >
                    Gửi email nhắc nợ
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={() => openAssign(task)}>Giao chi tiết…</DropdownMenuItem>
                  <DropdownMenuItem
                    onClick={() => runCollectAndComplete(task, rk ?? null, "menu nhanh")}
                  >
                    Thu tiền + hoàn thành
                  </DropdownMenuItem>
                  <DropdownMenuItem
                    onClick={() =>
                      runPatch(
                        task.id,
                        { status: "Thất bại", activity_append: "Đánh dấu thất bại thu hồi" },
                        "Đã ghi nhận thất bại (cần chiến lược khác)."
                      )
                    }
                  >
                    Đánh dấu thất bại
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          </td>
        </tr>
      )
    })

  if (layout === "workspace") {
    return (
      <div className="w-full min-w-0 space-y-4">
        {workspaceShowAutomationStrip ? (
          <div className="rounded-xl border-2 border-violet-300/80 bg-gradient-to-r from-violet-50 via-white to-sky-50/90 p-4 shadow-sm">
            <div className="flex items-center gap-2 mb-2">
              <Zap className="w-4 h-4 text-violet-600" />
              <p className="text-xs font-bold text-violet-950">Tự động hóa — xác nhận một chạm</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="text-xs border-violet-300"
                disabled={recovery.isPending}
                onClick={() => {
                  setFeedback(null)
                  recovery.mutate(5, {
                    onSuccess: (d) =>
                      setFeedback(`AI đã tạo thêm ${d.count} việc thu hồi từ top risk — kiểm tra bảng.`),
                    onError: () => setFeedback("Không tạo batch được — thử lại."),
                  })
                }}
              >
                {recovery.isPending ? "Đang tạo…" : "✓ Tạo việc top 5 KH (AI)"}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="text-xs"
                onClick={() => {
                  const t = (tasks ?? []).find((x) => isPendingStatus((x.status ?? "").trim()) && x.customer_name)
                  if (!t) {
                    setFeedback("Không có việc chờ xử lý gắn tên KH — chọn dòng và dùng email thủ công.")
                    return
                  }
                  const name = displayCustomerName(t)
                  window.location.href = `mailto:?subject=${encodeURIComponent(`Nhắc nợ — ${name}`)}&body=${encodeURIComponent(
                    `Kính gửi ${name},\n\nPhòng Tài chính xin xác nhận lịch thanh toán các hóa đơn tồn.\nTrân trọng.`
                  )}`
                  setFeedback("Đã mở soạn email nhắc nợ (mẫu).")
                }}
              >
                ✓ Gửi email nhắc nhóm ưu tiên
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="text-xs"
                onClick={() => {
                  const title = encodeURIComponent("Follow-up thu hồi công nợ")
                  window.open(
                    `https://calendar.google.com/calendar/render?action=TEMPLATE&text=${title}`,
                    "_blank",
                    "noopener,noreferrer"
                  )
                  setFeedback("Đã mở Google Calendar — thêm giờ follow-up.")
                }}
              >
                ✓ Lên lịch follow-up
              </Button>
            </div>
          </div>
        ) : null}

        <div
          className={cn(
            "rounded-lg border px-3 py-2 text-[11px] leading-snug",
            workspacePurpose === "followup"
              ? "border-slate-200 bg-slate-50 text-slate-700"
              : "border-blue-100 bg-blue-50/40 text-slate-700"
          )}
        >
          {workspacePurpose === "followup" ? (
            <>
              <span className="font-bold text-slate-900">Follow-up (phân tích)</span> — cùng nguồn{" "}
              <code className="text-[10px] bg-white/80 px-1 rounded border">/dashboard/tasks</code> với Việc cần làm;
              khác ở chỗ ít KPI, có lọc toolbar, không có hàng “Hàng đợi ưu tiên”, panel bên phải gọn hơn (không Copilot ở tab Chi tiết).
            </>
          ) : (
            <>
              <span className="font-bold text-slate-900">Việc cần làm (inbox)</span> — đầy đủ KPI, preset hàng đợi và
              Copilot giải thích rủi ro trên tab Chi tiết.
            </>
          )}
        </div>
        {workspacePurpose !== "followup" ? (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11px] text-emerald-900">
            Cách giảm số việc: chọn 1 dòng và bấm <strong>Đã xử lý</strong> ở cột thao tác,
            hoặc đổi trạng thái sang <strong>Hoàn thành</strong> trong panel bên phải.
          </div>
        ) : null}

        <div
          className={cn(
            "grid gap-2 w-full",
            workspacePurpose === "followup"
              ? "grid-cols-1 sm:grid-cols-3"
              : "grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3"
          )}
        >
          {workspacePurpose === "followup" ? (
            <>
              <TaskKpiCard
                label="Quá hạn SLA"
                value={overdueSla}
                accent={overdueSla > 0 ? "rose" : "default"}
                sub="Theo hạn việc"
                trend={fmtApiTrendPct(kpiApi?.overdue_rate.trend)}
              />
              <TaskKpiCard
                label="Chờ phản hồi KH"
                value={tabCounts.wait_customer}
                accent="amber"
                sub="Cần chạm lại"
                trend={null}
              />
              <TaskKpiCard
                label="High risk (mart)"
                value={kpiApi?.high_risk_count.value ?? "—"}
                accent="indigo"
                trend={fmtApiTrendPct(kpiApi?.high_risk_count.trend)}
                sub={analyticsScopeLabel ?? "KPI dashboard"}
              />
            </>
          ) : (
            <>
              <TaskKpiCard
                label="Việc cần làm hiện tại"
                value={kpis.open}
                accent="blue"
                sub="Không gồm Hoàn thành / Thất bại"
                trend={
                  martHighRiskSpark
                    ? `${martHighRiskSpark} high-risk (KPI mart)`
                    : fmtApiTrendPct(kpiApi?.debt.trend)
                }
              />
              <TaskKpiCard
                label="Quá hạn (SLA)"
                value={overdueSla}
                accent={overdueSla > 0 ? "rose" : "default"}
                sub="Theo hạn từng việc + trạng thái mở"
                trend={fmtApiTrendPct(kpiApi?.overdue_rate.trend)}
              />
              <TaskKpiCard
                label="Giá trị mở ước"
                value={kpiApi?.debt.value ?? "—"}
                accent="emerald"
                trend={fmtApiTrendPct(kpiApi?.debt.trend)}
                sub={
                  kpiApi
                    ? `Ước từ việc mở (task): ${kpis.valueOpen.toFixed(2)} tỷ`
                    : `${kpis.valueOpen.toFixed(2)} tỷ (task)`
                }
              />
              <TaskKpiCard
                label="Đang xử lý"
                value={processingCount}
                accent="indigo"
                sub={
                  kpis.total > 0
                    ? `${Math.round((processingCount / kpis.total) * 100)}% trên tổng queue`
                    : "Giai đoạn gọi / mail / đã giao"
                }
                trend={kpis.total ? `${tabCounts.wait_customer} chờ KH` : null}
              />
              <TaskKpiCard
                label="Hoàn thành tuần"
                value={recoveryThisWeek.count}
                accent="violet"
                sub={
                  recoveryThisWeek.billionTy > 0
                    ? `${recoveryThisWeek.billionTy.toFixed(2)} tỷ · log 7 ngày`
                    : "Case có log hoàn tất trong 7 ngày"
                }
                trend={kpis.done ? `${kpis.done} hoàn tất tổng nạp` : null}
              />
            </>
          )}
        </div>

        {feedback ? (
          <p className="text-xs text-slate-700 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">
            {feedback}
          </p>
        ) : null}

        {(isLoading || isPending) && (
          <div className="flex items-center justify-center py-8 rounded-xl border bg-white">
            <Loader2 className="w-5 h-5 text-blue-600 animate-spin" />
            <span className="ml-2 text-sm text-gray-500">Đang tải...</span>
          </div>
        )}

        {isError && (
          <div className="py-8 text-sm text-rose-500 text-center">Không thể tải danh sách công việc</div>
        )}

        {!isLoading && !isPending && !isError && (!tasks || tasks.length === 0) && (
          <div className="py-8 text-sm text-gray-400 text-center">Chưa có công việc nào</div>
        )}

        {!isLoading && !isPending && !isError && tasks && tasks.length > 0 && (
          <div className="space-y-2 pb-1">
            <div className="flex flex-wrap items-center gap-2">
              {(
                [
                  ["all", "Tất cả", tabCounts.all],
                  ["overdue", "Quá hạn", tabCounts.overdue],
                  ["processing", "Đang xử lý", tabCounts.processing],
                  ["wait_customer", "Chờ phản hồi", tabCounts.wait_customer],
                  ["commitment", "Cam kết TT", tabCounts.commitment],
                  ["done", "Hoàn thành", tabCounts.done],
                ] as const satisfies ReadonlyArray<readonly [ListTab, string, number]>
              ).map(([id, label, n]) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => setListTab(id)}
                    className={cn(
                      "px-3 py-1.5 rounded-lg text-xs font-extrabold border-2 transition-colors",
                      listTab === id
                        ? workspacePurpose === "followup"
                          ? "border-amber-600 bg-amber-50 text-amber-950 shadow-sm"
                          : "border-blue-600 bg-blue-50 text-blue-900 shadow-sm"
                        : "border-slate-200 text-slate-600 hover:bg-slate-50 font-semibold"
                    )}
                >
                  {label} ({n})
                </button>
              ))}
              {tabCounts.failed > 0 ? (
                <button
                  type="button"
                  onClick={() => setListTab("failed")}
                  className={cn(
                    "px-3 py-1.5 rounded-lg text-xs font-extrabold border-2 transition-colors",
                    listTab === "failed"
                      ? "border-rose-500 bg-rose-50 text-rose-900 shadow-sm"
                      : "border-slate-200 text-slate-600 hover:bg-slate-50 font-semibold"
                  )}
                >
                  Thất bại ({tabCounts.failed})
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => setWorkspaceExtraFiltersOpen((v) => !v)}
                className={cn(
                  "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-extrabold border-2 transition-colors",
                  workspaceExtraFiltersOpen
                    ? "border-slate-800 bg-slate-900 text-white"
                    : "border-slate-200 text-slate-600 hover:bg-slate-50"
                )}
              >
                <Filter className="w-3.5 h-3.5 shrink-0 opacity-80" />
                Bộ lọc
              </button>
            </div>
            {workspaceExtraFiltersOpen ? (
              <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50/80 px-3 py-2">
                <span className="text-[10px] font-bold uppercase text-slate-500">Ưu tiên</span>
                <select
                  value={prioFilter}
                  onChange={(e) => setPrioFilter(e.target.value as typeof prioFilter)}
                  className="text-xs border rounded-lg px-2 py-1.5 bg-white"
                >
                  <option value="all">Mọi mức</option>
                  <option value="Cao">Cao</option>
                  <option value="Trung bình">Trung bình</option>
                  <option value="Thấp">Thấp</option>
                </select>
                <input
                  value={assigneeQ}
                  onChange={(e) => setAssigneeQ(e.target.value)}
                  placeholder="Lọc người phụ trách…"
                  className="text-xs border rounded-lg px-2 py-1.5 min-w-[160px] bg-white"
                />
              </div>
            ) : null}
            {workspacePurpose !== "followup" ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[10px] font-bold uppercase tracking-wide text-slate-500">
                  Hàng đợi ưu tiên
                </span>
                {(
                  [
                    ["urgent", "Khẩn cấp", Flame],
                    ["followup", "Cần follow-up", PhoneCall],
                    ["large", "Giá trị lớn (≥3 tỷ)", Banknote],
                  ] as const
                ).map(([id, label, Ico]) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() =>
                      setQueuePreset((prev) => (prev === id ? null : (id as QueuePreset)))
                    }
                    className={cn(
                      "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-extrabold border-2 transition-colors",
                      queuePreset === id
                        ? "border-violet-600 bg-violet-100 text-violet-950 shadow-sm"
                        : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50 font-semibold"
                    )}
                  >
                    <Ico className="w-3.5 h-3.5 shrink-0 opacity-80" />
                    {label}
                  </button>
                ))}
                {queuePreset ? (
                  <button
                    type="button"
                    className="text-[11px] text-slate-500 underline"
                    onClick={() => setQueuePreset(null)}
                  >
                    Xóa lọc queue
                  </button>
                ) : null}
              </div>
            ) : null}
          </div>
        )}

        {!isLoading && !isPending && !isError && tasks && tasks.length > 0 && (
          <div
            className={cn(
              "grid grid-cols-1 xl:grid-cols-[minmax(0,7fr)_minmax(0,3fr)] gap-4 xl:gap-5 xl:items-stretch w-full max-w-full",
              workspacePurpose === "followup" &&
                "rounded-2xl ring-2 ring-amber-300/60 bg-amber-50/15 p-2 xl:p-3"
            )}
          >
            <div className="min-w-0 w-full flex flex-col">
              <div
                className={cn(
                  "overflow-x-auto rounded-xl border-2 bg-white shadow-md w-full flex-1 min-h-0",
                  workspacePurpose === "followup"
                    ? "border-slate-200 border-t-[3px] border-t-slate-700"
                    : "border-slate-300/90"
                )}
              >
                <table className={cn("w-full text-xs min-w-[960px]")}>
                  <caption className="caption-top px-3 pt-2 pb-1 text-left text-[11px] font-medium text-slate-600">
                    {workspacePurpose === "followup"
                      ? "Bảng tasks — cùng dữ liệu inbox; chỉ khác bộ lọc / mục đích màn hình."
                      : "Bảng inbox — toàn bộ tác vụ theo tab và lọc bên dưới."}
                  </caption>
                  <thead>
                    <tr className="bg-slate-100/90 border-b-2 border-slate-400 text-[10px] uppercase tracking-wide text-slate-800 font-extrabold">
                      <th className="w-10 py-2.5 pl-3 pr-1 font-semibold" aria-label="Chọn" />
                      <th className="text-left py-2.5 px-3 font-semibold">Khách hàng</th>
                      <th className="text-left py-2.5 px-3 font-semibold whitespace-nowrap">Risk</th>
                      <th className="text-right py-2.5 px-3 font-semibold">Giá trị</th>
                      <th className="text-left py-2.5 px-3 font-semibold">SLA</th>
                      <th className="text-left py-2.5 px-3 font-semibold min-w-[120px]">Workflow</th>
                      <th className="text-left py-2.5 px-3 font-semibold whitespace-nowrap">Ưu tiên</th>
                      <th className="text-left py-2.5 px-3 font-semibold">Phụ trách</th>
                      <th className="text-right py-2.5 pr-3 pl-1 font-semibold w-[88px]">Thao tác</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-100">{renderTableRows()}</tbody>
                </table>
              </div>
            </div>

            <aside className="rounded-xl border-2 border-slate-300/90 bg-gradient-to-b from-slate-50/90 to-white p-4 shadow-md xl:sticky xl:top-4 xl:max-h-[calc(100vh-5rem)] xl:overflow-y-auto flex flex-col w-full min-w-0 min-h-[min(88vh,680px)]">
              {selected ? (
                <>
                  <div className="flex items-start justify-between gap-2 shrink-0 pb-3 border-b border-slate-200">
                    <div className="min-w-0">
                      <h2 className="text-sm font-bold text-slate-900 leading-snug">
                        {displayCustomerName(selected)}
                      </h2>
                      {riskMatch?.customer_id ? (
                        <p className="text-[10px] font-mono text-slate-500 mt-0.5">
                          Mã KH / MST · {riskMatch.customer_id}
                        </p>
                      ) : (
                        <p className="text-[10px] text-slate-400 mt-0.5">
                          Chưa khớp mart — chưa có mã từ API risk-customers
                        </p>
                      )}
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {selectedRiskBadge ? (
                        <span
                          className={cn(
                            "text-[10px] font-bold px-2 py-0.5 rounded border shrink-0",
                            selectedRiskBadge.cls
                          )}
                        >
                          {selectedRiskBadge.label}
                        </span>
                      ) : null}
                      <button
                        type="button"
                        className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800"
                        aria-label="Đóng panel"
                        onClick={() => {
                          setPanelDismissed(true)
                          setSelectedId(null)
                        }}
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-0.5 rounded-lg border-2 border-slate-200 bg-white p-0.5 shrink-0 mt-2">
                    {(
                      workspacePurpose === "followup"
                        ? ([
                            ["detail", "Chi tiết"],
                            ["workflow", "Workflow"],
                            ["history", "Lịch sử"],
                          ] as const)
                        : ([
                            ["detail", "Chi tiết"],
                            ["workflow", "Workflow"],
                            ["history", "Lịch sử"],
                            ["docs", "Tài liệu"],
                            ["notes", "Ghi chú"],
                          ] as const satisfies ReadonlyArray<readonly [WorkspaceRightTab, string]>)
                    ).map(([id, label]) => (
                      <button
                        key={id}
                        type="button"
                        onClick={() => setWorkspaceRightTab(id)}
                        className={cn(
                          "flex-1 min-w-[56px] text-[10px] font-bold py-1.5 px-0.5 rounded-md transition-colors",
                          workspaceRightTab === id
                            ? "bg-slate-900 text-white shadow-sm"
                            : "text-slate-600 hover:bg-slate-50"
                        )}
                      >
                        {label}
                      </button>
                    ))}
                  </div>

                  <div className="flex flex-col gap-3 flex-1 min-h-0 mt-3 overflow-y-auto pr-0.5">
                    {workspaceRightTab === "detail" ? (
                      <>
                        <div className="grid grid-cols-2 gap-2">
                          <div className="rounded-xl border-2 border-slate-200 bg-white p-3 shadow-sm">
                            <p className="text-[10px] font-extrabold uppercase text-slate-500 tracking-wide">
                              Giá trị công nợ
                            </p>
                            <p className="text-lg font-black text-blue-950 tabular-nums mt-1 leading-tight">
                              {riskMatch ? formatOutstandingTy(riskMatch.outstanding) : selected.amount ?? "—"}
                            </p>
                          </div>
                          <div className="rounded-xl border-2 border-slate-200 bg-white p-3 shadow-sm">
                            <p className="text-[10px] font-extrabold uppercase text-slate-500 tracking-wide">
                              Số ngày quá hạn
                            </p>
                            <p
                              className={cn(
                                "text-lg font-black tabular-nums mt-1 leading-tight",
                                riskMatch?.aging_days_since_last_payment != null &&
                                  riskMatch.aging_days_since_last_payment >= 45
                                  ? "text-rose-600"
                                  : slaDaysOverdue(selected.due_at) != null
                                    ? "text-rose-600"
                                    : "text-slate-800"
                              )}
                            >
                              {riskMatch?.aging_days_since_last_payment != null
                                ? `${Math.round(riskMatch.aging_days_since_last_payment)} ngày`
                                : slaDaysOverdue(selected.due_at) != null
                                  ? `${slaDaysOverdue(selected.due_at)} ngày (SLA)`
                                  : "—"}
                            </p>
                          </div>
                        </div>
                        <AgingBucketBar days={riskMatch?.aging_days_since_last_payment} />
                        <button
                          type="button"
                          onClick={() => setDetailProfileOpen((v) => !v)}
                          className="flex w-full items-center justify-between rounded-lg border-2 border-slate-200 bg-white px-3 py-2 text-left text-[11px] font-bold text-slate-800 hover:bg-slate-50"
                        >
                          Thông tin khách hàng
                          <ChevronDown
                            className={cn(
                              "w-4 h-4 text-slate-500 transition-transform",
                              detailProfileOpen && "rotate-180"
                            )}
                          />
                        </button>
                        {detailProfileOpen ? (
                          <section className="rounded-lg border-2 border-slate-200 bg-white p-3 space-y-2 shadow-sm">
                            <div className="rounded-md border border-slate-200 bg-slate-50/80 px-2 py-2">
                              <p className="text-[9px] font-bold uppercase text-slate-500 mb-1">Trạng thái workflow</p>
                              <select
                                value={(selected.status ?? "Chờ xử lý").trim()}
                                onChange={(e) => {
                                  const v = e.target.value
                                  runPatch(
                                    selected.id,
                                    { status: v, activity_append: `Đổi trạng thái → ${v}` },
                                    `Đã cập nhật trạng thái: ${v}`
                                  )
                                }}
                                disabled={patch.isPending}
                                className={cn(
                                  "w-full rounded-md border px-2 py-1.5 text-[11px] font-medium bg-white",
                                  statusBadgeClasses(selected.status ?? "")
                                )}
                              >
                                {!(TASK_STATUS_SELECT as readonly string[]).includes((selected.status ?? "").trim()) ? (
                                  <option value={(selected.status ?? "").trim()}>{selected.status}</option>
                                ) : null}
                                {TASK_STATUS_SELECT.map((opt) => (
                                  <option key={opt} value={opt}>
                                    {opt}
                                  </option>
                                ))}
                              </select>
                            </div>
                            <p className="text-[11px] text-slate-600">
                              Phụ trách:{" "}
                              <span className="font-semibold text-slate-900">{selected.assignee ?? "—"}</span>
                            </p>
                            <Link
                              to="/admin/risk-customers"
                              className="inline-flex items-center gap-0.5 text-[11px] font-semibold text-violet-700 hover:underline w-fit"
                            >
                              Xem phân tích chi tiết
                              <ChevronRight className="w-3 h-3" />
                            </Link>
                            <div className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50/50 px-2 py-2">
                              <UserCog className="w-4 h-4 text-slate-500 shrink-0 mt-0.5" />
                              <div>
                                <p className="text-[10px] font-bold uppercase text-slate-500">Nguồn giao việc</p>
                                <p className="text-[11px] text-slate-700 leading-snug">{inferTaskSource(selected)}</p>
                              </div>
                            </div>
                            <Link to={`/admin/accounting/receivables?q=${encodeURIComponent(displayCustomerName(selected))}`}>
                              <Button type="button" size="sm" variant="secondary" className="text-xs w-full">
                                Hồ sơ công nợ KH
                                <ChevronRight className="w-3 h-3 ml-1" />
                              </Button>
                            </Link>
                          </section>
                        ) : null}
                        {workspacePurpose === "inbox" ? (
                          <section className="rounded-xl border-2 border-violet-300/80 bg-violet-50/40 p-3 min-h-[200px] flex flex-col shadow-inner">
                            <p className="text-[10px] font-black uppercase text-violet-950 mb-2 flex items-center gap-1.5">
                              <Sparkles className="w-4 h-4" />
                              Copilot — giải thích rủi ro
                            </p>
                            <RiskExplainPanel
                              highlightCustomerId={riskMatch?.customer_id ?? null}
                              className="flex-1 min-h-[180px] shadow-sm border-2 border-violet-200/80"
                            />
                          </section>
                        ) : (
                          <p className="text-[11px] text-slate-600 rounded-lg border border-slate-200 bg-white px-3 py-2">
                            Giải thích rủi ro đầy đủ (Copilot) có trên màn{" "}
                            <Link to="/admin/actions/tasks" className="font-semibold text-violet-700 hover:underline">
                              Việc cần làm
                            </Link>{" "}
                            hoặc{" "}
                            <Link to="/admin/risk-customers" className="font-semibold text-violet-700 hover:underline">
                              Phân tích rủi ro
                            </Link>
                            .
                          </p>
                        )}
                      </>
                    ) : null}

                    {workspaceRightTab === "workflow" ? (
                      <>
                        <section className="rounded-lg border-2 border-slate-200 bg-white/90 p-3 shadow-sm">
                          <p className="text-[10px] font-bold uppercase text-slate-600 flex items-center gap-1.5">
                            <GitBranch className="w-3.5 h-3.5 shrink-0" />
                            Workflow timeline
                          </p>
                          <p className="text-xs font-extrabold text-slate-900 mt-1.5">
                            {taskWorkflowStageLabel(selected.status)} —{" "}
                            <span className="text-sky-800 tabular-nums">
                              {taskWorkflowProgressPct(selected.status)}%
                            </span>
                          </p>
                          <ol className="mt-3 space-y-0 border-l-[3px] border-slate-400 ml-1 pl-3 max-h-[min(42vh,360px)] overflow-y-auto pr-1">
                            {selectedWorkflowSteps.map((step) => (
                              <li key={step.id} className="relative pb-4 last:pb-0">
                                <span
                                  className={cn(
                                    "absolute -left-[21px] top-0.5 flex h-4 w-4 items-center justify-center rounded-full border-2 bg-white",
                                    step.state === "done"
                                      ? "border-blue-500 text-blue-600"
                                      : step.state === "current"
                                        ? "border-violet-500 text-violet-600 ring-2 ring-violet-100"
                                        : "border-slate-200 text-slate-300"
                                  )}
                                >
                                  {step.state === "done" ? (
                                    <CheckCircle2 className="w-3 h-3" />
                                  ) : step.state === "current" ? (
                                    <Circle className="w-2.5 h-2.5 fill-violet-500 stroke-violet-600" />
                                  ) : (
                                    <Circle className="w-2.5 h-2.5 text-slate-200" strokeWidth={1.5} />
                                  )}
                                </span>
                                <p
                                  className={cn(
                                    "text-xs font-extrabold leading-snug",
                                    step.state === "upcoming" ? "text-slate-400 font-bold" : "text-slate-900"
                                  )}
                                >
                                  {step.label}
                                  {step.state === "current" ? (
                                    <span className="ml-1.5 text-[10px] font-bold uppercase text-violet-600">
                                      hiện tại
                                    </span>
                                  ) : null}
                                </p>
                                {step.at ? (
                                  <p className="text-[10px] font-mono text-slate-500 mt-0.5">
                                    {step.at.replace("T", " ").slice(0, 16)}
                                  </p>
                                ) : null}
                                {step.note ? (
                                  <p className="text-[11px] text-slate-600 mt-1 leading-snug line-clamp-3">{step.note}</p>
                                ) : null}
                              </li>
                            ))}
                          </ol>
                        </section>
                        <WorkspaceAiInsightBlock task={selected} riskMatch={riskMatch} kpi={kpiApi} />
                        <div className="rounded-lg border border-violet-200 bg-violet-50/80 p-3">
                          <p className="text-[10px] font-bold uppercase text-violet-900 mb-1">Ghi chú nhanh</p>
                          {selected.manager_note ? (
                            <p className="text-[12px] text-slate-800 leading-snug font-medium">{selected.manager_note}</p>
                          ) : (
                            <p className="text-[11px] text-slate-500">Chưa có ghi chú CRM — dùng tab Ghi chú hoặc giao việc.</p>
                          )}
                        </div>
                        <section>
                          <p className="text-[10px] font-bold uppercase text-slate-500 mb-2">Hành động nhanh</p>
                          <div className="grid grid-cols-2 gap-2">
                            <Button
                              type="button"
                              size="sm"
                              className="text-[10px] h-9 bg-emerald-600 hover:bg-emerald-700 text-white border-0"
                              onClick={() => setFeedback("Ghi nhận cuộc gọi — tích hợp CRM khi có số trong mart.")}
                            >
                              <Phone className="w-3 h-3 mr-1" />
                              Gọi điện
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              className="text-[10px] h-9 bg-blue-600 hover:bg-blue-700 text-white border-0"
                              onClick={() => {
                                const name = displayCustomerName(selected)
                                window.location.href = `mailto:?subject=${encodeURIComponent(`Nhắc nợ — ${name}`)}`
                              }}
                            >
                              <Mail className="w-3 h-3 mr-1" />
                              Gửi email
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              className="text-[10px] h-9 border-violet-300 text-violet-950"
                              onClick={() => {
                                const title = encodeURIComponent(`Follow-up — ${displayCustomerName(selected)}`)
                                window.open(
                                  `https://calendar.google.com/calendar/render?action=TEMPLATE&text=${title}`,
                                  "_blank",
                                  "noopener,noreferrer"
                                )
                              }}
                            >
                              <CalendarPlus className="w-3 h-3 mr-1" />
                              Đặt lịch hẹn
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              className="text-[10px] h-9 border-rose-300 text-rose-800"
                              disabled={patch.isPending}
                              onClick={() =>
                                runPatch(
                                  selected.id,
                                  {
                                    status: "Leo thang (Escalated)",
                                    activity_append: "Leo thang — chuyển quản lý / ban TGĐ xem xét",
                                  },
                                  "Đã đánh dấu leo thang."
                                )
                              }
                            >
                              <TrendingUp className="w-3 h-3 mr-1" />
                              Escalate
                            </Button>
                          </div>
                          <div className="mt-2 grid grid-cols-1 gap-2">
                            <Button type="button" size="sm" variant="secondary" className="text-xs w-full" onClick={() => openAssign(selected)}>
                              Giao việc / ghi chú chi tiết…
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              className="text-xs w-full"
                              disabled={patch.isPending}
                              onClick={() =>
                                runPatch(
                                  selected.id,
                                  {
                                    status: "Tranh chấp (Disputed)",
                                    activity_append: "Ghi nhận tranh chấp / khiếu nại công nợ",
                                  },
                                  "Đã ghi nhận tranh chấp."
                                )
                              }
                            >
                              Tranh chấp (Disputed)
                            </Button>
                          </div>
                        </section>
                      </>
                    ) : null}

                    {workspaceRightTab === "history" ? (
                      <div className="flex flex-col gap-2 flex-1 min-h-0">
                        <p className="text-[10px] font-bold uppercase text-slate-600 shrink-0">Nhật ký follow-up (API)</p>
                        {selected.activity_log && selected.activity_log.length > 0 ? (
                          <ul className="flex-1 space-y-2.5 overflow-y-auto border-l-2 border-violet-400 pl-3 ml-1 min-h-[320px] pr-1">
                            {selected.activity_log.map((a, i) => (
                              <li key={`${a.at}-${i}-h`} className="text-[12px] text-slate-700 relative leading-snug">
                                <span className="absolute -left-[15px] top-1.5 w-2 h-2 rounded-full bg-violet-500 ring-2 ring-white" />
                                <span className="font-mono text-[10px] text-slate-500 block">
                                  {a.at.replace("T", " ").slice(0, 19)}
                                </span>
                                {a.text}
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="text-[12px] text-slate-400">Chưa có sự kiện — dùng thao tác nhanh để ghi nhận.</p>
                        )}
                      </div>
                    ) : null}

                    {workspaceRightTab === "docs" ? (
                      <div className="rounded-xl border-2 border-dashed border-slate-300 bg-white p-6 text-center">
                        <FileText className="w-10 h-10 text-slate-300 mx-auto mb-2" />
                        <p className="text-sm font-bold text-slate-700">Tài liệu đính kèm</p>
                        <p className="text-[11px] text-slate-500 mt-2 leading-relaxed">
                          Kho tài liệu hợp đồng / biên bản sẽ kết nối API hoặc storage công ty. Hiện chưa có file cho
                          task này.
                        </p>
                      </div>
                    ) : null}

                    {workspaceRightTab === "notes" ? (
                      <div className="space-y-3 rounded-xl border-2 border-slate-200 bg-white p-3 shadow-sm">
                        <p className="text-[10px] font-bold uppercase text-slate-600">Ghi chú nội bộ</p>
                        {selected.manager_note ? (
                          <p className="text-[12px] text-slate-800 leading-snug whitespace-pre-wrap">{selected.manager_note}</p>
                        ) : (
                          <p className="text-[11px] text-slate-500">Chưa có ghi chú từ modal giao việc.</p>
                        )}
                        <textarea
                          readOnly
                          rows={4}
                          className="w-full text-xs border rounded-lg px-2 py-2 bg-slate-50 text-slate-500 resize-none"
                          placeholder="Sửa ghi chú qua “Giao việc / ghi chú chi tiết…” (PATCH API) — ô nhập trực tiếp sắp có."
                        />
                      </div>
                    ) : null}
                  </div>
                </>
              ) : (
                <div className="space-y-4 flex-1 flex flex-col">
                  <div>
                    <p className="text-[10px] font-bold uppercase text-violet-800 flex items-center gap-1">
                      <Sparkles className="w-3.5 h-3.5" />
                      AI tóm tắt hàng đợi
                    </p>
                    <p className="text-sm text-slate-700 mt-2 leading-relaxed">
                      {(() => {
                        const first = (tasks ?? []).find((t) =>
                          isPendingStatus((t.status ?? "").trim())
                        )
                        return first
                          ? deriveAiRationale(first)[0]
                          : "Ưu tiên xử lý các việc có mức Cao và các khoản quá hạn SLA. Dùng “Tạo việc top 5 KH (AI)” để làm đầy queue từ mart — rất giống SaaS vận hành thực tế."
                      })()}
                    </p>
                  </div>
                  <div className="rounded-lg border border-slate-200 bg-white p-3">
                    <p className="text-[10px] font-bold uppercase text-slate-500">KPI nhanh</p>
                    <div className="mt-2 grid grid-cols-2 gap-2 text-[11px]">
                      <div>
                        <span className="text-slate-500">Chờ xử lý:</span>{" "}
                        <span className="font-bold text-slate-900">{kpis.pending}</span>
                      </div>
                      <div>
                        <span className="text-slate-500">Quá SLA:</span>{" "}
                        <span className={cn("font-bold", overdueSla > 0 ? "text-rose-600" : "text-slate-900")}>
                          {overdueSla}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-500">Giá trị mở:</span>{" "}
                        <span className="font-bold text-slate-900">{kpis.valueOpen.toFixed(2)} tỷ</span>
                      </div>
                      <div>
                        <span className="text-slate-500">Đang chạy:</span>{" "}
                        <span className="font-bold text-slate-900">{kpis.inProg + kpis.assigned}</span>
                      </div>
                    </div>
                  </div>
                  <div className="rounded-lg border border-emerald-100 bg-emerald-50/40 p-3 flex-1">
                    <p className="text-[10px] font-bold uppercase text-emerald-800">Hướng dẫn xử lý</p>
                    <ol className="mt-2 space-y-1.5 text-[11px] text-slate-700 list-decimal pl-4">
                      <li>Chọn một dòng để xem timeline, ghi chú và thao tác nhanh.</li>
                      <li>Cập nhật trạng thái (Chi tiết · Workflow) và dùng cột Workflow trên bảng để đọc tiến độ.</li>
                      <li>Dùng “Hàng đợi ưu tiên” phía trên bảng để lọc khẩn cấp, follow-up hoặc giá trị lớn.</li>
                    </ol>
                  </div>
                </div>
              )}
            </aside>
          </div>
        )}

        <TaskAssignModal
          open={assignOpen}
          task={assignTask}
          defaultAssignees={defaultAssignees}
          onOpenChange={setAssignOpen}
          isPending={patch.isPending}
          onConfirm={(payload) => {
            if (!assignTask) return
            const t = assignTask
            runPatch(
              t.id,
              {
                status: "Đã giao",
                assignee: payload.assignee,
                due_at: payload.due_at,
                note: payload.note,
                activity_append: `Giao cho ${payload.assignee} · hạn ${payload.due_at}`,
              },
              "Đã giao việc — đã lưu trên server."
            )
            if (payload.send_email) {
              const name = displayCustomerName(t)
              window.location.href = `mailto:?subject=${encodeURIComponent(
                `[FIAM] Giao việc thu hồi — ${name}`
              )}&body=${encodeURIComponent(
                `Giao cho: ${payload.assignee}\n\n${payload.note}\n\nDeadline: ${payload.due_at}\nƯu tiên: ${payload.priority}`
              )}`
            }
            setAssignOpen(false)
          }}
        />
      </div>
    )
  }

  /* ─── compact (dashboard embed) ─── */
  return (
    <div
      className={cn(
        "bg-white rounded-xl border border-gray-200 p-5",
        variant === "analytics" && "shadow-sm"
      )}
    >
      {variant === "default" ? (
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-base font-semibold text-gray-900">Việc cần làm hôm nay</h3>
          {tasks && tasks.length > 0 && (
            <span className="px-2 py-0.5 text-xs font-medium bg-blue-100 text-blue-800 rounded-full">
              {tasks.length}
            </span>
          )}
        </div>
      ) : null}

      {feedback ? (
        <p className="mb-3 text-xs text-slate-700 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">
          {feedback}
        </p>
      ) : null}

      {(isLoading || isPending) && (
        <div className="flex items-center justify-center py-8">
          <Loader2 className="w-5 h-5 text-blue-600 animate-spin" />
          <span className="ml-2 text-sm text-gray-500">Đang tải...</span>
        </div>
      )}

      {isError && (
        <div className="flex items-center justify-center py-8 text-sm text-rose-500">
          Không thể tải danh sách công việc
        </div>
      )}

      {!isLoading && !isPending && !isError && (!tasks || tasks.length === 0) && (
        <div className="flex items-center justify-center py-8 text-sm text-gray-400">
          Chưa có công việc nào
        </div>
      )}

      {!isLoading && !isPending && !isError && tasks && tasks.length > 0 && (
        <div className="overflow-x-auto rounded-lg border border-gray-100">
          <table className="w-full text-xs min-w-[800px]">
            <thead>
              <tr className="bg-slate-50 border-b border-gray-200 text-[10px] uppercase tracking-wide text-slate-600">
                <th className="text-left py-2.5 px-3 font-semibold">Khách / việc</th>
                <th className="text-right py-2.5 px-3 font-semibold">Số tiền</th>
                <th className="text-left py-2.5 px-3 font-semibold">Ưu tiên</th>
                <th className="text-left py-2.5 px-3 font-semibold">Hạn</th>
                <th className="text-left py-2.5 px-3 font-semibold">Phụ trách</th>
                <th className="text-left py-2.5 px-3 font-semibold">Trạng thái</th>
                <th className="text-right py-2.5 px-3 font-semibold">Thao tác</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {tasks.slice(0, 5).map((task) => {
                const style = iconMap[task.icon] ?? iconMap["alert-circle"]
                const Icon = style.Icon
                const displayName = displayCustomerName(task)
                const subtitle = task.reason || task.description || task.title
                const st = task.status ?? "Chờ xử lý"
                const aiLines = deriveAiRationale(task)
                return (
                  <tr key={task.id} className="hover:bg-slate-50/80 align-top">
                    <td className="py-2.5 px-3 max-w-[260px]">
                      <div className="flex gap-2">
                        <div
                          className={cn(
                            "w-8 h-8 rounded-md flex items-center justify-center flex-shrink-0",
                            style.iconBg
                          )}
                        >
                          <Icon className={cn("w-4 h-4", style.iconColor)} />
                        </div>
                        <div className="min-w-0">
                          <div className="text-sm font-semibold text-gray-900 line-clamp-2">
                            {displayName}
                          </div>
                          <div className="text-[11px] text-slate-600 mt-0.5 line-clamp-2 leading-snug">
                            {subtitle}
                          </div>
                          <div className="text-[10px] text-violet-800 mt-1 line-clamp-2 leading-snug">
                            <span className="font-semibold text-violet-900">AI: </span>
                            {aiLines[0]}
                            {aiLines.length > 1 ? " · …" : ""}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="py-2.5 px-3 text-right font-semibold text-gray-900 whitespace-nowrap">
                      {task.amount ?? "—"}
                    </td>
                    <td className="py-2.5 px-3">
                      <span
                        className={cn(
                          "inline-flex px-2 py-0.5 rounded border text-[10px] font-semibold",
                          priorityColors[task.priority]
                        )}
                      >
                        {task.priority}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-slate-600 whitespace-nowrap">{task.due_at ?? "—"}</td>
                    <td className="py-2.5 px-3 text-slate-600">{task.assignee ?? "—"}</td>
                    <td className="py-2.5 px-3">
                      <span
                        className={cn(
                          "inline-flex px-2 py-0.5 rounded border text-[10px] font-medium",
                          statusBadgeClasses(st)
                        )}
                      >
                        {st}
                      </span>
                    </td>
                    <td className="py-2.5 px-3 text-right">
                      <div className="inline-flex items-center justify-end gap-1">
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          disabled={patch.isPending}
                          className="h-7 px-2 text-[10px] normal-case tracking-normal font-medium text-blue-800 border-blue-200 bg-blue-50/50 hover:bg-blue-100"
                          onClick={() => openAssign(task)}
                        >
                          Giao việc
                        </Button>
                        <Button
                          type="button"
                          size="xs"
                          variant="secondary"
                          disabled={patch.isPending || collectPayment.isPending}
                          className="h-7 px-2 text-[10px] normal-case tracking-normal font-medium"
                          onClick={() =>
                            runCollectAndComplete(
                              task,
                              resolveRiskForTask(task),
                              "widget dashboard"
                            )
                          }
                        >
                          Thu tiền + xong
                        </Button>
                        <DropdownMenu>
                          <DropdownMenuTrigger asChild>
                            <Button
                              type="button"
                              size="icon-xs"
                              variant="outline"
                              className="h-7 w-7 rounded-md border-gray-200"
                              aria-label="Thêm thao tác"
                            >
                              <MoreHorizontal className="w-4 h-4" />
                            </Button>
                          </DropdownMenuTrigger>
                          <DropdownMenuContent align="end" className="w-52">
                            <DropdownMenuItem
                              onClick={() =>
                                setFeedback(
                                  "Mart chưa có số điện thoại — mở CRM hoặc bổ sung cột trong nguồn dữ liệu."
                                )
                              }
                            >
                              Gọi khách hàng
                            </DropdownMenuItem>
                            <DropdownMenuItem
                              onClick={() => {
                                const name = displayName !== "—" ? displayName : task.title
                                const subject = encodeURIComponent(`Nhắc nợ — ${name}`)
                                window.location.href = `mailto:?subject=${subject}`
                                setFeedback("Đã mở ứng dụng email.")
                              }}
                            >
                              Gửi email nhắc nợ
                            </DropdownMenuItem>
                            <DropdownMenuItem onClick={() => openAssign(task)}>Giao chi tiết…</DropdownMenuItem>
                            <DropdownMenuItem
                              onClick={() =>
                                runPatch(
                                  task.id,
                                  {
                                    status: "Đã giao",
                                    activity_append: "Giao nhanh (menu)",
                                  },
                                  "Đã giao việc — trạng thái lưu trên server."
                                )
                              }
                            >
                              Giao cho kế toán (nhanh)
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
      )}

      <TaskAssignModal
        open={assignOpen}
        task={assignTask}
        defaultAssignees={defaultAssignees}
        onOpenChange={setAssignOpen}
        isPending={patch.isPending}
        onConfirm={(payload) => {
          if (!assignTask) return
          const t = assignTask
          runPatch(
            t.id,
            {
              status: "Đã giao",
              assignee: payload.assignee,
              due_at: payload.due_at,
              note: payload.note,
              activity_append: `Giao cho ${payload.assignee} · hạn ${payload.due_at}`,
            },
            "Đã giao việc — đã lưu trên server."
          )
          if (payload.send_email) {
            const name = displayCustomerName(t)
            window.location.href = `mailto:?subject=${encodeURIComponent(`[FIAM] Giao việc — ${name}`)}&body=${encodeURIComponent(
              `${payload.note}\n\nDeadline: ${payload.due_at}`
            )}`
          }
          setAssignOpen(false)
        }}
      />

      <Link
        to="/admin/actions/tasks"
        className={cn(
          "mt-4 block w-full py-2 text-sm font-medium rounded-lg transition-colors text-center",
          variant === "analytics"
            ? "text-violet-700 hover:bg-violet-50 border border-transparent"
            : "text-blue-600 hover:bg-blue-50"
        )}
      >
        {variant === "analytics" ? "Xem thêm việc cần làm" : "Xem tất cả công việc"}
      </Link>
    </div>
  )
}
