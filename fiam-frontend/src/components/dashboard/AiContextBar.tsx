import { Sparkles } from "lucide-react"
import { useMartMeta } from "@/hooks/useDashboard"
import { cn } from "@/lib/utils"

type AiContextBarProps = {
  /** Ví dụ: "mart tháng 12/2025" hoặc "năm tài chính 2026" */
  scopeHint?: string
  className?: string
}

/**
 * Thanh ngữ cảnh AI / mới: thời điểm “suy luận” + nguồn mart — giảm cảm giác static.
 */
export default function AiContextBar({ scopeHint, className }: AiContextBarProps) {
  const { data: mart, isPending } = useMartMeta()

  const generatedAt = (() => {
    if (mart?.server_time_iso) {
      const d = new Date(mart.server_time_iso)
      if (!Number.isNaN(d.getTime())) return d
    }
    return new Date()
  })()

  const timeLabel = generatedAt.toLocaleTimeString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
  })

  return (
    <div
      className={cn(
        "flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 rounded-lg border border-violet-200/80 bg-gradient-to-r from-violet-50/90 via-white to-sky-50/60 px-3 py-2.5 text-xs",
        className
      )}
    >
      <div className="flex items-start gap-2 min-w-0">
        <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-gradient-to-br from-violet-600 to-blue-600 text-white shadow-sm">
          <Sparkles className="h-3.5 w-3.5" />
        </div>
        <div className="min-w-0">
          <p className="font-semibold text-violet-950 leading-snug">
            AI phân tích lúc {timeLabel}
            {scopeHint ? (
              <span className="font-normal text-violet-800/90"> — {scopeHint}</span>
            ) : null}
          </p>
          <p className="text-[11px] text-slate-600 mt-0.5 leading-relaxed">
            {isPending
              ? "Đang lấy thông tin mart…"
              : "Dữ liệu đồng bộ theo API hiện tại của workspace công ty."}
          </p>
        </div>
      </div>
      {mart?.status ? (
        <span className="shrink-0 inline-flex items-center rounded-full border border-slate-200 bg-white/90 px-2 py-0.5 text-[10px] font-medium text-slate-600">
          {mart.status}
        </span>
      ) : null}
    </div>
  )
}
