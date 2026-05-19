import {
  Loader2,
  Database,
  ShieldAlert,
  Brain,
  Settings2,
  ChevronDown,
  Clock,
} from "lucide-react"
import { useMemo, useState } from "react"
import { useActivityTimeline } from "@/hooks/useDashboard"
import type { TimelineEvent } from "@/types/dashboard"
import { cn } from "@/lib/utils"

type FilterKey = "all" | "ai" | "alert" | "pipeline" | "system"

const filterMeta: Record<FilterKey, { label: string; match: (ev: TimelineEvent) => boolean }> = {
  all: { label: "Tất cả", match: () => true },
  ai: { label: "AI phân tích", match: (ev) => ev.id === "risk-scan" },
  alert: { label: "Cảnh báo", match: (ev) => ev.kind === "risk" && ev.id !== "risk-scan" },
  pipeline: { label: "Pipeline", match: (ev) => ev.kind === "sync" },
  system: { label: "Hệ thống", match: (ev) => ev.id === "data-scope" },
}

function timeLabel(iso: string) {
  return iso?.slice(11, 16) ?? "—"
}

function relativeShort(rel: string | undefined, iso: string) {
  if (rel) return rel
  const d = new Date(iso)
  if (isNaN(d.getTime())) return ""
  const diff = (Date.now() - d.getTime()) / 1000
  if (diff < 60) return "vừa xong"
  if (diff < 3600) return `${Math.round(diff / 60)} phút`
  if (diff < 86400) return `${Math.round(diff / 3600)} giờ`
  return `${Math.round(diff / 86400)} ngày`
}

type EventVisual = {
  icon: React.ComponentType<{ className?: string }>
  dotBg: string
  tagBg: string
  tagText: string
  tag: string
}

function kindVisual(ev: TimelineEvent): EventVisual {
  if (ev.id === "risk-scan") {
    return {
      icon: Brain,
      dotBg: "bg-gradient-to-br from-violet-500 to-indigo-600",
      tagBg: "bg-violet-100",
      tagText: "text-violet-800",
      tag: "AI INSIGHT",
    }
  }
  if (ev.kind === "sync") {
    return {
      icon: Database,
      dotBg: "bg-gradient-to-br from-emerald-500 to-teal-500",
      tagBg: "bg-emerald-100",
      tagText: "text-emerald-800",
      tag: "PIPELINE",
    }
  }
  if (ev.kind === "risk") {
    return {
      icon: ShieldAlert,
      dotBg: "bg-gradient-to-br from-rose-500 to-orange-500",
      tagBg: "bg-rose-100",
      tagText: "text-rose-800",
      tag: "CẢNH BÁO",
    }
  }
  if (ev.id === "data-scope") {
    return {
      icon: Settings2,
      dotBg: "bg-gradient-to-br from-slate-500 to-slate-600",
      tagBg: "bg-slate-100",
      tagText: "text-slate-700",
      tag: "HỆ THỐNG",
    }
  }
  return {
    icon: Brain,
    dotBg: "bg-gradient-to-br from-sky-500 to-indigo-500",
    tagBg: "bg-sky-100",
    tagText: "text-sky-800",
    tag: "AI",
  }
}

export default function ActivityTimelineCard({ limit = 12 }: { limit?: number }) {
  const { data, isPending, isError, error } = useActivityTimeline(limit)
  const [filter, setFilter] = useState<FilterKey>("all")
  const [dropdownOpen, setDropdownOpen] = useState(false)

  const filtered = useMemo(() => {
    if (!data) return []
    return data.filter(filterMeta[filter].match)
  }, [data, filter])

  if (isPending) {
    return (
      <div className="flex items-center justify-center gap-2 rounded-2xl border border-gray-100 bg-white p-8 text-sm text-gray-500 shadow-sm">
        <Loader2 className="h-5 w-5 animate-spin text-violet-600" />
        Đang tải timeline…
      </div>
    )
  }

  if (isError || !data) {
    return (
      <div className="rounded-2xl border border-rose-200 bg-rose-50/80 p-4 text-sm text-rose-800">
        {error instanceof Error ? error.message : "Không tải được hoạt động."}
      </div>
    )
  }

  return (
    <div className="flex flex-col overflow-hidden rounded-2xl border border-gray-100 bg-white shadow-sm">
      {/* Header */}
      <div className="flex items-center justify-between gap-3 border-b border-gray-100 px-4 py-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-slate-700 to-slate-900 shadow-sm">
            <Clock className="h-4 w-4 text-white" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-gray-900">Event intelligence timeline</h3>
            <p className="text-[11px] text-gray-400">Dòng sự kiện theo dữ liệu cập nhật gần nhất</p>
          </div>
        </div>

        {/* Filter dropdown */}
        <div className="relative shrink-0">
          <button
            type="button"
            onClick={() => setDropdownOpen((v) => !v)}
            className="inline-flex items-center gap-1 rounded-lg border border-gray-200 bg-white px-2.5 py-1.5 text-xs font-semibold text-gray-700 shadow-sm transition-colors hover:bg-gray-50"
          >
            {filterMeta[filter].label}
            <ChevronDown className={cn("h-3 w-3 transition-transform", dropdownOpen && "rotate-180")} />
          </button>
          {dropdownOpen && (
            <div className="absolute right-0 top-full z-10 mt-1 min-w-[130px] overflow-hidden rounded-xl border border-gray-100 bg-white shadow-lg">
              {(Object.keys(filterMeta) as FilterKey[]).map((k) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => { setFilter(k); setDropdownOpen(false) }}
                  className={cn(
                    "block w-full px-3 py-2 text-left text-xs font-medium transition-colors hover:bg-gray-50",
                    filter === k ? "bg-violet-50 font-bold text-violet-800" : "text-gray-700"
                  )}
                >
                  {filterMeta[k].label}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Timeline */}
      {filtered.length === 0 ? (
        <div className="p-6 text-center text-sm text-gray-400">
          Không có sự kiện nào.
        </div>
      ) : (
        <div className="overflow-y-auto px-4 py-3" style={{ maxHeight: 460 }}>
          <ul className="relative space-y-0">
            {/* Vertical line */}
            <div className="absolute bottom-2 left-[15px] top-2 w-px bg-gradient-to-b from-slate-200 via-slate-200/60 to-transparent" />

            {filtered.map((ev) => {
              const vis = kindVisual(ev)
              const Icon = vis.icon
              const rel = relativeShort(ev.relative, ev.at)

              return (
                <li key={ev.id} className="group relative flex gap-3 pb-3.5 last:pb-0">
                  {/* Dot */}
                  <div
                    className={cn(
                      "relative z-[1] flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white shadow-sm",
                      vis.dotBg
                    )}
                  >
                    <Icon className="h-3.5 w-3.5" />
                  </div>

                  {/* Content */}
                  <div className="min-w-0 flex-1 pt-0.5">
                    {/* Time + tag */}
                    <div className="mb-1 flex flex-wrap items-center gap-1.5">
                      <span className="font-mono text-[11px] font-bold text-slate-700">
                        {timeLabel(ev.at)}
                      </span>
                      <span
                        className={cn(
                          "rounded-full px-2 py-0.5 text-[10px] font-black uppercase tracking-wide",
                          vis.tagBg,
                          vis.tagText
                        )}
                      >
                        {vis.tag}
                      </span>
                      {rel && (
                        <span className="text-[10px] text-gray-400">{rel}</span>
                      )}
                    </div>

                    {/* Title */}
                    <p className="text-sm font-semibold leading-snug text-gray-900">{ev.title}</p>

                    {/* Detail */}
                    {ev.detail && (
                      <p className="mt-0.5 text-[11px] leading-relaxed text-gray-500 line-clamp-2">
                        {ev.detail}
                      </p>
                    )}

                  </div>
                </li>
              )
            })}
          </ul>
        </div>
      )}
    </div>
  )
}
