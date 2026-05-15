import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react"
import { Link } from "react-router-dom"
import {
  AlertTriangle,
  BarChart3,
  Calendar,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  CreditCard,
  Filter,
  Loader2,
  Mail,
  MoreHorizontal,
  Phone,
  Target,
  Users,
} from "lucide-react"
import type { LucideIcon } from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { useReminderCalendar, useRiskCustomers, useTasks } from "@/hooks/useDashboard"
import { normalizeCustomerKey } from "@/components/dashboard/taskUtils"
import type { ReminderCalendarEvent, RiskCustomerMartRow, TaskItem } from "@/types/dashboard"

// ── Constants ─────────────────────────────────────────────────────────────────
const DAY_START = 7
const DAY_END = 20
const HOURS = DAY_END - DAY_START

// UI-only display slots. These only affect the visual calendar layout.
// They do NOT change backend due_date / starts_at / ends_at values.
const DISPLAY_HOURS = [9, 10, 11, 13, 14, 15, 16, 17] as const

// ── Date utilities ─────────────────────────────────────────────────────────────
function toISODate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

function mondayOf(d: Date): Date {
  const x = new Date(d)
  x.setDate(x.getDate() + (x.getDay() === 0 ? -6 : 1 - x.getDay()))
  x.setHours(0, 0, 0, 0)
  return x
}

function addDays(d: Date, n: number): Date {
  const x = new Date(d)
  x.setDate(x.getDate() + n)
  return x
}

function parseSafeDate(raw: string | null | undefined): { date: Date | null; hasTime: boolean } {
  if (!raw) return { date: null, hasTime: false }
  const isDateOnly = /^\d{4}-\d{2}-\d{2}$/.test(raw)
  const parsed = isDateOnly ? new Date(raw + "T12:00:00") : new Date(raw)
  if (isNaN(parsed.getTime())) return { date: null, hasTime: false }
  return {
    date: parsed,
    hasTime: !isDateOnly && !(parsed.getHours() === 0 && parsed.getMinutes() === 0),
  }
}

function formatHour(hour: number): string {
  return `${String(hour).padStart(2, "0")}:00`
}

function displayTimeRange(hour: number): string {
  return `${formatHour(hour)} → ${String(hour).padStart(2, "0")}:45`
}

// ── Kind / status helpers ──────────────────────────────────────────────────────
function kindLabel(kind: string, ev?: ReminderCalendarEvent): string {
  const k = (kind || "").toLowerCase()
  if (k === "call") return "Gọi điện"
  if (k === "email") return "Email"
  if (k === "payment_meeting") return "Hẹn thanh toán"
  if (k === "commitment") return "Cam kết"
  if (k === "escalate") return "Escalate"
  if (k === "meeting") return "Họp"
  if (k === "other" && ev?.customer_name?.trim()) return "Thu hồi"
  return "Khác"
}

function kindIcon(kind: string): LucideIcon {
  const k = (kind || "").toLowerCase()
  if (k === "call") return Phone
  if (k === "email") return Mail
  if (k === "payment_meeting") return CreditCard
  if (k === "commitment") return CheckCircle2
  if (k === "escalate") return AlertTriangle
  if (k === "meeting") return Users
  return Target
}

type StatusBucket = "open" | "in_progress" | "commitment" | "done"

function statusBucketOf(status: string | null | undefined): StatusBucket {
  const s = (status || "").toLowerCase()
  if (s.includes("hoàn")) return "done"
  if (s.includes("cam kết")) return "commitment"
  if (s.includes("đang") || s.includes("đã giao") || s.includes("chờ phản")) return "in_progress"
  return "open"
}

function isWaiting(status: string | null | undefined): boolean {
  const s = (status || "").toLowerCase()
  return s.includes("chờ phản hồi") || s.includes("đang liên hệ") || s.includes("đã gửi email")
}

function urgencyScore(ev: ReminderCalendarEvent): number {
  const ov = ev.overdue_days ?? 0
  const st = statusBucketOf(ev.status)
  return (
    (ov > 0 ? 100 + Math.min(30, ov) : 0) +
    (st === "open" ? 25 : st === "in_progress" ? 10 : st === "commitment" ? 5 : 0)
  )
}

function urgencySort(a: ReminderCalendarEvent, b: ReminderCalendarEvent): number {
  const d = urgencyScore(b) - urgencyScore(a)
  return d !== 0 ? d : (a.starts_at ?? "").localeCompare(b.starts_at ?? "")
}

// ── Event card colors ──────────────────────────────────────────────────────────
type EventColor = { bg: string; border: string; title: string; meta: string; ring: string }

function eventColors(ev: ReminderCalendarEvent): EventColor {
  if ((ev.overdue_days ?? 0) > 0) {
    return {
      bg: "bg-rose-50",
      border: "border-l-rose-500",
      title: "text-rose-950",
      meta: "text-rose-600",
      ring: "ring-rose-100",
    }
  }
  if (statusBucketOf(ev.status) === "done") {
    return {
      bg: "bg-slate-50",
      border: "border-l-slate-300",
      title: "text-slate-500",
      meta: "text-slate-400",
      ring: "ring-slate-100",
    }
  }

  const k = (ev.kind || "").toLowerCase()
  if (k === "call") {
    return { bg: "bg-emerald-50", border: "border-l-emerald-500", title: "text-emerald-950", meta: "text-emerald-600", ring: "ring-emerald-100" }
  }
  if (k === "email") {
    return { bg: "bg-blue-50", border: "border-l-blue-500", title: "text-blue-950", meta: "text-blue-600", ring: "ring-blue-100" }
  }
  if (k === "payment_meeting") {
    return { bg: "bg-amber-50", border: "border-l-amber-500", title: "text-amber-950", meta: "text-amber-600", ring: "ring-amber-100" }
  }
  if (k === "commitment") {
    return { bg: "bg-sky-50", border: "border-l-sky-500", title: "text-sky-950", meta: "text-sky-600", ring: "ring-sky-100" }
  }
  if (k === "escalate") {
    return { bg: "bg-orange-50", border: "border-l-orange-500", title: "text-orange-950", meta: "text-orange-600", ring: "ring-orange-100" }
  }
  if (k === "meeting") {
    return { bg: "bg-indigo-50", border: "border-l-indigo-500", title: "text-indigo-950", meta: "text-indigo-600", ring: "ring-indigo-100" }
  }

  return { bg: "bg-violet-50", border: "border-l-violet-500", title: "text-violet-950", meta: "text-violet-600", ring: "ring-violet-100" }
}

// ── Time range string ──────────────────────────────────────────────────────────
function timeRangeStr(ev: ReminderCalendarEvent): string {
  const { date: s, hasTime: sHt } = parseSafeDate(ev.starts_at)
  const { date: e, hasTime: eHt } = parseSafeDate(ev.ends_at)
  if (!s || !sHt) return ""
  const fmt = (d: Date) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`
  return e && eHt ? `${fmt(s)} → ${fmt(e)}` : fmt(s)
}

// ── Helpers ────────────────────────────────────────────────────────────────────
function weekDayColumns(weekStartISO: string) {
  const d0 = new Date(weekStartISO + "T12:00:00")
  return Array.from({ length: 7 }, (_, i) => {
    const d = addDays(d0, i)
    return { key: toISODate(d), date: d, short: d.toLocaleDateString("vi-VN", { weekday: "short" }) }
  })
}

function matchRiskRow(name: string | null | undefined, rows: RiskCustomerMartRow[]) {
  if (!name?.trim()) return null
  const k = normalizeCustomerKey(name)
  return rows.find((r) => normalizeCustomerKey(r.name) === k) ?? null
}

function findTaskById(tasks: TaskItem[], id: string): TaskItem | null {
  return tasks.find((t) => t.id === id) ?? null
}

type DisplayEvent = {
  ev: ReminderCalendarEvent
  displayHour: number
  displayTime: string
  isDisplayOnlyTime: boolean
}

// ── Page ───────────────────────────────────────────────────────────────────────
export default function ReminderCalendarPage() {
  const [mode, setMode] = useState<"timeline" | "list" | "calendar">("timeline")
  const [weekCursor, setWeekCursor] = useState(() => mondayOf(new Date()))
  const weekParam = toISODate(weekCursor)

  const { data, isLoading, isError, error } = useReminderCalendar(weekParam)
  const { data: riskRows = [] } = useRiskCustomers()
  const { data: tasks = [] } = useTasks(400)

  const [typeF, setTypeF] = useState<string>("all")
  const [statusF, setStatusF] = useState<"all" | StatusBucket>("all")
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const todayISO = toISODate(new Date())
  const nowHour = useMemo(() => {
    const h = new Date().getHours()
    return h >= DAY_START && h < DAY_END ? h : null
  }, [])

  const currentHourRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!currentHourRef.current || !data) return
    currentHourRef.current.scrollIntoView({ block: "center", behavior: "instant" })
  }, [data])

  const columns = useMemo(
    () => weekDayColumns(data?.week_start ?? weekParam),
    [data?.week_start, weekParam]
  )

  const filteredEvents = useMemo(() => {
    let evs = data?.events ?? []
    if (typeF !== "all") evs = evs.filter((e) => e.kind === typeF)
    if (statusF !== "all") evs = evs.filter((e) => statusBucketOf(e.status) === statusF)
    return evs
  }, [data?.events, typeF, statusF])

  // Partition into current-week events and off-week overdue events.
  // Business logic stays unchanged; this only prepares data for rendering.
  const { weekEventsByDay, offWeekEvents } = useMemo(() => {
    const weekMap = new Map<string, ReminderCalendarEvent[]>()
    for (const c of columns) weekMap.set(c.key, [])

    const offWeek: ReminderCalendarEvent[] = []

    for (const e of filteredEvents) {
      const { date } = parseSafeDate(e.starts_at)
      const dayKey = date ? toISODate(date) : null
      if (!dayKey || !weekMap.has(dayKey)) {
        offWeek.push(e)
        continue
      }
      weekMap.get(dayKey)!.push(e)
    }

    for (const arr of weekMap.values()) arr.sort(urgencySort)
    offWeek.sort(urgencySort)

    return { weekEventsByDay: weekMap, offWeekEvents: offWeek }
  }, [filteredEvents, columns])

  // Display-only scheduling layer.
  // If many tasks share the same due_time or have no meaningful time, spread them across the same day.
  // This makes the calendar look like a real work schedule without changing any backend data.
  const displayEventsByDayHour = useMemo(() => {
    const map = new Map<string, Map<number, DisplayEvent[]>>()

    for (const col of columns) {
      const hourMap = new Map<number, DisplayEvent[]>()
      for (let h = DAY_START; h < DAY_END; h += 1) hourMap.set(h, [])
      map.set(col.key, hourMap)
    }

    for (const col of columns) {
      const events = [...(weekEventsByDay.get(col.key) ?? [])].sort(urgencySort)
      if (events.length === 0) continue

      const meaningfulHours = new Set<number>()
      for (const ev of events) {
        const { date, hasTime } = parseSafeDate(ev.starts_at)
        if (!date || !hasTime) continue
        const h = Math.min(Math.max(date.getHours(), DAY_START), DAY_END - 1)
        meaningfulHours.add(h)
      }

      const shouldSpread = events.length > 1 && meaningfulHours.size <= Math.min(2, events.length - 1)

      events.forEach((ev, index) => {
        const { date, hasTime } = parseSafeDate(ev.starts_at)
        const realHour = date && hasTime ? Math.min(Math.max(date.getHours(), DAY_START), DAY_END - 1) : null
        const displayHour = shouldSpread
          ? DISPLAY_HOURS[index % DISPLAY_HOURS.length]
          : realHour ?? DISPLAY_HOURS[index % DISPLAY_HOURS.length]

        const realRange = timeRangeStr(ev)
        const displayRange = shouldSpread || !realRange ? displayTimeRange(displayHour) : realRange

        map.get(col.key)?.get(displayHour)?.push({
          ev,
          displayHour,
          displayTime: displayRange,
          isDisplayOnlyTime: shouldSpread || !realRange,
        })
      })
    }

    return map
  }, [columns, weekEventsByDay])

  const calendarVisibleCount = useMemo(() => {
    let n = 0
    for (const day of displayEventsByDayHour.values()) {
      for (const arr of day.values()) n += arr.length
    }
    return n
  }, [displayEventsByDayHour])

  const selected = useMemo(
    () => filteredEvents.find((e) => e.id === selectedId) ?? filteredEvents[0] ?? null,
    [filteredEvents, selectedId]
  )

  const riskMatch = useMemo(() => (selected ? matchRiskRow(selected.customer_name, riskRows) : null), [selected, riskRows])
  const taskFull = useMemo(() => (selected ? findTaskById(tasks, selected.task_id) : null), [selected, tasks])

  const goPrevWeek = useCallback(() => setWeekCursor((w) => addDays(w, -7)), [])
  const goNextWeek = useCallback(() => setWeekCursor((w) => addDays(w, +7)), [])
  const goToday = useCallback(() => setWeekCursor(mondayOf(new Date())), [])

  const rangeLabel = useMemo(() => {
    const ws = data?.week_start ?? weekParam
    const we = data?.week_end ?? toISODate(addDays(new Date(ws + "T12:00:00"), 6))
    return `${new Date(ws + "T12:00:00").toLocaleDateString("vi-VN")} – ${new Date(we + "T12:00:00").toLocaleDateString("vi-VN")}`
  }, [data?.week_start, data?.week_end, weekParam])

  const progress = useMemo(() => {
    const rows = data?.events ?? []
    const done = rows.filter((e) => statusBucketOf(e.status) === "done").length
    const overdueOpen = rows.filter((e) => statusBucketOf(e.status) !== "done" && (e.overdue_days ?? 0) > 0).length
    const dueTodayOpen = rows.filter((e) => {
      if (statusBucketOf(e.status) === "done") return false
      const { date: d } = parseSafeDate(e.starts_at)
      return d ? toISODate(d) === todayISO : false
    }).length
    return { total: rows.length, done, open: Math.max(0, rows.length - done), overdueOpen, dueTodayOpen }
  }, [data?.events, todayISO])

  const waitingCount = useMemo(
    () => (data?.events ?? []).filter((e) => isWaiting(e.status)).length,
    [data?.events]
  )

  const colTemplate = `56px repeat(${columns.length}, minmax(0, 1fr))`

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Công việc" }, { label: "Lịch nhắc việc" }]}
      title="AI Timeline"
      subtitle="Lịch việc và tự động hóa thu hồi công nợ"
      actions={
        <Button variant="outline" size="sm" className="h-8 text-[11px] font-bold tracking-wide" asChild>
          <Link to="/admin/actions/tasks">MỞ VIỆC CẦN LÀM</Link>
        </Button>
      }
    >
      <div className="w-full min-w-0 space-y-4">
        <div className="flex items-center border-b border-slate-200">
          {([ ["timeline", "Timeline"], ["list", "Danh sách"], ["calendar", "Calendar"] ] as const).map(([id, lbl]) => (
            <button
              key={id}
              type="button"
              onClick={() => setMode(id)}
              className={cn(
                "px-5 py-2.5 text-sm font-medium border-b-2 -mb-px transition-colors",
                mode === id ? "border-blue-600 text-blue-600" : "border-transparent text-slate-500 hover:text-slate-700"
              )}
            >
              {lbl}
            </button>
          ))}
        </div>

        {data ? (
          <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
            <KpiCard icon={Calendar} tone="sky" title="Tổng Task" value={progress.total} sub="Trong tuần này" />
            <KpiCard icon={AlertTriangle} tone="rose" title="Quá Hạn" value={progress.overdueOpen} sub="Cần xử lý gấp" />
            <KpiCard icon={Clock} tone="amber" title="Sắp Đến Hạn (24H)" value={data.kpis.upcoming_24h.count} sub="Trong 24 giờ tới" />
            <KpiCard icon={Mail} tone="blue" title="Chờ Khách Hàng" value={waitingCount} sub="Chờ phản hồi" />
            <KpiCard icon={BarChart3} tone="violet" title="Hoàn Thành" value={progress.done} sub="Đã xử lý xong" />
          </div>
        ) : isLoading ? (
          <div className="h-24 rounded-xl border border-slate-200 bg-slate-50 animate-pulse" />
        ) : null}

        <div className="flex flex-wrap items-center gap-3 justify-between">
          <div className="flex items-center gap-1">
            <Button type="button" variant="outline" size="sm" className="h-8 text-xs font-semibold px-3" onClick={goToday}>Hôm nay</Button>
            <Button type="button" variant="ghost" size="icon" className="h-8 w-8" onClick={goPrevWeek}><ChevronLeft className="w-4 h-4" /></Button>
            <Button type="button" variant="ghost" size="icon" className="h-8 w-8" onClick={goNextWeek}><ChevronRight className="w-4 h-4" /></Button>
          </div>

          <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
            <span className="tabular-nums">{rangeLabel}</span>
            <Calendar className="w-4 h-4 text-slate-400" />
          </div>

          <div className="flex flex-wrap gap-2 items-center">
            <select value={typeF} onChange={(e) => setTypeF(e.target.value)} className="h-8 text-xs border border-slate-200 rounded-lg px-2.5 bg-white">
              <option value="all">Tất cả loại</option>
              <option value="call">Gọi điện</option>
              <option value="email">Email</option>
              <option value="payment_meeting">Hẹn thanh toán</option>
              <option value="commitment">Cam kết</option>
              <option value="escalate">Escalate</option>
              <option value="meeting">Họp</option>
              <option value="other">Khác</option>
            </select>
            <select value={statusF} onChange={(e) => setStatusF(e.target.value as typeof statusF)} className="h-8 text-xs border border-slate-200 rounded-lg px-2.5 bg-white">
              <option value="all">Tất cả trạng thái</option>
              <option value="open">Chờ xử lý</option>
              <option value="in_progress">Đang xử lý</option>
              <option value="commitment">Cam kết thanh toán</option>
              <option value="done">Hoàn tất</option>
            </select>
            <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-500">
              <Filter className="w-3.5 h-3.5" /> Bộ lọc
            </span>
          </div>
        </div>

        {data && (() => {
          const total = filteredEvents.length
          const nonDone = filteredEvents.filter((e) => statusBucketOf(e.status) !== "done").length
          const filtered = typeF !== "all" || statusF !== "all"

          if (filtered && total < data.events.length) {
            return (
              <div className="flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                <Filter className="w-3.5 h-3.5 shrink-0" />
                <span>Đang lọc — <strong>{total}</strong>/{data.events.length} việc.</span>
                <button type="button" className="ml-auto shrink-0 font-semibold underline" onClick={() => { setTypeF("all"); setStatusF("all") }}>Xoá bộ lọc</button>
              </div>
            )
          }

          if (mode !== "list" && total > 0) {
            return (
              <p className="text-[11px] text-slate-400">
                <strong className="text-slate-600">{total}</strong> việc trong tuần
                {nonDone > 0 && <> · <strong className="text-slate-600">{nonDone}</strong> chưa hoàn thành</>}
                {" "}· Calendar: <strong className="text-slate-600">{calendarVisibleCount}</strong> lịch hẹn
                {offWeekEvents.length > 0 && <> · <strong className="text-rose-600">{offWeekEvents.length}</strong> quá hạn từ tuần trước</>}
                {calendarVisibleCount > 1 && <> · <span className="text-slate-400">giờ trên lịch là phân bổ hiển thị, dữ liệu gốc giữ nguyên</span></>}
              </p>
            )
          }

          return null
        })()}

        {isError && <p className="text-sm text-rose-600">{(error as Error)?.message ?? "Không tải được lịch."}</p>}
        {(isLoading || !data) && !isError && (
          <div className="flex items-center gap-2 py-20 text-slate-400 justify-center">
            <Loader2 className="w-5 h-5 animate-spin" /> Đang tải lịch…
          </div>
        )}

        {data && !isLoading && mode === "list" && (
          <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
            <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 text-[11px] font-bold uppercase text-slate-500 tracking-wide">
              Danh sách — {filteredEvents.length} việc
            </div>
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-[11px] uppercase text-slate-500 border-b border-slate-200">
                <tr>
                  <th className="px-4 py-2.5 text-left font-semibold">Tiêu đề</th>
                  <th className="px-4 py-2.5 text-left font-semibold">Loại</th>
                  <th className="px-4 py-2.5 text-left font-semibold">Ngày / Giờ</th>
                  <th className="px-4 py-2.5 text-left font-semibold">Trạng thái</th>
                  <th className="px-4 py-2.5 text-left font-semibold">Phụ trách</th>
                  <th className="px-4 py-2.5 text-left font-semibold">Tag</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredEvents.map((ev) => {
                  const { date, hasTime } = parseSafeDate(ev.starts_at)
                  const dateStr = date ? (hasTime ? date.toLocaleString("vi-VN") : date.toLocaleDateString("vi-VN")) : "—"
                  const dayKey = date ? toISODate(date) : null
                  const inWeek = dayKey ? columns.some((c) => c.key === dayKey) : false
                  const c = eventColors(ev)
                  const Icon = kindIcon(ev.kind)

                  return (
                    <tr key={ev.id} className={cn("hover:bg-slate-50 cursor-pointer", selected?.id === ev.id && "bg-blue-50/40")} onClick={() => setSelectedId(ev.id)}>
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-2">
                          <span className={cn("w-6 h-6 rounded-md flex items-center justify-center shrink-0", c.bg)}>
                            <Icon className={cn("w-3 h-3", c.meta)} />
                          </span>
                          <span className="font-medium text-slate-900 text-[12px]">{ev.title || ev.customer_name || "—"}</span>
                        </div>
                      </td>
                      <td className="px-4 py-2.5 text-slate-500 text-[12px]">{kindLabel(ev.kind, ev)}</td>
                      <td className="px-4 py-2.5 text-slate-500 whitespace-nowrap text-[12px]">{dateStr}</td>
                      <td className="px-4 py-2.5 text-slate-600 text-[12px]">{ev.status || "Chờ xử lý"}</td>
                      <td className="px-4 py-2.5 text-slate-500 text-[12px]">{ev.assignee || "—"}</td>
                      <td className="px-4 py-2.5 space-x-1">
                        {!inWeek && <span className="text-[10px] font-semibold text-amber-700 bg-amber-50 border border-amber-200 rounded px-1.5 py-0.5">Quá hạn</span>}
                        {(ev.overdue_days ?? 0) > 0 && <span className="text-[10px] font-semibold text-rose-700 bg-rose-50 border border-rose-200 rounded px-1.5 py-0.5">+{ev.overdue_days}d</span>}
                      </td>
                    </tr>
                  )
                })}
                {filteredEvents.length === 0 && (
                  <tr><td colSpan={6} className="px-4 py-10 text-center text-slate-400">Không có việc nào.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}

        {data && !isLoading && mode !== "list" && (
          <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_340px] gap-4 items-start">
            <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden min-w-0">
              <div className="sticky top-0 z-20 bg-white shadow-sm">
                <div className="grid border-b-2 border-slate-200" style={{ gridTemplateColumns: colTemplate }}>
                  <div className="border-r border-slate-200 bg-slate-50/80" />
                  {columns.map((col) => (
                    <div key={col.key} className={cn("text-center py-2.5 border-r border-slate-100 last:border-r-0", col.key === todayISO && "bg-blue-50/50")}>
                      <div className="text-[10px] font-bold uppercase tracking-widest text-slate-400">{col.short}</div>
                      <div className={cn("w-8 h-8 mx-auto mt-1 rounded-full flex items-center justify-center text-sm font-bold", col.key === todayISO ? "bg-blue-600 text-white shadow" : "text-slate-700")}>
                        {col.date.getDate()}
                      </div>
                      <div className="text-[9px] text-slate-400 mt-0.5">{col.date.getMonth() + 1}/{col.date.getDate()}</div>
                    </div>
                  ))}
                </div>
              </div>

              <div className="overflow-y-auto" style={{ maxHeight: 620 }}>
                <div className="grid" style={{ gridTemplateColumns: colTemplate }}>
                  {Array.from({ length: HOURS }, (_, i) => {
                    const hour = DAY_START + i
                    const isCurrentHour = nowHour === hour

                    return (
                      <Fragment key={hour}>
                        <div
                          ref={isCurrentHour ? currentHourRef : undefined}
                          className={cn(
                            "border-r border-b border-slate-200 bg-slate-50/70 flex items-start justify-end",
                            "pr-2 pt-1.5 text-[10px] text-slate-400 tabular-nums select-none min-h-[78px]",
                            isCurrentHour && "bg-red-50/30"
                          )}
                        >
                          <span className={cn(isCurrentHour && "text-red-500 font-semibold")}>{formatHour(hour)}</span>
                        </div>

                        {columns.map((col) => {
                          const isToday = col.key === todayISO
                          const hourEvents = displayEventsByDayHour.get(col.key)?.get(hour) ?? []

                          return (
                            <div
                              key={col.key}
                              className={cn(
                                "border-r border-b border-slate-100 last:border-r-0 relative p-1.5 min-h-[78px]",
                                "flex flex-col gap-1.5",
                                isToday && "bg-blue-50/10"
                              )}
                            >
                              {isToday && isCurrentHour && <div className="absolute top-0 left-0 right-0 h-[2.5px] bg-red-500 rounded-full z-10" />}

                              {hourEvents.map((item) => (
                                <EventBlock
                                  key={item.ev.id}
                                  ev={item.ev}
                                  displayTime={item.displayTime}
                                  isDisplayOnlyTime={item.isDisplayOnlyTime}
                                  isSelected={selected?.id === item.ev.id}
                                  onClick={() => setSelectedId(item.ev.id)}
                                />
                              ))}
                            </div>
                          )
                        })}
                      </Fragment>
                    )
                  })}
                </div>
              </div>

              {offWeekEvents.length > 0 && (
                <div className="border-t border-amber-200 bg-amber-50/60 p-3">
                  <p className="mb-2 text-[10px] font-bold uppercase text-amber-700 tracking-wide">
                    {offWeekEvents.length} việc quá hạn — ngày nằm ngoài tuần này
                  </p>
                  <div className="grid gap-1.5 sm:grid-cols-2">
                    {offWeekEvents.map((ev) => {
                      const c = eventColors(ev)
                      const Icon = kindIcon(ev.kind)
                      const { date } = parseSafeDate(ev.starts_at)

                      return (
                        <button
                          key={ev.id}
                          type="button"
                          onClick={() => setSelectedId(ev.id)}
                          className={cn(
                            "flex items-center gap-2.5 rounded-lg px-3 py-2 text-left border-l-[3px] shadow-sm hover:shadow-md transition-shadow",
                            c.bg,
                            c.border,
                            selected?.id === ev.id && "ring-2 ring-slate-700"
                          )}
                        >
                          <Icon className={cn("w-3.5 h-3.5 shrink-0", c.meta)} />
                          <span className={cn("flex-1 font-semibold text-xs truncate", c.title)}>{ev.title || ev.customer_name || "—"}</span>
                          <span className={cn("shrink-0 text-[10px]", c.meta)}>{date ? date.toLocaleDateString("vi-VN") : "—"}</span>
                          {(ev.overdue_days ?? 0) > 0 && (
                            <span className="shrink-0 text-[9px] font-bold text-rose-700 bg-rose-100 rounded px-1.5 py-0.5">+{ev.overdue_days}d</span>
                          )}
                        </button>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>

            <aside className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm xl:sticky xl:top-4 xl:max-h-[calc(100vh-6rem)] overflow-y-auto">
              {selected ? (
                <>
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span className={cn("rounded-full px-2.5 py-0.5 text-[10px] font-bold tracking-wide", statusBadgeClass(selected))}>
                      {statusBadgeLabel(selected)}
                    </span>
                    <span className="text-[10px] text-slate-400">ID: {selected.task_id}</span>
                  </div>

                  <h2 className="mt-3 text-[17px] font-bold text-slate-900 leading-snug">{selected.title?.trim() || "Thu hồi"}</h2>
                  <p className="mt-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">{selected.customer_name || "Khách hàng chưa định danh"}</p>
                  <p className="mt-0.5 text-[11px] text-slate-400">Mã KH: {riskMatch?.customer_id ?? "N/A"}</p>

                  <section className="mt-4 rounded-lg border border-slate-200 overflow-hidden">
                    <table className="w-full text-[11px]">
                      <tbody className="divide-y divide-slate-100">
                        <DetailRow label="Số tiền" value={selected.amount ?? "—"} />
                        <DetailRow label="Ngày đến hạn" value={(() => {
                          const { date, hasTime } = parseSafeDate(selected.starts_at)
                          return date ? (hasTime ? date.toLocaleString("vi-VN") : date.toLocaleDateString("vi-VN")) : "—"
                        })()} />
                        <DetailRow label="Phụ trách" value={selected.assignee ?? "Chưa giao"} />
                        <DetailRow label="Ưu tiên" value={selected.priority ?? "—"} />
                        <DetailRow label="Trạng thái" value={selected.status ?? "—"} />
                      </tbody>
                    </table>
                  </section>

                  <div className="mt-4 flex items-center gap-2">
                    <Button type="button" size="sm" className="h-8 text-xs bg-emerald-600 hover:bg-emerald-700 flex-1">
                      <Phone className="w-3.5 h-3.5 mr-1.5" /> Gọi ngay
                    </Button>
                    <Button size="sm" variant="outline" className="h-8 text-xs flex-1" asChild>
                      <Link to={`mailto:?subject=${encodeURIComponent("Nhắc công nợ - " + (selected.customer_name || ""))}`}>
                        <Mail className="w-3.5 h-3.5 mr-1.5" /> Gửi email
                      </Link>
                    </Button>
                    <Button type="button" size="icon" variant="outline" className="h-8 w-8 shrink-0">
                      <MoreHorizontal className="w-4 h-4" />
                    </Button>
                  </div>

                  <section className="mt-4 rounded-lg border border-slate-200 overflow-hidden">
                    <div className="px-3 py-2 text-[10px] font-bold uppercase tracking-wide text-slate-600 border-b border-slate-200 bg-slate-50">
                      Lịch sử hoạt động
                    </div>
                    <ul className="max-h-64 overflow-y-auto divide-y divide-slate-100">
                      {(taskFull?.activity_log ?? []).length === 0 ? (
                        <li className="px-3 py-3 text-xs text-slate-400">Chưa có lịch sử cập nhật.</li>
                      ) : (
                        [...(taskFull?.activity_log ?? [])]
                          .sort((a, b) => b.at.localeCompare(a.at))
                          .slice(0, 8)
                          .map((log, i) => (
                            <li key={`${log.at}-${i}`} className="px-3 py-2 flex items-start gap-2">
                              <div className="w-1.5 h-1.5 rounded-full bg-blue-500 mt-1.5 shrink-0" />
                              <div className="flex-1 min-w-0">
                                <div className="text-[10px] text-slate-400">{new Date(log.at).toLocaleString("vi-VN")}</div>
                                <div className="text-[11px] text-slate-700 mt-0.5">{log.text}</div>
                              </div>
                            </li>
                          ))
                      )}
                    </ul>
                    {(taskFull?.activity_log ?? []).length > 8 && (
                      <div className="px-3 py-2 border-t border-slate-100">
                        <span className="text-[11px] font-semibold text-blue-600 cursor-pointer hover:underline">Xem tất cả lịch sử →</span>
                      </div>
                    )}
                  </section>
                </>
              ) : (
                <div className="flex flex-col items-center justify-center py-12 text-center">
                  <Calendar className="w-10 h-10 text-slate-200 mb-3" />
                  <p className="text-sm text-slate-400">Chọn một event trên lịch để xem chi tiết.</p>
                </div>
              )}
            </aside>
          </div>
        )}
      </div>
    </ErpWorkbenchShell>
  )
}

function EventBlock({
  ev,
  displayTime,
  isDisplayOnlyTime,
  isSelected,
  onClick,
}: {
  ev: ReminderCalendarEvent
  displayTime: string
  isDisplayOnlyTime: boolean
  isSelected: boolean
  onClick: () => void
}) {
  const c = eventColors(ev)
  const Icon = kindIcon(ev.kind)
  const title = ev.title || ev.customer_name || "—"
  const isDone = statusBucketOf(ev.status) === "done"
  const showCustomer = ev.customer_name && ev.title && !ev.title.toLowerCase().includes(ev.customer_name.toLowerCase())

  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "w-full min-h-[66px] rounded-xl border-l-[4px] px-2.5 py-2 text-left",
        "shadow-sm ring-1 hover:shadow-md hover:-translate-y-[1px]",
        "transition-all cursor-pointer overflow-hidden",
        c.bg,
        c.border,
        c.ring,
        isDone && "opacity-60",
        isSelected && "ring-2 ring-blue-600 ring-offset-1 shadow-md"
      )}
    >
      <div className="flex items-start gap-1.5">
        <span className="mt-px flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-white/70 shadow-sm">
          <Icon className={cn("w-3.5 h-3.5", c.meta)} />
        </span>
        <span className={cn("font-bold text-[11px] leading-snug flex-1 min-w-0 line-clamp-2", c.title)}>{title}</span>
      </div>

      {showCustomer && <div className={cn("text-[10.5px] mt-1 pl-6 truncate font-medium", c.meta)}>{ev.customer_name}</div>}

      <div className={cn("text-[10.5px] mt-1 pl-6 font-semibold tabular-nums", c.meta)}>
        {displayTime}
        {isDisplayOnlyTime && <span className="ml-1 font-normal opacity-70">gợi ý</span>}
      </div>
    </button>
  )
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <tr>
      <td className="px-3 py-2 text-slate-500 w-[45%] bg-slate-50/80">{label}</td>
      <td className="px-3 py-2 font-semibold text-slate-900">{value}</td>
    </tr>
  )
}

function KpiCard({ icon: Icon, title, value, sub, tone }: {
  icon: LucideIcon
  title: string
  value: number
  sub: string
  tone: "sky" | "rose" | "amber" | "emerald" | "violet" | "blue"
}) {
  const bg = tone === "sky" ? "bg-sky-50 border-sky-200"
    : tone === "rose" ? "bg-rose-50 border-rose-200"
    : tone === "amber" ? "bg-amber-50 border-amber-200"
    : tone === "blue" ? "bg-blue-50 border-blue-200"
    : tone === "emerald" ? "bg-emerald-50 border-emerald-200"
    : "bg-violet-50 border-violet-200"

  const ic = tone === "sky" ? "text-sky-500"
    : tone === "rose" ? "text-rose-500"
    : tone === "amber" ? "text-amber-500"
    : tone === "blue" ? "text-blue-500"
    : tone === "emerald" ? "text-emerald-500"
    : "text-violet-500"

  return (
    <div className={cn("rounded-xl border px-4 py-3 shadow-sm", bg)}>
      <div className="flex items-center gap-2 mb-2">
        <Icon className={cn("w-4 h-4 shrink-0", ic)} />
        <span className="text-[10px] font-bold uppercase tracking-wide text-slate-600">{title}</span>
      </div>
      <p className="text-2xl font-black tabular-nums text-slate-900 leading-none">{value}</p>
      <p className="text-[11px] text-slate-500 mt-1">{sub}</p>
    </div>
  )
}

function statusBadgeLabel(ev: ReminderCalendarEvent): string {
  if ((ev.overdue_days ?? 0) > 0) return "QUÁ HẠN"
  if (isWaiting(ev.status)) return "ĐANG CHỜ KH"
  if (statusBucketOf(ev.status) === "done") return "HOÀN THÀNH"
  return "ĐANG XỬ LÝ"
}

function statusBadgeClass(ev: ReminderCalendarEvent): string {
  if ((ev.overdue_days ?? 0) > 0) return "bg-rose-100 text-rose-700"
  if (isWaiting(ev.status)) return "bg-blue-100 text-blue-700"
  if (statusBucketOf(ev.status) === "done") return "bg-emerald-100 text-emerald-700"
  return "bg-amber-100 text-amber-700"
}
