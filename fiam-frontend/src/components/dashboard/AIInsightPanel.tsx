import { Sparkles, Check, Loader2, Mail, UserPlus, ExternalLink, ClipboardList } from "lucide-react"
import { Link } from "react-router-dom"
import { useAIInsight, useCreateCustomTask, useCreateRecoveryTasks } from "@/hooks/useDashboard"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import AiContextBar from "@/components/dashboard/AiContextBar"
import { useState } from "react"

const severityColors: Record<string, string> = {
  Cao: "bg-rose-100 text-rose-700",
  "Trung bình": "bg-amber-100 text-amber-700",
  Thấp: "bg-emerald-100 text-emerald-700",
}

type Props = {
  /** embedded: Intelligence panel — engine: trang Gợi ý thu hồi đầy đủ */
  variant?: "card" | "embedded" | "engine"
}

export default function AIInsightPanel({ variant = "card" }: Props) {
  const { data: insight, isLoading, isPending, isError } = useAIInsight()
  const createTask = useCreateCustomTask()
  const recovery = useCreateRecoveryTasks()
  const [note, setNote] = useState<string | null>(null)

  const isEmb = variant === "embedded"
  const isEngine = variant === "engine"

  if (isLoading || isPending) {
    const wrap = isEmb
      ? "py-6"
      : "bg-gradient-to-br from-violet-50 via-blue-50 to-blue-50 rounded-xl border border-blue-100 p-5"
    return (
      <div className={wrap}>
        <div className="flex items-center justify-center py-4">
          <Loader2 className="w-5 h-5 text-violet-600 animate-spin" />
          <span className="ml-2 text-sm text-gray-500">AI đang phân tích...</span>
        </div>
      </div>
    )
  }

  if (isError || !insight) {
    const wrap = isEmb
      ? "rounded-lg border border-dashed border-gray-200 bg-gray-50/50 p-4"
      : "bg-gradient-to-br from-violet-50 via-blue-50 to-blue-50 rounded-xl border border-blue-100 p-5"
    return (
      <div className={wrap}>
        <div className="flex items-center gap-2 mb-2">
          <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-violet-500 to-blue-600 flex items-center justify-center">
            <Sparkles className="w-4 h-4 text-white" />
          </div>
          <h3 className="text-sm font-semibold text-gray-900">AI Insight</h3>
        </div>
        <p className="text-sm text-rose-500">Không thể tải phân tích AI</p>
      </div>
    )
  }

  const outer = isEmb
    ? "rounded-lg border border-violet-100/80 bg-gradient-to-b from-violet-50/40 to-transparent p-4"
    : isEngine
      ? "rounded-xl border border-violet-200 bg-white shadow-sm overflow-hidden"
      : "bg-gradient-to-br from-violet-50 via-blue-50 to-blue-50 rounded-xl border border-blue-100 p-5"

  const detection = insight.detection_bullets ?? []
  const assessment = insight.assessment_bullets ?? []

  const engineActions = (
    <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-100 mt-4">
      <Button
        type="button"
        size="sm"
        className="text-xs"
        disabled={createTask.isPending}
        onClick={() => {
          setNote(null)
          createTask.mutate(
            {
              title: `Thu hồi — ${insight.title}`,
              priority: insight.severity === "Cao" ? "Cao" : "Trung bình",
              reason: insight.root_cause || insight.title,
              icon: "alert-circle",
            },
            {
              onSuccess: () => setNote("Đã tạo việc trên server — mở Danh sách việc."),
              onError: () => setNote("Không tạo được việc."),
            }
          )
        }}
      >
        <ClipboardList className="w-3.5 h-3.5 mr-1" />
        Tạo task
      </Button>
      <Button
        type="button"
        size="sm"
        variant="outline"
        className="text-xs"
        disabled={recovery.isPending}
        onClick={() => {
          setNote(null)
          recovery.mutate(3, {
            onSuccess: (d) =>
              setNote(`Đã batch ${d.count} việc thu hồi từ top risk — xem Việc cần làm.`),
            onError: () => setNote("Batch thất bại."),
          })
        }}
      >
        <UserPlus className="w-3.5 h-3.5 mr-1" />
        Giao kế toán (batch)
      </Button>
      <Button
        type="button"
        size="sm"
        variant="outline"
        className="text-xs"
        onClick={() => {
          window.location.href = `mailto:?subject=${encodeURIComponent(`[FIAM] Thu hồi — ${insight.title}`)}&body=${encodeURIComponent(
            (insight.suggestions || []).join("\n• ")
          )}`
          setNote("Đã mở email — điền người nhận.")
        }}
      >
        <Mail className="w-3.5 h-3.5 mr-1" />
        Gửi email
      </Button>
      <Link to="/admin/risk-customers">
        <Button type="button" size="sm" variant="secondary" className="text-xs">
          <ExternalLink className="w-3.5 h-3.5 mr-1" />
          Xem khách hàng
        </Button>
      </Link>
      <Link to="/admin/ai/copilot">
        <Button type="button" size="sm" variant="ghost" className="text-xs text-violet-800">
          Copilot →
        </Button>
      </Link>
    </div>
  )

  if (isEngine) {
    return (
      <div className="space-y-3">
        <AiContextBar scopeHint="AI Insight Engine · gợi ý thu hồi" />
        <div className={outer}>
          <div className="px-5 py-4 border-b border-slate-100 bg-gradient-to-r from-violet-50/80 to-white flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <div className="w-9 h-9 rounded-lg bg-gradient-to-br from-violet-500 to-blue-600 flex items-center justify-center shadow-sm">
                <Sparkles className="w-4 h-4 text-white" />
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase tracking-wide text-violet-800">
                  AI Insight Engine
                </p>
                <h3 className="text-lg font-bold text-slate-900 leading-tight">{insight.title}</h3>
              </div>
            </div>
            <span
              className={cn(
                "text-[10px] font-semibold px-2 py-1 rounded-full",
                severityColors[insight.severity] ?? severityColors.Thấp
              )}
            >
              Mức độ: {insight.severity}
            </span>
          </div>

          <div className="p-5 space-y-5">
            {note ? (
              <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-100 rounded-lg px-3 py-2">
                {note}
              </p>
            ) : null}

            {detection.length > 0 ? (
              <section>
                <p className="text-[10px] font-bold uppercase text-rose-800 tracking-wide mb-2">
                  AI phát hiện
                </p>
                <ul className="space-y-1.5">
                  {detection.map((line) => (
                    <li
                      key={line}
                      className="flex gap-2 text-sm text-slate-800 leading-relaxed"
                    >
                      <span className="text-rose-500 font-bold shrink-0">•</span>
                      <span>{line}</span>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            {insight.main_message_html ? (
              <div
                className="text-sm text-gray-800 leading-relaxed border-l-4 border-violet-200 pl-3"
                dangerouslySetInnerHTML={{ __html: insight.main_message_html }}
              />
            ) : insight.main_message ? (
              <p className="text-sm text-gray-800 border-l-4 border-violet-200 pl-3 leading-relaxed">
                {insight.main_message}
              </p>
            ) : null}

            {assessment.length > 0 || insight.root_cause ? (
              <section>
                <p className="text-[10px] font-bold uppercase text-slate-700 tracking-wide mb-2">
                  AI đánh giá
                </p>
                {insight.root_cause ? (
                  <p className="text-sm text-slate-700 leading-relaxed mb-2">{insight.root_cause}</p>
                ) : null}
                <ul className="space-y-1.5">
                  {assessment.map((line) => (
                    <li key={line} className="flex gap-2 text-sm text-slate-700">
                      <span className="text-indigo-500 font-bold shrink-0">→</span>
                      <span>{line}</span>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            {insight.suggestions && insight.suggestions.length > 0 ? (
              <section>
                <p className="text-[10px] font-bold uppercase text-emerald-800 tracking-wide mb-2">
                  AI đề xuất hành động
                </p>
                <ul className="space-y-2">
                  {insight.suggestions.map((tip, idx) => (
                    <li key={idx} className="flex items-start gap-2">
                      <div className="w-5 h-5 rounded-full bg-emerald-100 flex items-center justify-center flex-shrink-0 mt-0.5">
                        <Check className="w-3 h-3 text-emerald-600" strokeWidth={3} />
                      </div>
                      <span className="text-sm text-slate-800 leading-relaxed">{tip}</span>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            {engineActions}
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className={outer}>
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <div className="w-7 h-7 rounded-lg bg-gradient-to-br from-violet-500 to-blue-600 flex items-center justify-center">
            <Sparkles className="w-4 h-4 text-white" />
          </div>
          <h3 className="text-sm font-semibold text-gray-900">AI Insight</h3>
        </div>
        <span
          className={cn(
            "text-[10px] font-medium px-2 py-0.5 rounded-full",
            severityColors[insight.severity] ?? severityColors.Thấp
          )}
        >
          {insight.severity}
        </span>
      </div>

      {insight.title && (
        <p className="text-xs font-semibold text-violet-700 uppercase tracking-wide mb-1.5">
          {insight.title}
        </p>
      )}

      {insight.main_message_html ? (
        <p
          className="text-sm text-gray-700 mb-2"
          dangerouslySetInnerHTML={{ __html: insight.main_message_html }}
        />
      ) : insight.main_message ? (
        <p className="text-sm text-gray-700 mb-2">{insight.main_message}</p>
      ) : null}

      {insight.root_cause && (
        <p className="text-xs text-gray-600 mb-4">
          <span className="font-medium">Nguyên nhân chính:</span> {insight.root_cause}
        </p>
      )}

      {insight.suggestions && insight.suggestions.length > 0 && (
        <div className="mb-4">
          <p className="text-xs font-semibold text-gray-700 mb-2">Gợi ý AI:</p>
          <ul className="space-y-1.5">
            {insight.suggestions.map((tip, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <div className="w-4 h-4 rounded-full bg-emerald-100 flex items-center justify-center flex-shrink-0 mt-0.5">
                  <Check className="w-2.5 h-2.5 text-emerald-600" strokeWidth={3} />
                </div>
                <span className="text-xs text-gray-700">{tip}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {isEmb ? (
        <p className="text-[10px] text-gray-400 mt-2">
          Cần Copilot hoặc báo cáo chi tiết — dùng khối AI Copilot phía dưới.
        </p>
      ) : (
        <Link to="/admin/actions/suggestions">
          <button
            type="button"
            className="w-full py-2 text-sm font-medium text-white bg-gradient-to-r from-violet-500 to-blue-600 rounded-lg hover:shadow-md transition-shadow"
          >
            Mở AI Insight Engine →
          </button>
        </Link>
      )}
    </div>
  )
}
