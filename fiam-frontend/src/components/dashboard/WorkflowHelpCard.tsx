import { MapPin, ChevronRight, Zap } from "lucide-react"
import { Link } from "react-router-dom"
import { Button } from "@/components/ui/button"
import type { CopilotResponse } from "@/types/dashboard"

type WorkflowHelpCardProps = {
  response: CopilotResponse
  onFollowUp: (q: string) => void
}

export default function WorkflowHelpCard({ response, onFollowUp }: WorkflowHelpCardProps) {
  const title = response.title ?? "Hướng dẫn sử dụng"
  const description = response.description ?? ""
  const steps = response.steps ?? []
  const actions = response.actions ?? []
  const relatedQuestions = response.related_questions ?? response.suggested_questions ?? []

  return (
    <div className="rounded-2xl rounded-tl-sm bg-gradient-to-br from-violet-50/90 via-white to-sky-50/40 border border-violet-100/80 p-4 shadow-sm space-y-3 shadow-[inset_0_1px_0_0_rgba(255,255,255,.7)]">
      {/* Header */}
      <div className="flex items-center gap-2 border-b border-violet-100/80 pb-2.5">
        <MapPin className="w-4 h-4 text-violet-500 flex-shrink-0" />
        <div>
          <p className="text-sm font-bold text-gray-900 leading-snug">{title}</p>
          {description && (
            <p className="text-[11px] text-slate-500 mt-0.5 leading-snug">{description}</p>
          )}
        </div>
      </div>

      {/* Steps */}
      {steps.length > 0 && (
        <div className="rounded-lg border border-white/80 bg-white/70 p-3 shadow-sm space-y-1.5">
          <p className="text-[11px] font-bold uppercase tracking-[0.06em] text-violet-800 mb-2">
            Các bước thực hiện
          </p>
          <ol className="space-y-2">
            {steps.map((step, i) => (
              <li key={i} className="flex items-start gap-2 text-xs text-gray-700">
                <span className="flex-shrink-0 w-4 h-4 rounded-full bg-violet-100 text-violet-700 text-[10px] font-bold flex items-center justify-center mt-0.5">
                  {i + 1}
                </span>
                <span className="leading-relaxed">{step}</span>
              </li>
            ))}
          </ol>
        </div>
      )}

      {/* Action buttons */}
      {actions.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-[10px] font-semibold text-slate-500 flex items-center gap-1">
            <ChevronRight className="w-3 h-3 text-violet-400" />
            Điều hướng nhanh
          </p>
          <div className="flex flex-wrap gap-2">
            {actions.map((action, i) => (
              <Link key={i} to={action.route}>
                <Button
                  type="button"
                  size="xs"
                  variant={i === 0 ? "default" : "outline"}
                  className="text-[11px] normal-case tracking-normal font-medium border-violet-200"
                >
                  {action.label}
                </Button>
              </Link>
            ))}
          </div>
        </div>
      )}

      {/* Related question chips */}
      {relatedQuestions.length > 0 && (
        <div className="pt-1">
          <p className="text-[10px] font-semibold text-slate-500 mb-1.5 flex items-center gap-1">
            <Zap className="w-3 h-3 text-amber-400" />
            Câu hỏi liên quan
          </p>
          <div className="flex flex-wrap gap-1.5">
            {relatedQuestions.map((q, i) => (
              <button
                key={i}
                type="button"
                onClick={() => onFollowUp(q)}
                className="px-2.5 py-1 text-[11px] font-medium text-violet-700 bg-violet-50 hover:bg-violet-100 border border-violet-200 rounded-full transition-colors"
              >
                {q}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
