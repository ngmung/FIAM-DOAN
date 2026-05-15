import { Link } from "react-router-dom"
import { useState } from "react"
import {
  ArrowUpRight,
  Mail,
  CalendarPlus,
  CheckCircle2,
  ListChecks,
  UserCircle2,
  Loader2,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import type { TopRiskCustomer } from "@/types/dashboard"
import { useCreateCustomTask } from "@/hooks/useDashboard"
import { cn } from "@/lib/utils"

function fmtB(v: number) {
  if (!v || v === 0) return "0"
  if (Math.abs(v) >= 1e9) return `${(v / 1e9).toFixed(2)} tỷ`
  if (Math.abs(v) >= 1e6) return `${(v / 1e6).toFixed(1)} tr`
  return v.toLocaleString("vi-VN")
}

function shorten(s: string, n = 42) {
  const t = s.trim()
  return t.length > n ? t.slice(0, n) + "…" : t
}

function calendarUrl(title: string, details: string) {
  const p = new URLSearchParams({ action: "TEMPLATE", text: title, details })
  return `https://calendar.google.com/calendar/render?${p.toString()}`
}

type Priority = "Cao" | "Trung bình" | "Thấp"

type ActionRow = {
  id: string
  priority: Priority
  action: string
  customerName: string
  amount: string
  dueLabel: string
  customerId?: string
  onPrimary: () => void
  primaryLabel: string
  primaryIcon: React.ComponentType<{ className?: string }>
  onEmail?: () => void
  onCalendar?: () => void
  profileLink?: string
}

const priorityStyle: Record<Priority, { bg: string; text: string; dot: string }> = {
  Cao: { bg: "bg-rose-100", text: "text-rose-800", dot: "bg-rose-500" },
  "Trung bình": { bg: "bg-amber-100", text: "text-amber-800", dot: "bg-amber-400" },
  Thấp: { bg: "bg-slate-100", text: "text-slate-600", dot: "bg-slate-400" },
}

type Props = {
  customers: TopRiskCustomer[] | undefined
  variant?: "default" | "command"
}

export default function PriorityActionStrip({ customers, variant = "default" }: Props) {
  const c1 = customers?.[0]
  const c2 = customers?.[1]
  const create = useCreateCustomTask()
  const [hint, setHint] = useState<string | null>(null)
  const [marked, setMarked] = useState<Record<string, boolean>>({})
  const [createdTasks, setCreatedTasks] = useState<Record<string, boolean>>({})
  const command = variant === "command"

  const rows: ActionRow[] = [
    ...(c1
      ? [
          {
            id: c1.customer_id,
            priority: "Cao" as Priority,
            action: "Gọi điện thu nợ cấp độ cao",
            customerName: shorten(c1.name),
            amount: fmtB(c1.total_debt),
            dueLabel: "Hôm nay",
            customerId: c1.customer_id,
            profileLink: `/admin/risk-customers?q=${encodeURIComponent(c1.name)}`,
            onPrimary: () => {
              setHint(null)
              create.mutate(
                {
                  title: `Giao kế toán xử lý thu hồi — ${c1.name}`,
                  customer_name: c1.name,
                  amount: fmtB(c1.total_debt),
                  priority: "Cao",
                  reason: `Ưu tiên 1 — risk ${c1.risk_score}`,
                  icon: "alert-circle",
                },
                {
                  onSuccess: () => {
  setCreatedTasks((prev) => ({ ...prev, [c1.customer_id]: true }))
  setHint("✓ Đã tạo việc thu hồi công nợ. Việc đã được thêm vào mục Việc cần làm và Lịch nhắc việc.")
},
                  onError: () => window.alert("Không tạo được việc."),
                }
              )
            },
            primaryLabel: "Tạo việc",
            primaryIcon: ListChecks,
            onEmail: command
              ? () => {
                  const subject = encodeURIComponent(`Họp nhanh thu hồi — ${c1.name}`)
                  window.location.href = `mailto:?subject=${subject}`
                }
              : undefined,
            onCalendar: command
              ? () =>
                  window.open(
                    calendarUrl(
                      `Thu hồi — ${c1.name}`,
                      `Công nợ ${fmtB(c1.total_debt)} · risk ${c1.risk_score}`
                    ),
                    "_blank",
                    "noopener,noreferrer"
                  )
              : undefined,
          },
        ]
      : []),
    ...(c2
      ? [
          {
            id: `${c2.customer_id}-email`,
            priority: "Cao" as Priority,
            action: "Tạo việc theo dõi công nợ",
            customerName: shorten(c2.name),
            amount: fmtB(c2.total_debt),
            dueLabel: "1 ngày",
            customerId: c2.customer_id,
            profileLink: `/admin/risk-customers?q=${encodeURIComponent(c2.name)}`,
            onPrimary: () => {
  setHint(null)
  create.mutate(
    {
      title: `Gửi email nhắc nợ — ${c2.name}`,
      customer_name: c2.name,
      amount: fmtB(c2.total_debt),
      priority: "Cao",
      reason: `Khách hàng thuộc nhóm cần thu hồi ưu tiên — risk ${c2.risk_score}`,
      icon: "mail",
    },
    {
      onSuccess: () => {
        setCreatedTasks((prev) => ({ ...prev, [`${c2.customer_id}-email`]: true }))
        setHint("✓ Đã tạo việc gửi email nhắc nợ. Việc đã được thêm vào mục Việc cần làm và Lịch nhắc việc.")
      },
      onError: () => window.alert("Không tạo được việc."),
    }
  )
},
primaryLabel: "Tạo việc",
primaryIcon: ListChecks,
            onCalendar: command
              ? () =>
                  window.open(
                    calendarUrl(`Nhắc nợ — ${c2.name}`, `Dư nợ ${fmtB(c2.total_debt)}`),
                    "_blank",
                    "noopener,noreferrer"
                  )
              : undefined,
          },
        ]
      : []),
  ]

  return (
    <div className="overflow-hidden rounded-2xl border border-gray-100 bg-white shadow-sm">
      {/* Header */}
      <div className="flex items-center justify-between gap-3 border-b border-gray-100 bg-gradient-to-r from-slate-50 to-white px-4 py-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-blue-600 to-violet-600 shadow-sm">
            <ListChecks className="h-4 w-4 text-white" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-gray-900">
              {command ? "AI Action Center" : "Hành động ưu tiên"}
            </h3>
            <p className="text-[11px] text-gray-400">
              {command
                ? "Danh sách hành động do AI đề xuất dựa trên dữ liệu rủi ro"
                : "3 hành động quan trọng nhất hôm nay"}
            </p>
          </div>
        </div>
        <Link
          to="/admin/actions/tasks"
          className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-violet-700 transition-colors hover:text-violet-900"
        >
          Xem tất cả hành động
          <ArrowUpRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      {/* Success hint */}
      {hint && (
        <div className="mx-4 mt-3 flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0" />
          {hint}
        </div>
      )}

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-left">
          <thead>
            <tr className="border-b border-gray-100 bg-gray-50/80">
              <th className="px-4 py-2.5 text-[10px] font-bold uppercase tracking-wider text-gray-400">
                Hành động
              </th>
              <th className="px-3 py-2.5 text-[10px] font-bold uppercase tracking-wider text-gray-400">
                Độ ưu tiên
              </th>
              <th className="px-3 py-2.5 text-[10px] font-bold uppercase tracking-wider text-gray-400">
                Khách hàng
              </th>
              <th className="px-3 py-2.5 text-[10px] font-bold uppercase tracking-wider text-gray-400 text-right">
                Ghi chú
              </th>
              <th className="px-3 py-2.5 text-[10px] font-bold uppercase tracking-wider text-gray-400 text-center">
                Ngày HT
              </th>
              <th className="px-4 py-2.5 text-[10px] font-bold uppercase tracking-wider text-gray-400 text-right">
                Thao tác
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-50">
            {rows.map((row, idx) => {
              const pStyle = priorityStyle[row.priority]
              const PrimaryIcon = row.primaryIcon
              const isMarked = marked[row.id]
              const isCreated = createdTasks[row.id]

              return (
                <tr
                  key={row.id}
                  className={cn(
                    "transition-colors hover:bg-slate-50/60",
                    idx % 2 === 0 ? "bg-white" : "bg-gray-50/30"
                  )}
                >
                  {/* Action */}
                  <td className="px-4 py-3">
                    <span className="text-sm font-medium text-gray-800">{row.action}</span>
                  </td>

                  {/* Priority */}
                  <td className="px-3 py-3 whitespace-nowrap">
                    <span
                      className={cn(
                        "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-bold",
                        pStyle.bg,
                        pStyle.text
                      )}
                    >
                      <span className={cn("h-1.5 w-1.5 rounded-full", pStyle.dot)} />
                      {row.priority}
                    </span>
                  </td>

                  {/* Customer */}
                  <td className="px-3 py-3">
                    <div className="flex items-center gap-2">
                      <UserCircle2 className="h-4 w-4 shrink-0 text-gray-300" />
                      <div>
                        <p className="text-xs font-semibold text-gray-800">{row.customerName}</p>
                        {row.amount !== "—" && (
                          <p className="text-[11px] text-gray-400">{row.amount}</p>
                        )}
                      </div>
                    </div>
                  </td>

                  {/* Amount/Note */}
                  <td className="px-3 py-3 text-right">
                    <span className="text-sm font-semibold text-gray-700">{row.amount}</span>
                  </td>

                  {/* Due */}
                  <td className="px-3 py-3 text-center">
                    <span className="text-xs text-gray-500">{row.dueLabel}</span>
                  </td>

                  {/* Actions */}
                  <td className="px-4 py-3">
                    <div className="flex items-center justify-end gap-1.5 flex-wrap">
                      {/* Primary action */}
                      {isCreated ? (
  <span className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700">
    <CheckCircle2 className="h-3 w-3" />
    Đã tạo
  </span>
) : isMarked ? (
                        <span className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700">
                          <CheckCircle2 className="h-3 w-3" />
                          Đã xử lý
                        </span>
                      ) : (
                        <Button
                          type="button"
                          size="xs"
                          disabled={create.isPending}
                          className="h-7 gap-1 rounded-lg bg-violet-600 px-2.5 text-[11px] font-semibold normal-case tracking-normal text-white hover:bg-violet-700"
                          onClick={row.onPrimary}
                        >
                          {create.isPending ? (
                            <Loader2 className="h-3 w-3 animate-spin" />
                          ) : (
                            <PrimaryIcon className="h-3 w-3" />
                          )}
                          {row.primaryLabel}
                        </Button>
                      )}

                      {/* Email */}
                      {row.onEmail && (
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          className="h-7 rounded-lg border-gray-200 px-2 text-[11px] normal-case tracking-normal text-gray-600 hover:bg-gray-50"
                          onClick={row.onEmail}
                        >
                          <Mail className="h-3 w-3" />
                        </Button>
                      )}

                      {/* Calendar */}
                      {row.onCalendar && (
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          className="h-7 rounded-lg border-gray-200 px-2 text-[11px] normal-case tracking-normal text-gray-600 hover:bg-gray-50"
                          onClick={row.onCalendar}
                        >
                          <CalendarPlus className="h-3 w-3" />
                        </Button>
                      )}

                      {/* Mark done */}
                      {command && (
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          className={cn(
                            "h-7 rounded-lg px-2 text-[11px] normal-case tracking-normal",
                            isMarked
                              ? "border-emerald-300 bg-emerald-50 text-emerald-700"
                              : "border-gray-200 text-gray-600 hover:bg-gray-50"
                          )}
                          onClick={() => setMarked((m) => ({ ...m, [row.id]: !m[row.id] }))}
                        >
                          <CheckCircle2 className="h-3 w-3" />
                        </Button>
                      )}

                      {/* Profile link */}
                      {row.profileLink && (
                        <Link to={row.profileLink}>
                          <Button
                            type="button"
                            size="xs"
                            variant="outline"
                            className="h-7 rounded-lg border-gray-200 px-2 text-[11px] normal-case tracking-normal text-gray-600 hover:bg-gray-50"
                          >
                            <UserCircle2 className="h-3 w-3" />
                          </Button>
                        </Link>
                      )}
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
