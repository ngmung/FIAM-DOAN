import { cn } from "@/lib/utils"

export type FeedLine = {
  time: string
  msg: string
  tone: "ok" | "run" | "wait" | "err"
}

type Props = {
  lines: FeedLine[]
  maxHeight?: number
  autoRefreshLabel?: string
}

export function ProcessingFeed({ lines, maxHeight = 260, autoRefreshLabel }: Props) {
  return (
    <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
      <div className="flex items-center justify-between border-b border-gray-100 px-4 py-3">
        <span className="text-xs font-bold uppercase tracking-wide text-gray-600">Nhật ký xử lý</span>
        {autoRefreshLabel && <span className="text-[10px] text-gray-400">{autoRefreshLabel}</span>}
      </div>
      <ul className="divide-y divide-gray-100 overflow-y-auto" style={{ maxHeight }}>
        {lines.length === 0 ? (
          <li className="px-4 py-6 text-center text-sm text-gray-400">Chưa có nhật ký.</li>
        ) : (
          lines.map((line, i) => (
            <li key={i} className="flex items-start gap-3 px-4 py-2.5">
              <span className="w-12 shrink-0 tabular-nums text-xs text-gray-500">{line.time}</span>
              <span className={cn(
                "mt-1.5 h-2 w-2 shrink-0 rounded-full",
                line.tone === "ok" && "bg-emerald-500",
                line.tone === "run" && "bg-blue-500",
                line.tone === "wait" && "bg-gray-300",
                line.tone === "err" && "bg-red-500",
              )} />
              <span className="flex-1 text-sm leading-snug text-gray-800">{line.msg}</span>
            </li>
          ))
        )}
      </ul>
    </div>
  )
}
