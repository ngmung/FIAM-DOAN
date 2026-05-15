import type { TaskItem } from "@/types/dashboard"

/** Quy đổi số tiền hiển thị (tỷ / triệu / raw) sang tỷ VND — KPI desktop. */
export function parseAmountToBillion(amount: string | null | undefined): number {
  if (!amount) return 0
  const t = amount.trim().toLowerCase()
  const ty = t.match(/([\d.,]+)\s*tỷ/)
  if (ty) {
    return parseLooseNumber(ty[1])
  }
  const tr = t.match(/([\d.,]+)\s*triệu/)
  if (tr) {
    return parseLooseNumber(tr[1]) / 1000
  }
  const num = parseLooseNumber(t.replace(/[^\d.,-]/g, ""))
  return Number.isFinite(num) ? num / 1e9 : 0
}

function parseLooseNumber(raw: string): number {
  const s = raw.trim()
  if (!s) return 0
  if (s.includes(",") && s.includes(".")) {
    if (s.lastIndexOf(",") > s.lastIndexOf(".")) {
      return parseFloat(s.replace(/\./g, "").replace(",", ".")) || 0
    }
    return parseFloat(s.replace(/,/g, "")) || 0
  }
  if (s.includes(",")) return parseFloat(s.replace(",", ".")) || 0
  return parseFloat(s) || 0
}

export const TASK_STATUS_SELECT = [
  "Chờ xử lý",
  "Đã giao",
  "Đang xử lý",
  "Đang liên hệ",
  "Đã gọi điện",
  "Đã gửi email",
  "Chờ phản hồi KH",
  "Chờ phản hồi", // legacy từ dữ liệu cũ
  "Cam kết thanh toán",
  "Leo thang (Escalated)",
  "Tranh chấp (Disputed)",
  "Hoàn tất",
  "Hoàn thành",
  "Thất bại",
] as const

export function isPendingStatus(s: string) {
  return s.trim() === "Chờ xử lý"
}

export function isInFlightStatus(s: string) {
  const x = s.trim()
  return (
    x === "Đang xử lý" ||
    x === "Đang liên hệ" ||
    x === "Đã gọi điện" ||
    x === "Đã gửi email" ||
    x === "Chờ phản hồi" ||
    x === "Chờ phản hồi KH" ||
    x === "Cam kết thanh toán" ||
    x === "Leo thang (Escalated)" ||
    x === "Tranh chấp (Disputed)"
  )
}

export function isDoneStatus(s: string) {
  const x = s.trim()
  return x === "Hoàn tất" || x === "Hoàn thành"
}

export function normalizeCustomerKey(s: string | null | undefined): string {
  if (!s) return ""
  return s
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\s+/g, " ")
    .trim()
}

/** Số ngày quá hạn SLA (due date trong quá khứ); null nếu không parse được hoặc chưa quá hạn. */
export function slaDaysOverdue(dueAt: string | null | undefined): number | null {
  if (!dueAt?.trim()) return null
  const s = dueAt.trim()
  let d: Date | null = null
  const iso = Date.parse(s)
  if (!Number.isNaN(iso)) {
    d = new Date(iso)
  } else {
    const m = s.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})/)
    if (m) {
      d = new Date(parseInt(m[3], 10), parseInt(m[2], 10) - 1, parseInt(m[1], 10))
    }
  }
  if (!d || Number.isNaN(d.getTime())) return null
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const due = new Date(d)
  due.setHours(0, 0, 0, 0)
  const diff = Math.floor((today.getTime() - due.getTime()) / 86400000)
  return diff > 0 ? diff : null
}

export function deriveAiRationale(task: TaskItem): string[] {
  const ar = task.ai_rationale
  if (Array.isArray(ar) && ar.length > 0) {
    return ar.map((x) => String(x))
  }
  const raw = (task.reason || task.description || "").trim()
  if (!raw) {
    return ["AI: ưu tiên theo mart — xem chi tiết risk tại Top risk / Copilot."]
  }
  const parts = raw
    .split(/(?<=[.;])\s+|\n+/)
    .map((p) => p.trim())
    .filter(Boolean)
    .slice(0, 4)
  return parts.map((p) => (p.toLowerCase().startsWith("ai ") ? p : `AI phát hiện: ${p}`))
}

/** Việc chưa đóng (dùng badge menu). */
export function isTaskStillOpen(st: string | null | undefined): boolean {
  const x = (st ?? "").trim()
  return !isDoneStatus(x) && x !== "Thất bại"
}

/** Chỉ số pipeline thu hồi 0–6 từ trạng thái task (đồng bộ API). */
export function taskStatusPipelineIndex(status: string | null | undefined): number {
  const s = (status ?? "Chờ xử lý").trim()
  if (isDoneStatus(s)) return 6
  if (s === "Cam kết thanh toán") return 5
  if (s === "Chờ phản hồi KH" || s === "Chờ phản hồi") return 4
  if (s === "Đã gửi email") return 3
  if (s === "Đã gọi điện") return 2
  if (s === "Đang xử lý" || s === "Đang liên hệ") return 1
  if (s === "Chờ xử lý" || s === "Đã giao") return 0
  if (s === "Thất bại") return -1
  if (s.includes("Leo thang") || s.includes("Tranh chấp")) return 1
  return 0
}

/** Nhãn workflow gọn (CRM / collection) — dựa trên `status` từ API. */
export function taskWorkflowStageLabel(status: string | null | undefined): string {
  const s = (status ?? "Chờ xử lý").trim()
  if (isDoneStatus(s)) return "Hoàn thành"
  if (s === "Thất bại") return "Thất bại"
  if (s.includes("Leo thang")) return "Escalated"
  if (s.includes("Tranh chấp")) return "Disputed"
  if (s === "Cam kết thanh toán") return "Cam kết thanh toán"
  if (s === "Chờ phản hồi KH" || s === "Chờ phản hồi") return "Chờ phản hồi"
  if (s === "Đã gửi email") return "Đã gửi mail"
  if (s === "Đã gọi điện") return "Đã gọi lần 1"
  if (s === "Đang xử lý" || s === "Đang liên hệ") return "Đang follow-up"
  return "Chưa liên hệ"
}

/** Thanh tiến độ % (0–100) theo pipeline. */
export function taskWorkflowProgressPct(status: string | null | undefined): number {
  const i = taskStatusPipelineIndex(status)
  if (i < 0) return 0
  return Math.min(100, Math.round((i / 6) * 100))
}

/** Viền/badge màu theo giai đoạn workflow (giống mockup enterprise). */
export function taskWorkflowStagePillClass(status: string | null | undefined): string {
  const s = (status ?? "Chờ xử lý").trim().toLowerCase()
  if (s.includes("hoàn")) return "bg-emerald-100 text-emerald-900 border-emerald-400"
  if (s.includes("thất bại")) return "bg-slate-200 text-slate-800 border-slate-400"
  if (s.includes("leo thang") || s.includes("escalat")) return "bg-orange-100 text-orange-950 border-orange-400"
  if (s.includes("tranh chấp") || s.includes("disput")) return "bg-fuchsia-100 text-fuchsia-950 border-fuchsia-400"
  if (s.includes("cam kết")) return "bg-emerald-50 text-emerald-900 border-emerald-300"
  if (s.includes("chờ phản")) return "bg-amber-100 text-amber-950 border-amber-400"
  if (s.includes("đã gửi email") || s.includes("gửi mail")) return "bg-violet-100 text-violet-950 border-violet-400"
  if (s.includes("đã gọi")) return "bg-sky-100 text-sky-950 border-sky-400"
  if (s.includes("đang")) return "bg-blue-50 text-blue-900 border-blue-300"
  if (s.includes("đã giao")) return "bg-indigo-50 text-indigo-900 border-indigo-300"
  return "bg-slate-100 text-slate-800 border-slate-300"
}

export type WorkflowTimelineRow = {
  id: string
  label: string
  state: "done" | "current" | "upcoming"
  at?: string
  note?: string
}

function stepCompletedInPipeline(stepIndex: number, idx: number): boolean {
  if (stepIndex === 0) return true
  if (stepIndex === 1) return idx >= 2
  if (stepIndex === 2) return idx >= 3
  if (stepIndex === 3) return idx >= 5
  if (stepIndex === 4) return idx >= 6
  if (stepIndex === 5) return idx >= 6
  return false
}

function findLogMatch(
  log: TaskItem["activity_log"],
  patterns: RegExp
): { at: string; text: string } | undefined {
  const entries = log ?? []
  for (let i = entries.length - 1; i >= 0; i--) {
    const e = entries[i]
    if (patterns.test(e.text)) return { at: e.at, text: e.text }
  }
  return undefined
}

/** Bước timeline enterprise — suy ra từ `status` + `activity_log` (API task). */
export function buildWorkflowTimeline(task: TaskItem): WorkflowTimelineRow[] {
  const st = (task.status ?? "Chờ xử lý").trim()
  const idx = taskStatusPipelineIndex(st)
  const log = task.activity_log ?? []

  const defs: { id: string; label: string; logRx: RegExp }[] = [
    { id: "ai", label: "AI / hệ thống tạo việc", logRx: /tạo|batch|recovery|giao việc|ưu tiên/i },
    { id: "call", label: "Đã gọi lần 1", logRx: /gọi|điện|call/i },
    { id: "email", label: "Đã gửi mail", logRx: /email|mail|mailto/i },
    { id: "reply", label: "Chờ phản hồi", logRx: /phản hồi|khách hàng|chờ phản/i },
    { id: "commit", label: "Cam kết thanh toán", logRx: /cam kết|thanh toán/i },
    { id: "done", label: "Hoàn tất", logRx: /hoàn thành|hoàn tất|đóng/i },
  ]

  if (isDoneStatus(st)) {
    return defs.map((d) => {
      const hit = findLogMatch(log, d.logRx)
      return {
        id: d.id,
        label: d.label,
        state: "done" as const,
        at: hit?.at,
        note: hit?.text,
      }
    })
  }

  if (idx < 0) {
    return defs.map((d, si) => {
      const hit = findLogMatch(log, d.logRx)
      const state: WorkflowTimelineRow["state"] =
        si === 0 ? "done" : si === 1 ? "current" : "upcoming"
      return { id: d.id, label: d.label, state, at: hit?.at, note: hit?.text }
    })
  }

  const rows: WorkflowTimelineRow[] = defs.map((d) => {
    const hit = findLogMatch(log, d.logRx)
    return {
      id: d.id,
      label: d.label,
      state: "upcoming" as const,
      at: hit?.at,
      note: hit?.text,
    }
  })

  let currentFound = false
  for (let si = 0; si < rows.length; si++) {
    const done = stepCompletedInPipeline(si, idx)
    if (done) rows[si].state = "done"
    else if (!currentFound) {
      rows[si].state = "current"
      currentFound = true
    }
  }

  const escalated = /leo thang|escalat/i.test(st)
  const disputed = /tranh chấp|disput/i.test(st)
  if (escalated) {
    rows.push({
      id: "branch-escalated",
      label: "Escalated",
      state: "current",
      note: "Luồng leo thang — quản lý / ban TGĐ xem xét",
    })
  }
  if (disputed) {
    rows.push({
      id: "branch-disputed",
      label: "Disputed",
      state: "current",
      note: "Tranh chấp hoặc khiếu nại công nợ",
    })
  }
  return rows
}
