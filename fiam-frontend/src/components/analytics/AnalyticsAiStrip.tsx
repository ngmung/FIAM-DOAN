import type { ReactNode } from "react"
import { Link } from "react-router-dom"
import { Sparkles } from "lucide-react"
import { Button } from "@/components/ui/button"

type Props = {
  children: ReactNode
  actionLabel?: string
  actionTo?: string
  onActionClick?: () => void
  variant?: "strip" | "panel"
  bullets?: string[]
}

export function AnalyticsAiStrip({
  children,
  actionLabel,
  actionTo,
  onActionClick,
  variant = "strip",
  bullets,
}: Props) {
  if (variant === "panel") {
    return (
      <div className="flex h-full flex-col rounded-xl border border-emerald-100 bg-gradient-to-b from-emerald-50/80 to-white p-5 shadow-sm">
        <div className="mb-3 flex items-center gap-2">
          <div className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-emerald-100 text-emerald-700">
            <Sparkles className="size-3.5" />
          </div>
          <p className="text-[10px] font-bold uppercase tracking-wide text-emerald-800">AI Insight</p>
        </div>
        <p className="flex-1 text-sm leading-relaxed text-emerald-950/90">{children}</p>
        {bullets && bullets.length > 0 && (
          <ul className="mt-3 space-y-1.5">
            {bullets.map((b, i) => (
              <li key={i} className="flex items-start gap-2 text-xs text-gray-700">
                <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />
                {b}
              </li>
            ))}
          </ul>
        )}
        {actionLabel && actionTo ? (
          <Button
            asChild
            size="sm"
            className="mt-4 w-full bg-emerald-600 text-xs text-white hover:bg-emerald-700"
          >
            <Link to={actionTo}>{actionLabel}</Link>
          </Button>
        ) : actionLabel && onActionClick ? (
          <Button
            type="button"
            size="sm"
            className="mt-4 w-full bg-emerald-600 text-xs text-white hover:bg-emerald-700"
            onClick={onActionClick}
          >
            {actionLabel}
          </Button>
        ) : null}
      </div>
    )
  }

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-emerald-100 bg-emerald-50/70 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex min-w-0 gap-3">
        <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-emerald-100 text-emerald-700">
          <Sparkles className="size-4" />
        </div>
        <div className="min-w-0">
          <p className="text-[10px] font-bold uppercase tracking-wide text-emerald-800">
            AI insight
          </p>
          <p className="mt-1 text-sm leading-relaxed text-emerald-950/90">{children}</p>
        </div>
      </div>
      {actionLabel && actionTo ? (
        <Button
          asChild
          variant="outline"
          size="sm"
          className="shrink-0 border-emerald-200 bg-white text-emerald-900 hover:bg-emerald-50"
        >
          <Link to={actionTo}>{actionLabel}</Link>
        </Button>
      ) : actionLabel && onActionClick ? (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="shrink-0 border-emerald-200 bg-white text-emerald-900 hover:bg-emerald-50"
          onClick={onActionClick}
        >
          {actionLabel}
        </Button>
      ) : null}
    </div>
  )
}
