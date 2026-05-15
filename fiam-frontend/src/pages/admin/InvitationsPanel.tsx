import { useCallback, useEffect, useMemo, useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  employeesService,
  type InvitationDto,
} from "@/services/employees.service"
import { cn } from "@/lib/utils"
import {
  Send,
  CheckCircle2,
  XCircle,
  Pencil,
  Trash2,
  Eye,
  Clock,
} from "lucide-react"

const ROLE_VI: Record<string, string> = {
  CompanyAdmin: "Admin công ty",
  Accountant: "Kế toán",
}

const STATUS_LABEL: Record<InvitationDto["status"], string> = {
  pending: "Chờ phản hồi",
  accepted: "Đã chấp nhận",
  expired: "Hết hạn",
  cancelled: "Đã huỷ",
  email_failed: "Lỗi gửi mail",
}

function fmt(dt?: string | null) {
  if (!dt) return "—"
  const d = new Date(dt)
  if (Number.isNaN(d.getTime())) return dt
  return d.toLocaleString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  })
}

function statusPillClass(s: InvitationDto["status"]) {
  switch (s) {
    case "pending":
      return "bg-amber-50 text-amber-900 border-amber-200"
    case "accepted":
      return "bg-emerald-50 text-emerald-900 border-emerald-200"
    case "cancelled":
      return "bg-red-50 text-red-900 border-red-200"
    case "expired":
      return "bg-gray-100 text-gray-700 border-gray-200"
    case "email_failed":
      return "bg-red-50 text-red-900 border-red-200"
    default:
      return "bg-gray-50 text-gray-800 border-gray-200"
  }
}

function KpiMini({
  label,
  value,
  hint,
  icon: Icon,
  iconClass,
}: {
  label: string
  value: number
  hint?: string
  icon: typeof Send
  iconClass: string
}) {
  return (
    <div className="rounded-lg border border-gray-200 bg-white p-4 shadow-sm flex gap-3 min-w-0">
      <span
        className={cn(
          "inline-flex size-10 shrink-0 items-center justify-center rounded-lg border",
          iconClass
        )}
      >
        <Icon className="w-5 h-5" />
      </span>
      <div className="min-w-0">
        <div className="text-[11px] font-medium text-gray-500 uppercase tracking-wide">
          {label}
        </div>
        <div className="mt-0.5 text-2xl font-semibold text-gray-900 tabular-nums">
          {value}
        </div>
        {hint ? (
          <div className="mt-1 text-[11px] text-gray-500">{hint}</div>
        ) : null}
      </div>
    </div>
  )
}

type Props = {
  companyScopeId: string | null
  superAdmin: boolean
  onScopeChange: (v: string) => void
}

export function InvitationsPanel({
  companyScopeId,
  superAdmin,
  onScopeChange,
}: Props) {
  const [rows, setRows] = useState<InvitationDto[]>([])
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [editId, setEditId] = useState<number | null>(null)
  const [editForm, setEditForm] = useState({
    email: "",
    full_name: "",
    role: "Accountant",
  })
  const [page, setPage] = useState(1)
  const pageSize = 10

  const load = useCallback(async () => {
    if (superAdmin && !companyScopeId?.trim()) {
      setRows([])
      setErr("Nhập mã công ty (ví dụ PB2025) để xem lời mời.")
      return
    }
    setLoading(true)
    setErr(null)
    try {
      const list = await employeesService.listInvitations(
        superAdmin ? companyScopeId ?? undefined : undefined
      )
      setRows(list)
      setPage(1)
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Không tải được danh sách.")
      setRows([])
    } finally {
      setLoading(false)
    }
  }, [companyScopeId, superAdmin])

  useEffect(() => {
    void load()
  }, [load])

  const invKpis = useMemo(() => {
    const pending = rows.filter((r) => r.status === "pending").length
    const emailFailed = rows.filter((r) => r.status === "email_failed").length
    const accepted = rows.filter((r) => r.status === "accepted").length
    const cancelled = rows.filter((r) => r.status === "cancelled").length
    const expired = rows.filter((r) => r.status === "expired").length
    const t = rows.length
    const pct = (n: number) =>
      t ? `${((n / t) * 100).toFixed(1)}% tổng lời mời` : "—"
    return {
      sent: rows.length,
      waiting: pending + emailFailed,
      accepted,
      cancelled: cancelled + expired,
      pctWait: pct(pending + emailFailed),
      pctAcc: pct(accepted),
      pctCan: pct(cancelled + expired),
      total: t,
    }
  }, [rows])

  const totalPages =
    rows.length === 0 ? 0 : Math.ceil(rows.length / pageSize)
  const safePage =
    totalPages === 0 ? 1 : Math.min(page, Math.max(1, totalPages))
  const slice = rows.slice(
    (safePage - 1) * pageSize,
    safePage * pageSize
  )
  const from = rows.length ? (safePage - 1) * pageSize + 1 : 0
  const to = Math.min(safePage * pageSize, rows.length)

  const openEdit = (r: InvitationDto) => {
    setEditId(r.id)
    setEditForm({
      email: r.email,
      full_name: r.full_name,
      role: r.role,
    })
  }

  const saveEdit = async () => {
    if (editId == null) return
    try {
      await employeesService.patchInvitation(
        editId,
        {
          email: editForm.email,
          full_name: editForm.full_name,
          role: editForm.role,
        },
        superAdmin ? companyScopeId ?? undefined : undefined
      )
      setEditId(null)
      await load()
    } catch (e: unknown) {
      setErr(e instanceof Error ? e.message : "Không lưu được.")
    }
  }

  return (
    <div className="space-y-4">
      {superAdmin ? (
        <div className="rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 flex flex-wrap gap-2 items-end">
          <div className="flex-1 min-w-[200px] space-y-1">
            <Label className="text-xs">Mã công ty (SuperAdmin)</Label>
            <Input
              value={companyScopeId ?? ""}
              onChange={(e) => onScopeChange(e.target.value)}
              placeholder="PB2025"
              className="h-9 rounded-md border-gray-300"
            />
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="rounded-md"
            onClick={() => void load()}
          >
            Tải lại
          </Button>
        </div>
      ) : (
        <div className="flex justify-end">
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="rounded-md gap-1.5"
            onClick={() => void load()}
            disabled={loading}
          >
            Làm mới
          </Button>
        </div>
      )}

      {err ? (
        <p className="text-sm text-red-700 bg-red-50 border border-red-100 rounded-md px-3 py-2">
          {err}
        </p>
      ) : null}

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3">
        <KpiMini
          label="Đã gửi"
          value={invKpis.sent}
          hint={invKpis.total ? `${invKpis.total} trong hệ thống` : undefined}
          icon={Send}
          iconClass="bg-violet-50 text-violet-700 border-violet-200"
        />
        <KpiMini
          label="Chờ phản hồi"
          value={invKpis.waiting}
          hint={invKpis.total ? invKpis.pctWait : undefined}
          icon={Clock}
          iconClass="bg-amber-50 text-amber-800 border-amber-200"
        />
        <KpiMini
          label="Đã chấp nhận"
          value={invKpis.accepted}
          hint={invKpis.total ? invKpis.pctAcc : undefined}
          icon={CheckCircle2}
          iconClass="bg-emerald-50 text-emerald-800 border-emerald-200"
        />
        <KpiMini
          label="Đã huỷ / hết hạn"
          value={invKpis.cancelled}
          hint={invKpis.total ? invKpis.pctCan : undefined}
          icon={XCircle}
          iconClass="bg-red-50 text-red-800 border-red-200"
        />
      </div>

      {loading ? (
        <p className="text-sm text-gray-500">Đang tải…</p>
      ) : (
        <div className="rounded-lg border border-gray-200 bg-white overflow-x-auto shadow-sm">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-200 bg-[#f8fafc] text-left text-[11px] font-semibold uppercase tracking-wide text-gray-600">
                <th className="px-3 py-3">Email</th>
                <th className="px-3 py-3">Họ tên</th>
                <th className="px-3 py-3">Vai trò</th>
                <th className="px-3 py-3">Người gửi</th>
                <th className="px-3 py-3">Thời gian gửi</th>
                <th className="px-3 py-3 min-w-[160px]">Trạng thái</th>
                <th className="px-3 py-3 text-right">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {slice.length === 0 ? (
                <tr>
                  <td
                    colSpan={7}
                    className="px-3 py-10 text-center text-gray-500"
                  >
                    Chưa có lời mời hoặc chưa chọn công ty.
                  </td>
                </tr>
              ) : (
                slice.map((r) => (
                  <tr
                    key={r.id}
                    className="border-b border-gray-100 hover:bg-gray-50/80"
                  >
                    <td className="px-3 py-3 font-medium text-gray-900">
                      {r.email}
                    </td>
                    <td className="px-3 py-3 text-gray-700">{r.full_name}</td>
                    <td className="px-3 py-3">
                      <span
                        className={cn(
                          "inline-flex rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
                          "bg-sky-50 text-sky-900 border-sky-200"
                        )}
                      >
                        {ROLE_VI[r.role] ?? r.role}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-gray-600">
                      {r.sent_by ?? "—"}
                    </td>
                    <td className="px-3 py-3 tabular-nums text-gray-600">
                      {fmt(r.sent_at)}
                    </td>
                    <td className="px-3 py-3">
                      <div className="space-y-1">
                        <span
                          className={cn(
                            "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
                            statusPillClass(r.status)
                          )}
                        >
                          <span className="size-1.5 rounded-full bg-current opacity-70" />
                          {STATUS_LABEL[r.status]}
                        </span>
                        {r.status === "accepted" && r.accepted_at ? (
                          <div className="text-[11px] text-gray-500 tabular-nums">
                            Chấp nhận: {fmt(r.accepted_at)}
                          </div>
                        ) : null}
                      </div>
                    </td>
                    <td className="px-3 py-3 text-right">
                      <div className="inline-flex justify-end gap-0.5">
                        {["pending", "email_failed", "expired"].includes(
                          r.status
                        ) ? (
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            className="size-8 rounded-md text-gray-600 hover:text-violet-700"
                            title="Gửi lại email"
                            onClick={async () => {
                              try {
                                await employeesService.resendInvitation(
                                  r.id,
                                  superAdmin
                                    ? companyScopeId ?? undefined
                                    : undefined
                                )
                                await load()
                              } catch (e: unknown) {
                                setErr(
                                  e instanceof Error
                                    ? e.message
                                    : "Gửi lại thất bại"
                                )
                              }
                            }}
                          >
                            <Send className="size-4" />
                          </Button>
                        ) : null}
                        {r.status === "accepted" ? (
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            className="size-8 rounded-md text-gray-600 hover:text-violet-700"
                            title="Xem nhanh"
                            onClick={() =>
                              window.alert(
                                `${r.full_name}\n${r.email}\nChấp nhận: ${fmt(r.accepted_at)}`
                              )
                            }
                          >
                            <Eye className="size-4" />
                          </Button>
                        ) : null}
                        {["pending", "email_failed", "expired"].includes(
                          r.status
                        ) ? (
                          <>
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon"
                              className="size-8 rounded-md text-gray-600 hover:text-violet-700"
                              title="Sửa"
                              onClick={() => openEdit(r)}
                            >
                              <Pencil className="size-4" />
                            </Button>
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon"
                              className="size-8 rounded-md text-amber-800 hover:bg-amber-50"
                              title="Huỷ lời mời"
                              onClick={async () => {
                                if (!confirm("Huỷ lời mời này?")) return
                                try {
                                  await employeesService.cancelInvitation(
                                    r.id,
                                    superAdmin
                                      ? companyScopeId ?? undefined
                                      : undefined
                                  )
                                  await load()
                                } catch (e: unknown) {
                                  setErr(
                                    e instanceof Error
                                      ? e.message
                                      : "Huỷ thất bại"
                                  )
                                }
                              }}
                            >
                              <XCircle className="size-4" />
                            </Button>
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon"
                              className="size-8 rounded-md text-red-700 hover:bg-red-50"
                              title="Xoá"
                              onClick={async () => {
                                if (!confirm("Xoá bản ghi lời mời?")) return
                                try {
                                  await employeesService.deleteInvitation(
                                    r.id,
                                    superAdmin
                                      ? companyScopeId ?? undefined
                                      : undefined
                                  )
                                  await load()
                                } catch (e: unknown) {
                                  setErr(
                                    e instanceof Error
                                      ? e.message
                                      : "Xoá thất bại"
                                  )
                                }
                              }}
                            >
                              <Trash2 className="size-4" />
                            </Button>
                          </>
                        ) : null}
                        {r.status === "cancelled" ? (
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            className="size-8 rounded-md text-red-700 hover:bg-red-50"
                            title="Xoá"
                            onClick={async () => {
                              if (!confirm("Xoá bản ghi?")) return
                              try {
                                await employeesService.deleteInvitation(
                                  r.id,
                                  superAdmin
                                    ? companyScopeId ?? undefined
                                    : undefined
                                )
                                await load()
                              } catch (e: unknown) {
                                setErr(
                                  e instanceof Error
                                    ? e.message
                                    : "Xoá thất bại"
                                )
                              }
                            }}
                          >
                            <Trash2 className="size-4" />
                          </Button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>

          <div className="px-4 py-3 border-t border-gray-200 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between text-xs text-gray-600">
            <span>
              {rows.length === 0
                ? "0 lời mời"
                : `Hiển thị ${from} – ${to} / ${rows.length} lời mời`}
            </span>
            <div className="flex flex-wrap items-center gap-1 justify-end">
              <button
                type="button"
                disabled={totalPages <= 1 || safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="px-2 py-1 rounded-md border border-gray-300 bg-white disabled:opacity-40"
              >
                ←
              </button>
              {totalPages > 0
                ? Array.from({ length: totalPages }, (_, i) => i + 1).map(
                    (pnum) => (
                      <button
                        key={pnum}
                        type="button"
                        onClick={() => setPage(pnum)}
                        className={cn(
                          "min-w-8 px-2 py-1 rounded-md border text-xs font-medium tabular-nums",
                          pnum === safePage
                            ? "border-violet-600 bg-violet-50 text-violet-800"
                            : "border-gray-300 bg-white text-gray-700 hover:bg-gray-50"
                        )}
                      >
                        {pnum}
                      </button>
                    )
                  )
                : null}
              <button
                type="button"
                disabled={totalPages <= 1 || safePage >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="px-2 py-1 rounded-md border border-gray-300 bg-white disabled:opacity-40"
              >
                →
              </button>
              <span className="text-gray-400 pl-2">{pageSize} / trang</span>
            </div>
          </div>
        </div>
      )}

      {editId != null ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40">
          <div className="w-full max-w-md rounded-lg border border-gray-200 bg-white shadow-xl p-4 space-y-3">
            <h3 className="font-semibold text-gray-900">Sửa lời mời</h3>
            <div className="space-y-1">
              <Label className="text-xs">Email</Label>
              <Input
                value={editForm.email}
                onChange={(e) =>
                  setEditForm((f) => ({ ...f, email: e.target.value }))
                }
                className="rounded-md h-9"
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Họ tên</Label>
              <Input
                value={editForm.full_name}
                onChange={(e) =>
                  setEditForm((f) => ({ ...f, full_name: e.target.value }))
                }
                className="rounded-md h-9"
              />
            </div>
            <div className="space-y-1">
              <Label className="text-xs">Vai trò</Label>
              <select
                value={editForm.role}
                onChange={(e) =>
                  setEditForm((f) => ({ ...f, role: e.target.value }))
                }
                className="w-full h-9 rounded-md border border-gray-300 text-sm"
              >
                <option value="Accountant">Kế toán</option>
                <option value="Manager">Quản lý</option>
                <option value="CompanyAdmin">Admin công ty</option>
              </select>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button
                type="button"
                variant="outline"
                className="rounded-md"
                onClick={() => setEditId(null)}
              >
                Đóng
              </Button>
              <Button
                type="button"
                className="rounded-md bg-violet-600"
                onClick={() => void saveEdit()}
              >
                Lưu
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}
