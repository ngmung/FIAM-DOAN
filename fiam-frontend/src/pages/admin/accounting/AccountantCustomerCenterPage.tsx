import { useEffect, useMemo, useState } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router-dom"
import {
  ArrowLeft,
  Bot,
  Loader2,
  Mail,
  Phone,
  Sparkles,
  StickyNote,
} from "lucide-react"
import { dispatchCopilotPrefill } from "@/lib/copilotPrefill"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import RiskExplainPanel from "@/components/dashboard/RiskExplainPanel"
import ActivityTimelineCard from "@/components/dashboard/ActivityTimelineCard"
import TasksPanel from "@/components/dashboard/TasksPanel"
import { cn } from "@/lib/utils"
import { useCustomerPayments, usePatchReceivableState, useRiskCustomers } from "@/hooks/useDashboard"

const tabs = [
  { id: "overview", label: "Tổng quan & nợ" },
  { id: "payments", label: "Thanh toán (theo tháng)" },
  { id: "risk", label: "AI / yếu tố rủi ro" },
  { id: "tasks", label: "Việc cần làm" },
  { id: "notes", label: "Ghi chú & liên hệ" },
  { id: "timeline", label: "Timeline" },
] as const

const recvStatusOptions = [
  "Chờ xử lý",
  "Đã liên hệ",
  "Đã gửi nhắc nợ",
  "Cam kết thanh toán",
  "Escalated",
  "Đã thu",
] as const

type TabId = (typeof tabs)[number]["id"]

/** Customer Action Center — trung tâm xử lý một khách hàng nợ. */
export default function AccountantCustomerCenterPage() {
  const { customerId: rawId } = useParams()
  const customerId = rawId ? decodeURIComponent(rawId) : ""
  const location = useLocation()
  const nav = useNavigate()
  const stateName = (location.state as { customerName?: string } | null)?.customerName

  const { data: riskRows = [], isPending: riskPending } = useRiskCustomers()
  const patchRecv = usePatchReceivableState()
  const [tab, setTab] = useState<TabId>("overview")
  const [notes, setNotes] = useState("")
  const [recvSyncErr, setRecvSyncErr] = useState<string | null>(null)

  const { data: payRows = [], isPending: payPending, isError: payErr } = useCustomerPayments(
    customerId || undefined,
    { enabled: tab === "payments" }
  )

  useEffect(() => {
    if (!customerId) return
    try {
      const saved = localStorage.getItem(`fiam_notes_${customerId}`)
      if (saved != null) setNotes(saved)
    } catch {
      /* ignore */
    }
  }, [customerId])

  const customer = useMemo(() => {
    if (!customerId) return null
    return riskRows.find((r) => r.customer_id === customerId) ?? null
  }, [riskRows, customerId])

  const displayName = customer?.name ?? stateName ?? customerId

  async function patchRecvStatus(status: string) {
    if (!customerId) return
    setRecvSyncErr(null)
    try {
      await patchRecv.mutateAsync({ customer_id: customerId, status })
    } catch (e) {
      setRecvSyncErr(e instanceof Error ? e.message : "Không lưu được.")
    }
  }

  async function patchRecvAssignee(assignee: string) {
    if (!customerId) return
    setRecvSyncErr(null)
    try {
      await patchRecv.mutateAsync({ customer_id: customerId, assignee })
    } catch (e) {
      setRecvSyncErr(e instanceof Error ? e.message : "Không lưu được.")
    }
  }

  if (!customerId) {
    return (
      <ErpWorkbenchShell
        breadcrumbs={[{ label: "Kế toán", to: "/admin/accounting" }, { label: "Khách hàng" }]}
        title="Khách hàng"
        subtitle="Thiếu mã KH."
      >
        <Link to="/admin/accounting/receivables" className="text-sm text-teal-700 underline">
          ← Quay lại danh sách
        </Link>
      </ErpWorkbenchShell>
    )
  }

  return (
    <ErpWorkbenchShell
      breadcrumbs={[
        { label: "Kế toán", to: "/admin/accounting" },
        { label: "Công nợ", to: "/admin/accounting/receivables" },
        { label: displayName },
      ]}
      title="Customer Action Center"
      subtitle={`Theo dõi thanh toán, timeline xử lý, AI insight và hành động thu hồi — ${displayName}`}
      actions={
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="text-xs"
            onClick={() => nav("/admin/accounting/receivables")}
          >
            <ArrowLeft className="size-3.5 mr-1" />
            Danh sách
          </Button>
          <Button
            type="button"
            size="sm"
            className="text-xs bg-violet-600 hover:bg-violet-700"
            onClick={() => {
              dispatchCopilotPrefill(
                `Khách hàng ${displayName} (${customerId}): nên ưu tiên hành động thu hồi nào và vì sao?`
              )
              nav("/admin/accounting/ai")
            }}
          >
            <Bot className="size-3.5 mr-1" />
            Hỏi Copilot
          </Button>
        </div>
      }
    >
      <div className="max-w-6xl space-y-4">
        {riskPending ? (
          <div className="flex items-center gap-2 text-xs text-gray-500">
            <Loader2 className="size-3.5 animate-spin" />
            Đang tải mart khách hàng…
          </div>
        ) : null}

        <div className="flex flex-wrap gap-1.5 border-b border-gray-200 pb-2">
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={cn(
                "rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors",
                tab === t.id
                  ? "bg-teal-600 text-white"
                  : "bg-gray-100 text-gray-600 hover:bg-gray-200"
              )}
            >
              {t.label}
            </button>
          ))}
        </div>

        {!customer && !riskPending ? (
          <p className="text-sm text-amber-800 bg-amber-50 border border-amber-100 rounded-lg px-3 py-2">
            Chưa tìm thấy khách trong mart rủi ro gần nhất. Vẫn có thể xem AI/driver theo mã KH. Kiểm tra{" "}
            <Link className="underline font-medium" to="/admin/data/upload">
              upload
            </Link>
            .
          </p>
        ) : null}

        {tab === "overview" && customer ? (
          <div className="space-y-3">
            {recvSyncErr ? (
              <p className="text-xs text-red-700 bg-red-50 border border-red-100 rounded-lg px-3 py-2">
                {recvSyncErr}
              </p>
            ) : null}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
                <p className="text-[10px] font-bold uppercase text-gray-500">Doanh thu (luỹ kế)</p>
                <p className="text-lg font-bold tabular-nums mt-1">
                  {customer.total_sales.toLocaleString("vi-VN")}
                </p>
              </div>
              <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
                <p className="text-[10px] font-bold uppercase text-gray-500">Đã thu</p>
                <p className="text-lg font-bold tabular-nums mt-1 text-emerald-800">
                  {customer.total_payment.toLocaleString("vi-VN")}
                </p>
              </div>
              <div className="rounded-xl border border-rose-100 bg-rose-50/60 p-4 shadow-sm">
                <p className="text-[10px] font-bold uppercase text-rose-700">Nợ chưa thu</p>
                <p className="text-lg font-bold tabular-nums mt-1 text-rose-800">
                  {customer.outstanding.toLocaleString("vi-VN")}
                </p>
              </div>
            </div>

            <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <p className="text-[10px] font-bold uppercase text-gray-500">Aging (pipeline v2)</p>
                <p className="text-sm font-medium text-gray-900 mt-1">
                  {customer.aging_days_since_last_payment != null &&
                  customer.aging_days_since_last_payment > 0
                    ? `${customer.aging_days_since_last_payment} ngày từ thanh toán gần nhất`
                    : "— (chưa có bản v2 hoặc chưa phát sinh)"}
                </p>
                {customer.last_payment_date ? (
                  <p className="text-xs text-gray-500 mt-1">TT gần nhất: {customer.last_payment_date}</p>
                ) : null}
              </div>
              <div className="space-y-2">
                <p className="text-[10px] font-bold uppercase text-gray-500">Trạng thái công nợ (API)</p>
                <select
                  value={customer.collection_status ?? "Chờ xử lý"}
                  disabled={patchRecv.isPending}
                  onChange={(e) => void patchRecvStatus(e.target.value)}
                  className="w-full max-w-xs rounded border border-gray-200 text-sm py-1.5 px-2"
                >
                  {recvStatusOptions.map((o) => (
                    <option key={o} value={o}>
                      {o}
                    </option>
                  ))}
                </select>
                <label className="block text-[10px] font-bold uppercase text-gray-500 mt-2">
                  Assignee
                </label>
                <input
                  key={`${customerId}-${customer.assignee ?? ""}`}
                  type="text"
                  defaultValue={customer.assignee ?? ""}
                  disabled={patchRecv.isPending}
                  onBlur={(e) => {
                    const v = e.target.value.trim()
                    if (v !== (customer.assignee ?? "").trim()) void patchRecvAssignee(v)
                  }}
                  className="w-full max-w-xs rounded border border-gray-200 text-sm py-1.5 px-2"
                  placeholder="Tên nhân viên…"
                />
              </div>
            </div>

            <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
              <p className="text-xs font-semibold text-gray-900">Gợi ý / tín hiệu</p>
              <p className="text-sm text-gray-700 mt-2 leading-relaxed">
                {customer.hint || customer.suggestion || customer.pipeline_hint || "—"}
              </p>
            </div>
          </div>
        ) : null}

        {tab === "payments" ? (
          <div className="space-y-3">
            <p className="text-xs text-gray-500">
              Luỹ kế theo tháng từ mart chính (risk_dashboard_table.csv) — bán / thu / gap từng kỳ theo{" "}
              <span className="font-mono text-[11px]">{customerId}</span>.
            </p>
            {payPending ? (
              <div className="flex items-center gap-2 text-sm text-gray-500">
                <Loader2 className="size-4 animate-spin" />
                Đang tải lịch sử…
              </div>
            ) : payErr ? (
              <p className="text-sm text-red-600">Không tải được lịch sử thanh toán.</p>
            ) : payRows.length === 0 ? (
              <p className="text-sm text-amber-800 bg-amber-50 border border-amber-100 rounded-lg px-3 py-2">
                Mart không có chuỗi tháng cho khách này (có thể chỉ có snapshot v2). Kiểm tra pipeline / file
                mart đa kỳ.
              </p>
            ) : (
              <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50 text-left text-[10px] uppercase text-gray-500 border-b border-gray-100">
                    <tr>
                      <th className="px-3 py-2 font-semibold">Tháng</th>
                      <th className="px-3 py-2 font-semibold">Bán (kỳ)</th>
                      <th className="px-3 py-2 font-semibold">Thu (kỳ)</th>
                      <th className="px-3 py-2 font-semibold">Gap (kỳ)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {payRows.map((r) => (
                      <tr key={r.month} className="border-b border-gray-50">
                        <td className="px-3 py-2 font-mono text-xs">{r.month}</td>
                        <td className="px-3 py-2 tabular-nums">{r.total_sales.toLocaleString("vi-VN")}</td>
                        <td className="px-3 py-2 tabular-nums text-emerald-800">
                          {r.total_payment.toLocaleString("vi-VN")}
                        </td>
                        <td className="px-3 py-2 tabular-nums text-rose-700">
                          {r.collection_gap.toLocaleString("vi-VN")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : null}

        {tab === "risk" ? (
          <div className="space-y-3">
            <RiskExplainPanel highlightCustomerId={customerId} />
            <div className="rounded-xl border border-violet-100 bg-violet-50/50 p-4 text-sm text-violet-950">
              <div className="flex items-center gap-2 font-semibold">
                <Sparkles className="size-4" />
                Đề xuất tiếp theo (mẫu)
              </div>
              <ul className="mt-2 list-disc pl-5 space-y-1 text-xs leading-relaxed">
                <li>Gọi xác nhận cam kết nếu quá hạn &gt; 30 ngày.</li>
                <li>Gửi nhắc nợ có đính kèm số dư và hóa đơn.</li>
                <li>Escalated nếu risk score tăng liên tiếp 2 kỳ.</li>
              </ul>
            </div>
          </div>
        ) : null}

        {tab === "tasks" ? (
          <div className="space-y-2">
            <p className="text-xs text-gray-500">
              Nhận task, cập nhật tiến độ, đánh dấu đã gọi/gửi mail — dùng bảng dưới (đồng bộ API task khi
              bạn thao tác).
            </p>
            <TasksPanel layout="workspace" limit={24} customerNameFilter={displayName} />
          </div>
        ) : null}

        {tab === "notes" ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm space-y-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-gray-900">
                <StickyNote className="size-4 text-amber-600" />
                Ghi chú nội bộ (demo — lưu trình duyệt)
              </div>
              <textarea
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={6}
                className="w-full rounded-lg border border-gray-200 p-2 text-sm"
                placeholder="Ghi lại cam kết KH, lý do trì hoãn, người liên hệ…"
              />
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="text-xs"
                onClick={() => {
                  try {
                    localStorage.setItem(`fiam_notes_${customerId}`, notes)
                  } catch {
                    /* ignore */
                  }
                }}
              >
                Lưu nháp vào localStorage
              </Button>
            </div>
            <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm space-y-2">
              <p className="text-sm font-semibold text-gray-900">Liên hệ nhanh</p>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="w-full justify-start text-xs"
                onClick={() => window.alert("Tích hợp CRM / CTI — bản đồ án demo.")}
              >
                <Phone className="size-3.5 mr-2" />
                Ghi nhận cuộc gọi
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="w-full justify-start text-xs"
                onClick={() => {
                  const subject = encodeURIComponent(`Nhắc nợ – ${displayName}`)
                  window.location.href = `mailto:?subject=${subject}`
                }}
              >
                <Mail className="size-3.5 mr-2" />
                Soạn email nhắc nợ
              </Button>
            </div>
          </div>
        ) : null}

        {tab === "timeline" ? (
          <div className="space-y-2">
            <p className="text-xs text-gray-500">
              Upload mart, AI quét rủi ro, reminder và cập nhật task (từ API activity-timeline).
            </p>
            <ActivityTimelineCard limit={14} />
          </div>
        ) : null}
      </div>
    </ErpWorkbenchShell>
  )
}
