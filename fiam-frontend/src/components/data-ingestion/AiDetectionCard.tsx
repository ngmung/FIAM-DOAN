import { Sparkles } from "lucide-react"
import { cn } from "@/lib/utils"

export type AiInsightSuggestion = { tone: "ok" | "warn"; text: string }

export type AiInsight = {
  label: string
  confidence: number
  bullets: string[]
  suggestions: AiInsightSuggestion[]
}

type Props = { insight: AiInsight | null }

export function AiDetectionCard({ insight }: Props) {
  if (!insight) {
    return (
      <div className="rounded-xl border border-dashed border-violet-200 bg-violet-50/30 p-5 text-center text-sm text-violet-400">
        Chọn tệp để AI nhận diện loại dữ liệu.
      </div>
    )
  }

  return (
    <div className="rounded-xl border border-violet-200/80 bg-gradient-to-b from-violet-50/80 to-white p-4 space-y-3 shadow-sm">
      <div className="flex items-center gap-2">
        <Sparkles className="h-4 w-4 text-amber-500 shrink-0" />
        <h3 className="text-xs font-bold uppercase tracking-wide text-violet-800">AI nhận diện</h3>
      </div>
      <p className="text-[10px] text-violet-700/90 leading-snug">
        Phân tích nhanh trên máy bạn — gợi ý định dạng, không thay thế xác thực kế toán.
      </p>
      <div className="rounded-lg border border-white/60 bg-white/90 px-3 py-2.5 shadow-sm">
        <p className="text-xs text-gray-600">
          Loại nhận diện:
          <span className="block mt-0.5 text-sm font-bold text-emerald-800">✔ {insight.label}</span>
        </p>
        <p className="mt-2 text-xs text-gray-600">
          Độ tin cậy: <span className="font-bold text-violet-800 tabular-nums">{insight.confidence}%</span>
        </p>
        <ul className="mt-3 space-y-1 border-t border-gray-100 pt-3">
          <li className="text-[11px] font-semibold uppercase tracking-wide text-gray-500">Phát hiện</li>
          {insight.bullets.map((line, i) => (
            <li key={i} className="flex gap-1.5 text-xs text-gray-700">
              <span className="text-violet-500 shrink-0">·</span>
              <span>{line}</span>
            </li>
          ))}
        </ul>
      </div>
      <div className="rounded-lg border border-amber-100/90 bg-amber-50/70 px-3 py-3">
        <p className="text-[11px] font-bold uppercase tracking-wide text-amber-900/90 flex items-center gap-1.5">
          <Sparkles className="h-3.5 w-3.5 text-amber-600" />
          AI đề xuất
        </p>
        <ul className="mt-2 space-y-2">
          {insight.suggestions.map((s, i) => (
            <li key={i} className="flex gap-2 text-xs leading-snug">
              <span className="shrink-0 font-semibold">{s.tone === "ok" ? "✔" : "⚠"}</span>
              <span className={cn(s.tone === "warn" && "text-amber-900/95")}>{s.text}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
