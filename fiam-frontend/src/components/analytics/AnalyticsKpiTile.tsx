import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

type IconColor = "violet" | "amber" | "rose" | "sky" | "emerald" | "blue" | "teal"

const iconColorMap: Record<IconColor, string> = {
  violet:  "bg-violet-100 text-violet-600",
  amber:   "bg-amber-100  text-amber-600",
  rose:    "bg-rose-100   text-rose-600",
  sky:     "bg-sky-100    text-sky-600",
  emerald: "bg-emerald-100 text-emerald-600",
  blue:    "bg-blue-100   text-blue-600",
  teal:    "bg-teal-100   text-teal-600",
}

type Props = {
  label: string
  value: string
  trend?: ReactNode
  trendTone?: "neutral" | "up-good" | "up-bad"
  footnote?: string | null
  icon?: React.ComponentType<{ className?: string }>
  iconColor?: IconColor
  /** "left" = icon circle bên trái, stack label/value/trend bên phải (dùng cho wide layout). */
  iconSide?: "right" | "left"
}

export function AnalyticsKpiTile({
  label,
  value,
  trend,
  trendTone = "neutral",
  footnote,
  icon: Icon,
  iconColor = "violet",
  iconSide = "right",
}: Props) {
  const trendCls =
    trendTone === "up-good"
      ? "text-emerald-600"
      : trendTone === "up-bad"
        ? "text-rose-600"
        : "text-gray-500"

  if (iconSide === "left" && Icon) {
    return (
      <div className="flex items-center gap-4 rounded-xl border border-gray-200 bg-white p-5 shadow-sm transition-shadow hover:shadow-md">
        <span className={cn("flex h-12 w-12 shrink-0 items-center justify-center rounded-xl", iconColorMap[iconColor])}>
          <Icon className="h-6 w-6" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-[10px] font-bold uppercase tracking-wide text-gray-500 leading-tight">{label}</p>
          <p className="mt-1.5 text-2xl font-bold tabular-nums text-gray-900 leading-none tracking-tight">{value}</p>
          {trend ? (
            <div className={cn("mt-1.5 text-xs font-medium leading-snug", typeof trend === "string" ? trendCls : undefined)}>
              {trend}
            </div>
          ) : null}
          {footnote ? <p className="mt-1 truncate text-[10px] leading-snug text-gray-500">{footnote}</p> : null}
        </div>
      </div>
    )
  }

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm transition-shadow hover:shadow-md">
      <div className="flex items-start justify-between gap-2">
        <p className="text-[10px] font-bold uppercase tracking-wide text-gray-500 leading-tight">{label}</p>
        {Icon && (
          <span className={cn("flex h-8 w-8 shrink-0 items-center justify-center rounded-full", iconColorMap[iconColor])}>
            <Icon className="h-4 w-4" />
          </span>
        )}
      </div>
      <p className="mt-2.5 text-2xl font-bold tabular-nums text-gray-900 leading-none tracking-tight">{value}</p>
      {trend ? (
        <div className={cn("mt-2 text-xs font-medium leading-snug", typeof trend === "string" ? trendCls : undefined)}>
          {trend}
        </div>
      ) : null}
      {footnote ? <p className="mt-1.5 truncate text-[10px] leading-snug text-gray-500">{footnote}</p> : null}
    </div>
  )
}
