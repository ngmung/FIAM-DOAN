import { Phone, Mail, MoreVertical, Loader2, X } from "lucide-react"
import { useCallback, useEffect, useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import { useTopRisk, useCreateCustomTask } from "@/hooks/useDashboard"
import type { TopRiskCustomer } from "@/types/dashboard"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Button } from "@/components/ui/button"
import { dispatchCopilotPrefill } from "@/lib/copilotPrefill"

function fmtVND(value: number) {
  if (!value || value === 0) return "0"
  const abs = Math.abs(value)
  const sign = value < 0 ? "-" : ""
  return sign + abs.toLocaleString("vi-VN")
}

function fmtTy(value: number) {
  if (!value) return "0"
  if (Math.abs(value) >= 1e9) return `${(value / 1e9).toFixed(2)} tỷ`
  return `${(value / 1e6).toFixed(0)} triệu`
}

function openMailtoCustomer(name: string) {
  const subject = encodeURIComponent(`Nhắc nợ / xử lý công nợ – ${name}`)
  const body = encodeURIComponent(
    `Kính gửi Anh/Chị,\n\nLiên quan khách hàng: ${name}\n\nTrân trọng,`
  )
  window.location.href = `mailto:?subject=${subject}&body=${body}`
}

async function copyLine(label: string, text: string) {
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    window.prompt(`${label} — sao chép thủ công:`, text)
  }
}

/** Một dòng giải thích rủi ro cho list view */
function explainMini(c: TopRiskCustomer): string {
  const bits: string[] = []
  const ratio = c.total_debt > 0 ? c.overdue_debt / c.total_debt : 0
  if (c.overdue_debt > 0) bits.push("quá hạn > 30 ngày (theo mart)")
  if (ratio >= 0.35) bits.push("quá hạn chiếm tỷ trọng lớn trên tổng nợ")
  if (c.risk_score >= 90) bits.push("risk score rất cao")
  if (c.risk_score >= 70 && bits.length < 3) bits.push("tỷ lệ thanh toán thấp hơn nhóm khách sạch")
  if (bits.length === 0) bits.push("tích lũy nợ và điểm rủi ro theo mô hình mart")
  return `Lý do: ${bits.slice(0, 3).join(", ")}.`
}

function RiskProfileModal({
  customer,
  onClose,
  isSaving,
  onAssignAccounting,
  onMarkWatch,
  onAskCopilot,
}: {
  customer: TopRiskCustomer
  onClose: () => void
  isSaving?: boolean
  onAssignAccounting: () => void
  onMarkWatch: () => void
  onAskCopilot: () => void
}) {
  const total = customer.total_debt
  const overdue = customer.overdue_debt
  const overdueShare = total > 0 ? (overdue / total) * 100 : 0

  const whyBullets = [
    overdueShare > 0
      ? `Công nợ quá hạn chiếm ${overdueShare.toFixed(1)}% tổng công nợ.`
      : "Không ghi nhận số dư quá hạn tại bản mart mới nhất.",
    overdue > 0
      ? "Có hóa đơn / khoản phải thu quá hạn trên 30 ngày (theo quy tắc mart)."
      : "Theo dõi thêm biến động thanh toán các kỳ tới.",
    "Lịch sử thanh toán chậm trong các kỳ gần nhất (suy luận từ risk score và nợ tích lũy).",
  ]

  const recommends = [
    "Gọi nhắc nợ trong 24 giờ.",
    "Gửi email xác nhận kế hoạch thanh toán.",
    "Tạm dừng gia hạn hạn mức tín dụng nếu chưa phản hồi.",
  ]

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [onClose])

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/45"
      role="dialog"
      aria-modal="true"
      aria-labelledby="risk-profile-title"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-xl border border-gray-200 shadow-xl max-w-lg w-full max-h-[90vh] overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="sticky top-0 flex items-start justify-between gap-3 px-5 py-4 border-b border-gray-100 bg-white">
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wide text-blue-600">
              Hồ sơ rủi ro khách hàng
            </p>
            <h2 id="risk-profile-title" className="text-lg font-bold text-gray-900 mt-1">
              {customer.name}
            </h2>
            <p className="text-xs text-gray-500 mt-0.5">
              Mã: {customer.customer_id} · Tổng nợ: {fmtTy(total)} · Quá hạn: {fmtTy(overdue)} · Risk{" "}
              {customer.risk_score}
            </p>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="icon-xs"
            className="rounded-lg shrink-0"
            onClick={onClose}
            aria-label="Đóng"
          >
            <X className="w-4 h-4" />
          </Button>
        </div>

        <div className="px-5 py-4 space-y-5 text-sm">
          <section>
            <h4 className="text-xs font-bold text-gray-900 uppercase tracking-wide mb-2">
              1. Vì sao rủi ro cao?
            </h4>
            <ul className="list-disc pl-5 space-y-1 text-xs text-gray-700">
              {whyBullets.map((t, i) => (
                <li key={i}>{t}</li>
              ))}
            </ul>
          </section>

          <section>
            <h4 className="text-xs font-bold text-gray-900 uppercase tracking-wide mb-2">
              2. Hệ thống khuyến nghị gì?
            </h4>
            <ul className="list-disc pl-5 space-y-1 text-xs text-gray-700">
              {recommends.map((t, i) => (
                <li key={i}>{t}</li>
              ))}
            </ul>
          </section>

          <section>
            <h4 className="text-xs font-bold text-gray-900 uppercase tracking-wide mb-2">
              3. Hành động nhanh
            </h4>
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="xs"
                disabled={isSaving}
                className="text-[11px] normal-case tracking-normal font-medium"
                onClick={onAssignAccounting}
              >
                Giao kế toán
              </Button>
              <Button
                type="button"
                variant="outline"
                size="xs"
                className="text-[11px] normal-case tracking-normal font-medium"
                onClick={() => openMailtoCustomer(customer.name)}
              >
                Tạo email nhắc nợ
              </Button>
              <Button
                type="button"
                variant="outline"
                size="xs"
                className="text-[11px] normal-case tracking-normal font-medium border-violet-200 text-violet-800"
                onClick={onAskCopilot}
              >
                Hỏi Copilot về KH này
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="xs"
                disabled={isSaving}
                className="text-[11px] normal-case tracking-normal font-medium"
                onClick={onMarkWatch}
              >
                Đánh dấu theo dõi
              </Button>
            </div>
          </section>
        </div>
      </div>
    </div>
  )
}

type Props = {
  /** Mặc định 10 — đồng bộ cache với Command Center */
  limit?: number
}

export default function TopRiskCustomers({ limit = 10 }: Props) {
  const { data: customers, isLoading, isPending, isError } = useTopRisk(limit)
  const navigate = useNavigate()
  const [selected, setSelected] = useState<TopRiskCustomer | null>(null)
  const closeModal = useCallback(() => setSelected(null), [])
  const createTask = useCreateCustomTask()
  const [taskHint, setTaskHint] = useState<string | null>(null)

  return (
    <div className="bg-white rounded-xl border border-gray-200 p-5">
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-base font-semibold text-gray-900">
          Top {limit} khách hàng rủi ro cao
        </h3>
        <Link to="/admin/risk-customers" className="text-sm font-medium text-blue-600 hover:text-blue-700">
          Xem tất cả →
        </Link>
      </div>

      {taskHint ? (
        <p className="mb-3 text-xs text-emerald-800 bg-emerald-50 border border-emerald-100 rounded-lg px-3 py-2">
          {taskHint}
        </p>
      ) : null}

      {selected ? (
        <RiskProfileModal
          customer={selected}
          onClose={closeModal}
          isSaving={createTask.isPending}
          onAskCopilot={() => {
            const c = selected
            if (!c) return
            dispatchCopilotPrefill(
              `Phân tích rủi ro khách hàng ${c.name} (mã ${c.customer_id}), gợi ý hành động cụ thể.`
            )
            closeModal()
          }}
          onAssignAccounting={() => {
            setTaskHint(null)
            const c = selected
            createTask.mutate(
              {
                title: `Giao kế toán xử lý thu hồi — ${c.name}`,
                customer_name: c.name,
                amount: fmtTy(c.total_debt),
                priority: "Cao",
                reason: `Risk ${c.risk_score}/100, quá hạn (ước tính) ${fmtTy(c.overdue_debt)} — từ hồ sơ rủi ro.`,
                icon: "alert-circle",
              },
              {
                onSuccess: () => setTaskHint("Đã tạo việc trên server — xem “Việc cần làm hôm nay”."),
                onError: () => window.alert("Không tạo được việc — kiểm tra đăng nhập/API."),
              }
            )
          }}
          onMarkWatch={() => {
            setTaskHint(null)
            const c = selected
            createTask.mutate(
              {
                title: `Theo dõi đặc biệt — ${c.name}`,
                customer_name: c.name,
                amount: fmtTy(c.overdue_debt),
                priority: "Trung bình",
                reason: `Theo dõi rủi ro khách ${c.customer_id} — risk ${c.risk_score}.`,
                icon: "file-text",
              },
              {
                onSuccess: () => setTaskHint("Đã ghi nhận việc theo dõi."),
                onError: () => window.alert("Không tạo được việc — kiểm tra đăng nhập/API."),
              }
            )
          }}
        />
      ) : null}

      { (isLoading || isPending) && (
        <div className="flex items-center justify-center py-8">
          <Loader2 className="w-5 h-5 text-blue-600 animate-spin" />
          <span className="ml-2 text-sm text-gray-500">Đang tải...</span>
        </div>
      )}

      {isError && (
        <div className="py-6 text-center text-sm text-rose-600">Không thể tải danh sách khách hàng</div>
      )}

      {!isLoading && !isPending && !isError && (!customers || customers.length === 0) && (
        <div className="py-6 text-center text-sm text-gray-500">Chưa có dữ liệu khách hàng</div>
      )}

      {!isLoading && !isPending && !isError && customers && customers.length > 0 && (
        <div className="overflow-x-auto space-y-2">
          {customers.map((customer) => (
            <div
              key={customer.customer_id}
              role="button"
              tabIndex={0}
              onClick={() => {
                setSelected(customer)
                dispatchCopilotPrefill(
                  `Phân tích rủi ro khách hàng ${customer.name} (mã ${customer.customer_id}).`
                )
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  setSelected(customer)
                  dispatchCopilotPrefill(
                    `Phân tích rủi ro khách hàng ${customer.name} (mã ${customer.customer_id}).`
                  )
                }
              }}
              className="rounded-lg border border-gray-100 bg-gray-50/50 hover:bg-white hover:border-gray-200 transition-colors px-3 py-2.5 cursor-pointer text-left"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-[10px] font-bold text-gray-400 w-4">{customer.rank}</span>
                    <span className="text-sm font-semibold text-gray-900 line-clamp-2">
                      {customer.name}
                    </span>
                  </div>
                  <p className="text-[11px] text-gray-600 mt-1">
                    Công nợ quá hạn {fmtVND(customer.overdue_debt)} · Risk {customer.risk_score}
                  </p>
                  <p className="text-[10px] text-slate-600 mt-1 leading-snug">{explainMini(customer)}</p>
                </div>
                <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
                  <button
                    type="button"
                    className="w-8 h-8 rounded-md hover:bg-blue-100 text-gray-500 hover:text-blue-600 flex items-center justify-center"
                    title="Sao chép mã KH"
                    onClick={() => void copyLine("Mã KH", customer.customer_id)}
                  >
                    <Phone className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    className="w-8 h-8 rounded-md hover:bg-blue-100 text-gray-500 hover:text-blue-600 flex items-center justify-center"
                    title="Email nhắc nợ"
                    onClick={() => openMailtoCustomer(customer.name)}
                  >
                    <Mail className="w-3.5 h-3.5" />
                  </button>
                  <DropdownMenu>
                    <DropdownMenuTrigger asChild>
                      <button
                        type="button"
                        className="w-8 h-8 rounded-md hover:bg-gray-100 text-gray-400 flex items-center justify-center"
                      >
                        <MoreVertical className="w-3.5 h-3.5" />
                      </button>
                    </DropdownMenuTrigger>
                    <DropdownMenuContent align="end" className="w-48">
                      <DropdownMenuItem onClick={() => void copyLine("Tên KH", customer.name)}>
                        Sao chép tên
                      </DropdownMenuItem>
                      <DropdownMenuItem
                        onClick={() =>
                          navigate(`/admin/risk-customers?q=${encodeURIComponent(customer.name)}`)
                        }
                      >
                        Tìm trong danh sách
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
