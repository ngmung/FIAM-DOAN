import {
  Sparkles,
  Send,
  Lightbulb,
  Loader2,
  Brain,
  ListChecks,
  User,
  Bot,
  Plus,
  AlertCircle,
  CheckCircle2,
  X,
  Zap,
} from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"
import { Link } from "react-router-dom"
import {
  useAskCopilot,
  useAskCopilotV2,
  useCreateCustomTask,
  useCreateRecoveryTasks,
  useExportSummaryCsv,
  useExportSummaryXlsx,
  useTopRisk,
} from "@/hooks/useDashboard"
import type { CopilotResponse } from "@/types/dashboard"
import { Button } from "@/components/ui/button"
import { COPILOT_PREFILL_EVENT, type CopilotPrefillDetail } from "@/lib/copilotPrefill"
import AiContextBar from "@/components/dashboard/AiContextBar"
import { DASHBOARD_PRIMARY_YEAR } from "@/config/dashboardDataScope"
import { cn } from "@/lib/utils"
import { useSelectedCompanyStore } from "@/stores/selectedCompanyStore"

// ─── types ────────────────────────────────────────────────────────────────────
type ChatMessage = {
  id: string
  question: string
  response: CopilotResponse | null
  loading: boolean
  error: boolean
  taskCreated?: boolean
}

type Toast = {
  id: string
  type: "success" | "error" | "info"
  title: string
  subtitle?: string
  link?: { to: string; label: string }
}

type AICopilotBoxProps = {
  dashboardYear?: number
  highRiskCount?: number
  debtTrendPct?: number
  showContextBar?: boolean
  mode?: "admin" | "accountant"
  /** Dùng LLM v2 endpoint khi true (yêu cầu ANTHROPIC_API_KEY hoặc local model) */
  useLLM?: boolean
  /** Danh sách company_id admin đang quản lý — copilot sẽ merge dữ liệu từ tất cả công ty này */
  companyIds?: string[]
}

// ─── InlineToast ──────────────────────────────────────────────────────────────
function InlineToast({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: string) => void }) {
  if (!toasts.length) return null
  return (
    <div className="mx-4 sm:mx-5 mt-3 space-y-2 flex-shrink-0">
      {toasts.map((t) => (
        <div
          key={t.id}
          className={cn(
            "rounded-xl border px-3 py-2 text-xs flex items-start gap-2",
            t.type === "success" && "border-emerald-200 bg-emerald-50 text-emerald-800",
            t.type === "error"   && "border-rose-200 bg-rose-50 text-rose-700",
            t.type === "info"    && "border-violet-200 bg-violet-50 text-violet-800",
          )}
        >
          <div className="flex-1">
            <p className="font-semibold">{t.title}</p>
            {t.subtitle && <p className="mt-0.5 text-[11px] opacity-80">{t.subtitle}</p>}
            {t.link && (
              <Link to={t.link.to} className="mt-1 inline-flex font-bold hover:underline">
                {t.link.label} →
              </Link>
            )}
          </div>
          <button type="button" onClick={() => onDismiss(t.id)} className="shrink-0 opacity-60 hover:opacity-100">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      ))}
    </div>
  )
}

// ─── SectionTitle ─────────────────────────────────────────────────────────────
function SectionTitle({ children }: { children: React.ReactNode }) {
  return (
    <p className="text-[11px] font-bold uppercase tracking-[0.06em] text-violet-800 border-b border-violet-200/60 pb-2 mb-2.5">
      {children}
    </p>
  )
}

// ─── helpers ─────────────────────────────────────────────────────────────────
function _formatSource(source: string): string {
  if (source.startsWith("ollama:")) return source.replace("ollama:", "")
  if (source.startsWith("openai:")) return source.replace("openai:", "")
  if (source.startsWith("claude:")) return "Claude"
  if (source.startsWith("fallback:")) return "fallback"
  if (source.startsWith("Local Risk Engine")) return "mart"
  return source
}

/** Phát hiện câu hỏi về KH rủi ro THẤP để ẩn card top-risk mặc định */
const LOW_RISK_KW = ["thấp nhất", "ít nhất", "an toàn nhất", "an toàn", "lowest", "ít rủi ro"] as const
function isLowRiskQuestion(question: string): boolean {
  const q = question.toLowerCase()
  return LOW_RISK_KW.some((kw) => q.includes(kw))
}

// ─── AiBubble ─────────────────────────────────────────────────────────────────
function AiBubble({
  msg,
  topRiskName,
  topRiskScore,
  topRiskOverdueBn,
  topRiskTotalBn,
  onCreateTask,
  onCreateRecovery,
  onExportCsv,
  onExportXlsx,
  onFollowUp,
  recoveryPending,
  exportPending,
  xlsxPending,
}: {
  msg: ChatMessage
  topRiskName?: string
  topRiskScore?: number
  topRiskOverdueBn?: number
  topRiskTotalBn?: number
  onCreateTask: (messageId: string, title: string) => void
  onCreateRecovery: () => void
  onExportCsv: () => void
  onExportXlsx: () => void
  onFollowUp: (q: string) => void
  recoveryPending: boolean
  exportPending: boolean
  xlsxPending: boolean
}) {
  const createTask = useCreateCustomTask()

  const handleCreateFromSuggestion = () => {
    if (!msg.response || msg.taskCreated) return
    const title = `AI Copilot đề xuất — ${msg.question.slice(0, 70)}`
    const reason = msg.response.answer.slice(0, 500)
    createTask.mutate(
      { title, priority: "Cao", reason },
      {
        onSuccess: () => onCreateTask(msg.id, title),
        onError: () => onCreateTask(msg.id, ""),
      }
    )
  }

  const suggestedQs = msg.response?.suggested_questions ?? []

  return (
    <div className="flex items-start gap-2.5 w-full">
      {/* AI avatar */}
      <div className="w-7 h-7 rounded-xl bg-gradient-to-br from-violet-500 to-blue-600 flex items-center justify-center shadow-sm shadow-violet-500/20 flex-shrink-0 mt-0.5">
        <Bot className="w-3.5 h-3.5 text-white" />
      </div>

      <div className="flex-1 min-w-0">
        {/* loading */}
        {msg.loading && (
          <div className="inline-flex items-center gap-2 px-4 py-3 rounded-2xl rounded-tl-sm bg-gradient-to-br from-violet-50 to-sky-50/50 border border-violet-100/80 text-sm text-gray-600 shadow-sm">
            <Loader2 className="w-4 h-4 text-violet-500 animate-spin flex-shrink-0" />
            <span>AI đang phân tích dữ liệu…</span>
          </div>
        )}

        {/* error */}
        {msg.error && (
          <div className="inline-flex items-center gap-2 px-4 py-3 rounded-2xl rounded-tl-sm bg-rose-50 border border-rose-100 text-sm text-rose-700">
            <AlertCircle className="w-4 h-4 flex-shrink-0" />
            Có lỗi xảy ra khi xử lý câu hỏi. Vui lòng thử lại.
          </div>
        )}

        {/* response */}
        {!msg.loading && !msg.error && msg.response && (
          <div className="rounded-2xl rounded-tl-sm bg-gradient-to-br from-violet-50/90 via-white to-sky-50/40 border border-violet-100/80 p-4 shadow-sm space-y-3 shadow-[inset_0_1px_0_0_rgba(255,255,255,.7)]">
            {/* top risk card — ẩn khi user hỏi về KH rủi ro THẤP */}
            {!isLowRiskQuestion(msg.question) && topRiskName && topRiskScore !== undefined && (
              <div className="rounded-lg border border-white/80 bg-white/70 p-3 shadow-sm">
                <SectionTitle>Khách hàng rủi ro nhất</SectionTitle>
                <p className="text-sm font-bold text-gray-900 leading-snug">{topRiskName}</p>
                <div className="mt-1.5 inline-flex items-center gap-1 rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-bold text-rose-800">
                  ĐIỂM RỦI RO {topRiskScore}/100
                </div>
                <div className="mt-2.5 grid gap-1.5 text-xs text-gray-700">
                  <p className="font-semibold text-gray-900 flex items-center gap-1">
                    <Brain className="w-3.5 h-3.5 text-violet-600" />
                    Tín hiệu rủi ro
                  </p>
                  <ul className="list-disc pl-4 space-y-0.5 text-[11px] leading-relaxed">
                    {(topRiskOverdueBn ?? 0) > 0 ? (
                      <li>Nợ quá hạn ~{topRiskOverdueBn?.toFixed(2)} tỷ — ưu tiên thu hồi.</li>
                    ) : (
                      <li>Quan sát công nợ tổng và điểm composite risk.</li>
                    )}
                    <li>Tổng dư nợ ~{topRiskTotalBn?.toFixed(2)} tỷ — kiểm tra thanh toán gần nhất.</li>
                  </ul>
                </div>
              </div>
            )}

            {/* low risk card — chỉ hiển thị khi user hỏi về KH an toàn/rủi ro thấp */}
            {isLowRiskQuestion(msg.question) && (msg.response?.items?.length ?? 0) > 0 && (
              <div className="rounded-lg border border-white/80 bg-white/70 p-3 shadow-sm">
                <SectionTitle>Khách hàng rủi ro thấp nhất</SectionTitle>
                <p className="text-[11px] text-slate-500 mb-2">Điểm càng thấp càng an toàn · sắp xếp tăng dần</p>
                <ul className="space-y-1.5">
                  {msg.response!.items.map((item, idx) => (
                    <li key={idx} className="flex items-start justify-between gap-3 text-xs">
                      <span className="text-gray-700 flex-1">{item.label}</span>
                      <span className="font-semibold text-emerald-700 flex-shrink-0 tabular-nums">
                        {item.value}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* AI answer */}
            <div className="rounded-lg border border-white/80 bg-white/70 p-3 shadow-sm">
              <SectionTitle>
                <span className="flex items-center gap-1.5">
                  Phân tích · khuyến nghị từ AI
                  {msg.response.source && (
                    <span className="text-[9px] font-normal text-violet-500 normal-case tracking-normal">
                      ({_formatSource(msg.response.source)})
                    </span>
                  )}
                </span>
              </SectionTitle>
              <div className="text-sm text-gray-800 whitespace-pre-line leading-relaxed">
                {msg.response.answer}
              </div>
              {/* Ẩn "Số liệu liên quan" khi LOW_RISK vì items đã hiển thị trong card riêng bên trên */}
              {!isLowRiskQuestion(msg.question) && (msg.response.items?.length ?? 0) > 0 && (
                <div className="mt-3 pt-3 border-t border-violet-100/80">
                  <p className="text-[11px] font-semibold text-gray-900 flex items-center gap-1 mb-2">
                    <ListChecks className="w-3.5 h-3.5 text-violet-600" />
                    Số liệu liên quan
                  </p>
                  <ul className="space-y-1.5">
                    {msg.response.items.map((item, idx) => (
                      <li key={idx} className="flex items-start justify-between gap-3 text-xs">
                        <span className="text-gray-700 flex-1">{item.label}</span>
                        <span className="font-semibold text-gray-900 flex-shrink-0 text-right tabular-nums">
                          {item.value}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>

            {/* follow-up suggested questions */}
            {suggestedQs.length > 0 && (
              <div className="pt-1">
                <p className="text-[10px] font-semibold text-slate-500 mb-1.5 flex items-center gap-1">
                  <Zap className="w-3 h-3 text-amber-400" />
                  Câu hỏi tiếp theo
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {suggestedQs.map((sq, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => onFollowUp(sq)}
                      className="px-2.5 py-1 text-[11px] font-medium text-violet-700 bg-violet-50 hover:bg-violet-100 border border-violet-200 rounded-full transition-colors"
                    >
                      {sq}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* action bar */}
            <div className="flex flex-wrap gap-2 pt-1 border-t border-violet-100/80">
              {msg.response.has_action && (
                <Button
                  type="button"
                  size="xs"
                  disabled={createTask.isPending || !!msg.taskCreated}
                  className={cn(
                    "text-[11px] normal-case tracking-normal font-medium gap-1",
                    msg.taskCreated ? "bg-emerald-600 text-white hover:bg-emerald-600" : ""
                  )}
                  onClick={handleCreateFromSuggestion}
                >
                  {msg.taskCreated ? (
                    <CheckCircle2 className="w-3 h-3" />
                  ) : createTask.isPending ? (
                    <Loader2 className="w-3 h-3 animate-spin" />
                  ) : (
                    <Plus className="w-3 h-3" />
                  )}
                  {msg.taskCreated ? "Đã tạo" : createTask.isPending ? "Đang tạo…" : "Tạo việc từ gợi ý"}
                </Button>
              )}
              <Button
                type="button"
                size="xs"
                disabled={recoveryPending}
                className="text-[11px] normal-case tracking-normal font-medium"
                onClick={onCreateRecovery}
              >
                {recoveryPending ? "Đang tạo…" : "Tạo 3 việc thu hồi"}
              </Button>
              <Button
                type="button"
                variant="outline"
                size="xs"
                disabled={exportPending}
                className="text-[11px] normal-case tracking-normal font-medium border-violet-200"
                onClick={onExportCsv}
              >
                {exportPending ? "Đang tải…" : "Xuất báo cáo"}
              </Button>
              <Button
                type="button"
                variant="outline"
                size="xs"
                disabled={xlsxPending}
                className="text-[11px] normal-case tracking-normal font-medium border-emerald-200 text-emerald-700 hover:bg-emerald-50"
                onClick={onExportXlsx}
              >
                {xlsxPending ? "Đang tải…" : "Xuất Excel"}
              </Button>
              <Link to="/admin/risk-customers">
                <Button
                  type="button"
                  variant="secondary"
                  size="xs"
                  className="text-[11px] normal-case tracking-normal font-medium"
                >
                  Xem khách hàng rủi ro
                </Button>
              </Link>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

// ─── AICopilotBox ─────────────────────────────────────────────────────────────
export default function AICopilotBox({
  dashboardYear,
  highRiskCount,
  debtTrendPct,
  showContextBar = true,
  mode = "accountant",
  useLLM = false,
  companyIds,
}: AICopilotBoxProps) {
  const year = dashboardYear ?? DASHBOARD_PRIMARY_YEAR
  const [input, setInput] = useState("")
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [toasts, setToasts] = useState<Toast[]>([])

  // Use the explicitly-passed list; fall back to the currently-selected company
  const selectedCompanyId = useSelectedCompanyStore((s) => s.selectedCompanyId)
  const selectedCompanyName = useSelectedCompanyStore((s) => s.selectedCompanyName)
  const effectiveCompanyIds = companyIds ?? (selectedCompanyId ? [selectedCompanyId] : undefined)

  const askCopilot   = useAskCopilot()
  const askCopilotV2 = useAskCopilotV2()
  const recovery     = useCreateRecoveryTasks()
  const exportCsv    = useExportSummaryCsv()
  const exportXlsx   = useExportSummaryXlsx()
  const { data: topRisk } = useTopRisk(1)
  const scrollRef = useRef<HTMLDivElement>(null)

  const top = topRisk?.[0]
  const companyHint = selectedCompanyName ? `Công ty: ${selectedCompanyName} · ` : ""
  const scopeHint = useMemo(
    () => `${companyHint}phạm vi năm ${year}`,
    [companyHint, year]
  )

  const addToast = (t: Omit<Toast, "id">) => {
    const id = `t-${Date.now()}`
    setToasts((prev) => [...prev, { ...t, id }])
    setTimeout(() => setToasts((prev) => prev.filter((x) => x.id !== id)), 6000)
  }
  const dismissToast = (id: string) => setToasts((prev) => prev.filter((x) => x.id !== id))

  const roleSuggestedQuestions = useMemo(() => {
    return mode === "admin"
      ? [
          "Doanh thu tháng tới là bao nhiêu?",
          "Khách hàng nào có điểm rủi ro cao nhất?",
          "Dư nợ rủi ro cao hiện tại là bao nhiêu?",
          "Cảnh báo nào cần xử lý gấp?",
          "Nhóm ngành nào có dư nợ rủi ro cao?",
          "Nhóm khách hàng nào cần hạn chế bán chịu?",
        ]
      : [
          "Khách hàng nào cần ưu tiên xử lý rủi ro hôm nay?",
          "Nhóm ngành nào đang có điểm rủi ro tăng?",
          "Doanh thu bị ảnh hưởng nhiều nhất ở đâu?",
          "Dự báo doanh thu 30 ngày tới?",
          "Khách hàng nào ảnh hưởng doanh thu nhiều nhất?",
          "Hành động AI đề xuất tiếp theo là gì?",
        ]
  }, [mode])

  // scroll to bottom
  useEffect(() => {
    const el = scrollRef.current
    if (!el) return
    el.scrollTop = el.scrollHeight
  }, [messages])

  // handle prefill events from other pages
  useEffect(() => {
    const onPrefill = (e: Event) => {
      const ce = e as CustomEvent<CopilotPrefillDetail>
      const q = ce.detail?.question?.trim()
      if (!q) return
      setInput(q)
      requestAnimationFrame(() => {
        document.getElementById("ai-copilot")?.scrollIntoView({ behavior: "smooth", block: "start" })
      })
    }
    window.addEventListener(COPILOT_PREFILL_EVENT, onPrefill)
    return () => window.removeEventListener(COPILOT_PREFILL_EVENT, onPrefill)
  }, [])

  const handleSubmit = (questionOverride?: string) => {
    const q = (questionOverride ?? input).trim()
    if (!q) return

    setInput("")

    const id = `msg-${Date.now()}-${Math.random().toString(36).slice(2)}`
    setMessages((prev) => [...prev, { id, question: q, response: null, loading: true, error: false }])

    const onSuccess = (data: CopilotResponse) =>
      setMessages((prev) =>
        prev.map((m) => (m.id === id ? { ...m, loading: false, response: data } : m))
      )
    const onError = () =>
      setMessages((prev) =>
        prev.map((m) => (m.id === id ? { ...m, loading: false, error: true } : m))
      )

    if (useLLM) {
      askCopilotV2.mutate(
        { question: q, dashboardYear: year, highRiskCount, debtTrendPct, role: mode, companyIds: effectiveCompanyIds },
        { onSuccess, onError }
      )
    } else {
      askCopilot.mutate(
        { question: q, dashboardYear: year, highRiskCount, debtTrendPct },
        { onSuccess, onError }
      )
    }
  }

  const handleRecovery = () => {
    recovery.mutate(3, {
      onSuccess: (d) =>
        addToast({
          type: "success",
          title: `✓ Đã tạo ${d.count} việc thu hồi công nợ.`,
          subtitle: "Việc đã thêm vào Việc cần làm và Lịch nhắc việc.",
          link: { to: "/admin/actions/tasks", label: "Xem việc cần làm" },
        }),
      onError: () =>
        addToast({ type: "error", title: "Không tạo được việc thu hồi.", subtitle: "Kiểm tra đăng nhập và dữ liệu." }),
    })
  }

  const handleExportCsv = () => {
    exportCsv.mutate(undefined, {
      onSuccess: () =>
        addToast({ type: "info", title: "Đã tải CSV tóm tắt KPI + top rủi ro từ server." }),
      onError: () =>
        addToast({ type: "error", title: "Xuất báo cáo thất bại.", subtitle: "Kiểm tra đăng nhập và API." }),
    })
  }

  const handleExportXlsx = () => {
    exportXlsx.mutate(undefined, {
      onSuccess: () =>
        addToast({ type: "info", title: "Đã tải Excel tóm tắt KPI + top rủi ro từ server." }),
      onError: () =>
        addToast({ type: "error", title: "Xuất Excel thất bại.", subtitle: "Kiểm tra đăng nhập và API." }),
    })
  }

  const handleTaskCreated = (messageId: string, title: string) => {
    setMessages((prev) =>
      prev.map((m) => (m.id === messageId ? { ...m, taskCreated: true } : m))
    )
    if (title) {
      addToast({
        type: "success",
        title: `✓ Đã tạo việc: "${title.slice(0, 60)}…"`,
        subtitle: "Việc đã thêm vào Việc cần làm và Lịch nhắc việc.",
        link: { to: "/admin/actions/tasks", label: "Xem việc cần làm" },
      })
    } else {
      addToast({ type: "error", title: "Không tạo được việc từ gợi ý AI." })
    }
  }

  const hasMessages = messages.length > 0
  const isAnyPending = messages.some((m) => m.loading)

  // Model name extracted from last successful response source (e.g. "ollama:qwen2.5-coder:3b")
  const activeModel = useMemo(() => {
    const last = [...messages].reverse().find((m) => m.response?.source)
    const src = last?.response?.source ?? ""
    if (src.startsWith("ollama:")) return src.replace("ollama:", "")
    if (src.startsWith("openai:")) return src.replace("openai:", "")
    return ""
  }, [messages])

  return (
    <div id="ai-copilot" className="space-y-4 scroll-mt-24 w-full min-w-0">
      {showContextBar ? <AiContextBar scopeHint={scopeHint} /> : null}

      <div className="bg-white rounded-2xl border border-slate-200/90 shadow-[0_4px_32px_-8px_rgba(15,23,42,.12),0_0_0_1px_rgba(15,23,42,.03)] flex flex-col overflow-hidden">
        {/* header */}
        <div className="flex items-center gap-2.5 px-4 sm:px-5 py-3.5 border-b border-slate-100 flex-shrink-0">
          <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-violet-500 to-blue-600 flex items-center justify-center shadow-md shadow-violet-500/20 shrink-0">
            <Sparkles className="w-4 h-4 text-white" />
          </div>
          <div className="flex-1 min-w-0">
            <h3 className="text-sm font-bold text-slate-900 tracking-tight leading-none flex items-center gap-1.5 flex-wrap">
              AI Copilot
              {useLLM && (
                <span className="text-[9px] font-bold bg-violet-100 text-violet-700 px-1.5 py-0.5 rounded-full">
                  Local LLM
                </span>
              )}
              {useLLM && activeModel && (
                <span className="text-[9px] font-normal text-slate-400 tracking-normal">
                  · {activeModel}
                </span>
              )}
            </h3>
            <p className="text-[11px] text-slate-500 mt-0.5 truncate">
              Phân tích rủi ro · Dự báo doanh thu · Phân tích AI
            </p>
          </div>
          {hasMessages && (
            <button
              type="button"
              onClick={() => { setMessages([]); setToasts([]) }}
              className="text-[11px] text-slate-400 hover:text-slate-600 transition-colors px-2 py-1 rounded-lg hover:bg-slate-100 flex-shrink-0"
            >
              Xóa lịch sử
            </button>
          )}
        </div>

        {/* toasts */}
        <InlineToast toasts={toasts} onDismiss={dismissToast} />

        {/* chat history */}
        <div
          ref={scrollRef}
          className={cn(
            "flex-1 overflow-y-auto px-4 sm:px-5 py-4 space-y-5 scroll-smooth",
            hasMessages ? "min-h-[240px] max-h-[560px]" : ""
          )}
        >
          {!hasMessages && (
            <div className="rounded-xl border border-dashed border-violet-200/70 bg-violet-50/30 px-4 py-5 text-center">
              <Bot className="w-8 h-8 text-violet-300 mx-auto mb-2" />
              <p className="text-sm text-slate-500">
                Đặt câu hỏi để AI phân tích rủi ro khách hàng, dự báo doanh thu
                và đề xuất hành động dựa trên dữ liệu thực tế.
              </p>
            </div>
          )}

          {messages.map((msg) => (
            <div key={msg.id} className="space-y-2">
              {/* user bubble */}
              <div className="flex items-start gap-2.5 justify-end">
                <div className="max-w-[80%] px-3.5 py-2.5 rounded-2xl rounded-tr-sm bg-violet-600 text-white text-sm leading-relaxed shadow-sm">
                  {msg.question}
                </div>
                <div className="w-7 h-7 rounded-xl bg-slate-100 flex items-center justify-center flex-shrink-0 mt-0.5">
                  <User className="w-3.5 h-3.5 text-slate-500" />
                </div>
              </div>

              {/* AI bubble */}
              <AiBubble
                msg={msg}
                topRiskName={top?.name}
                topRiskScore={top?.risk_score}
                topRiskOverdueBn={top ? top.overdue_debt / 1e9 : undefined}
                topRiskTotalBn={top ? top.total_debt / 1e9 : undefined}
                onCreateTask={handleTaskCreated}
                onCreateRecovery={handleRecovery}
                onExportCsv={handleExportCsv}
                onExportXlsx={handleExportXlsx}
                onFollowUp={handleSubmit}
                recoveryPending={recovery.isPending}
                exportPending={exportCsv.isPending}
                xlsxPending={exportXlsx.isPending}
              />
            </div>
          ))}
        </div>

        {/* input area */}
        <div className="px-4 sm:px-5 pb-4 pt-3 border-t border-slate-100 space-y-3 flex-shrink-0">
          <div className="flex flex-col sm:flex-row sm:items-stretch gap-2.5">
            <div className="relative flex-1 min-w-0">
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && !isAnyPending && handleSubmit()}
                disabled={isAnyPending}
                placeholder="Hỏi AI về rủi ro khách hàng hoặc dự báo doanh thu…"
                className="w-full pl-4 pr-12 py-3 text-sm bg-slate-50/90 border border-slate-200/90 rounded-xl focus:outline-none focus:bg-white focus:border-violet-400 focus:ring-4 focus:ring-violet-500/10 transition-all disabled:opacity-50 placeholder:text-slate-400"
              />
              <button
                type="button"
                onClick={() => handleSubmit()}
                disabled={isAnyPending || !input.trim()}
                className="absolute right-2 top-1/2 -translate-y-1/2 w-9 h-9 rounded-lg bg-gradient-to-br from-violet-500 to-blue-600 hover:shadow-lg hover:shadow-violet-500/25 flex items-center justify-center text-white transition-all disabled:opacity-40 disabled:cursor-not-allowed"
              >
                {isAnyPending ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Send className="w-4 h-4" />
                )}
              </button>
            </div>
            <button
              type="button"
              onClick={() => {
                const pick = roleSuggestedQuestions[Math.floor(Math.random() * roleSuggestedQuestions.length)]
                setInput(pick)
              }}
              className="flex items-center justify-center gap-2 px-4 py-3 text-sm font-semibold text-slate-700 bg-white hover:bg-slate-50 border border-slate-200/90 rounded-xl transition-colors flex-shrink-0 shadow-sm"
            >
              <Lightbulb className="w-4 h-4 text-amber-500" />
              <span className="hidden sm:inline">Gợi ý câu hỏi</span>
              <span className="sm:hidden">Gợi ý</span>
            </button>
          </div>

          {/* suggestion chips — role-aware */}
          <div className="flex gap-1.5 overflow-x-auto pb-0.5 scrollbar-none">
            {roleSuggestedQuestions.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => handleSubmit(q)}
                disabled={isAnyPending}
                className="shrink-0 px-2.5 py-1.5 text-[11px] font-medium text-slate-600 bg-slate-50 hover:bg-violet-50 hover:text-violet-800 border border-slate-200/80 hover:border-violet-200 rounded-full transition-colors disabled:opacity-40"
              >
                {q}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
