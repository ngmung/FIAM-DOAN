import { Mail, MoreVertical, Loader2, X, ArrowUpRight } from "lucide-react"
import { useCallback, useEffect, useState } from "react"
import { Link, useNavigate } from "react-router-dom"
import { useTopRisk, useCreateCustomTask } from "@/hooks/useDashboard"
import type { TopRiskCustomer } from "@/types/dashboard"
import EarlyWarningExplainabilityCard from "@/components/dashboard/EarlyWarningExplainabilityCard"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Button } from "@/components/ui/button"
import { dispatchCopilotPrefill } from "@/lib/copilotPrefill"
import { cn } from "@/lib/utils"

function fmtTy(value: number) {
  if (!value) return "0"
  if (Math.abs(value) >= 1e9) return `${(value / 1e9).toFixed(2)} tỷ`
  return `${(value / 1e6).toFixed(0)} tr`
}

function openMailtoCustomer(name: string) {
  const subject = encodeURIComponent(`[FIAM] Risk Alert — ${name}`)
  const body = encodeURIComponent(
    `Kính gửi Anh/Chị,\n\nLiên quan phân tích rủi ro khách hàng: ${name}\n\nTrân trọng,`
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

function getRiskLevel(score: number): { label: string; cls: string; dot: string } {
  if (score >= 85) return { label: "Rất cao", cls: "bg-rose-100 text-rose-700 border-rose-200", dot: "bg-rose-500" }
  if (score >= 65) return { label: "Cao", cls: "bg-orange-100 text-orange-700 border-orange-200", dot: "bg-orange-500" }
  if (score >= 35) return { label: "Trung bình", cls: "bg-amber-100 text-amber-700 border-amber-200", dot: "bg-amber-500" }
  return { label: "Thấp", cls: "bg-emerald-100 text-emerald-700 border-emerald-200", dot: "bg-emerald-500" }
}

function getRiskAction(score: number): string {
  if (score >= 85) return "Cần xử lý ngay"
  if (score >= 65) return "Ưu tiên cao"
  if (score >= 35) return "Theo dõi"
  return "Giám sát"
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
  const risk = getRiskLevel(customer.risk_score)
  const dataWarning = customer.data_quality_warning ?? null
  const total = dataWarning ? 0 : customer.total_debt
  const overdue = dataWarning ? 0 : (customer.overdue_debt ?? 0)
  const overdueShare = total > 0 ? (overdue / total) * 100 : 0

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose()
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [onClose])

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="risk-profile-title"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-2xl border border-gray-100 shadow-2xl max-w-lg w-full max-h-[90vh] overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="sticky top-0 flex items-start justify-between gap-3 px-5 py-4 border-b border-gray-100 bg-white rounded-t-2xl">
          <div>
            <div className="flex items-center gap-2 mb-1">
              <span
                className={cn(
                  "inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-full border",
                  risk.cls
                )}
              >
                <span className={cn("w-1.5 h-1.5 rounded-full", risk.dot)} />
                Rủi ro {risk.label}
              </span>
              <span className="text-[10px] font-bold text-indigo-600 uppercase tracking-wide">
                Hồ sơ rủi ro
              </span>
            </div>
            <h2 id="risk-profile-title" className="text-lg font-bold text-gray-900">
              {customer.name}
            </h2>
            <p className="text-xs text-gray-500 mt-0.5">
              Mã: {customer.customer_id}
              {" · "}
              {dataWarning
                ? <span className="text-amber-600 font-semibold">Số liệu cần kiểm tra</span>
                : <>Dư nợ: {fmtTy(total)}</>
              }
              {" · "}Rủi ro thu hồi: {customer.risk_score}/100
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

        {/* Data quality warning banner */}
        {dataWarning && (
          <div className="mx-5 mt-3 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2">
            <span className="text-amber-500 text-sm shrink-0">⚠</span>
            <p className="text-[11px] text-amber-800 leading-relaxed">
              <strong>Số liệu cần kiểm tra:</strong> Chưa xác minh được số liệu dư nợ khách hàng này. Vui lòng kiểm tra lại nguồn dữ liệu trước khi sử dụng.
            </p>
          </div>
        )}

        {/* Risk score bar */}
        <div className="px-5 pt-4">
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-xs font-medium text-gray-600">Rủi ro thu hồi hiện tại</span>
            <span className="text-sm font-bold text-gray-900">{customer.risk_score}/100</span>
          </div>
          <div className="h-2 bg-gray-100 rounded-full overflow-hidden">
            <div
              className={cn(
                "h-full rounded-full transition-all",
                customer.risk_score >= 85
                  ? "bg-gradient-to-r from-rose-500 to-rose-600"
                  : customer.risk_score >= 65
                    ? "bg-gradient-to-r from-orange-500 to-amber-500"
                    : "bg-gradient-to-r from-amber-400 to-yellow-500"
              )}
              style={{ width: `${customer.risk_score}%` }}
            />
          </div>
          {overdueShare > 0 && overdueShare < 100 && (
            <p className="text-[11px] text-gray-500 mt-1.5">
              Dư nợ quá hạn: {overdueShare.toFixed(1)}% dư nợ khách hàng
            </p>
          )}
        </div>

        <div className="px-5 py-4 space-y-4 text-sm">
          {/* SHAP explainability card — shown for high/medium risk */}
          {customer.risk_score >= 35 && (
            <EarlyWarningExplainabilityCard
              customerId={customer.customer_id}
              className="border-0 rounded-lg bg-gray-50/80 -mx-1"
            />
          )}

          <section>
            <h4 className="text-xs font-bold text-gray-900 uppercase tracking-wide mb-2">
              Hành động ưu tiên
            </h4>
            {(customer as { suggestions?: string[]; ai_suggestions?: string[]; recommended_actions?: string[] }).suggestions?.length ||
             (customer as { suggestions?: string[]; ai_suggestions?: string[]; recommended_actions?: string[] }).ai_suggestions?.length ||
             (customer as { suggestions?: string[]; ai_suggestions?: string[]; recommended_actions?: string[] }).recommended_actions?.length ? (
              <ul className="space-y-1.5">
                {(
                  (customer as { suggestions?: string[]; ai_suggestions?: string[]; recommended_actions?: string[] }).suggestions ??
                  (customer as { suggestions?: string[]; ai_suggestions?: string[]; recommended_actions?: string[] }).ai_suggestions ??
                  (customer as { suggestions?: string[]; ai_suggestions?: string[]; recommended_actions?: string[] }).recommended_actions ??
                  []
                ).map((t: string, i: number) => (
                  <li key={i} className="flex gap-2 text-xs text-gray-700">
                    <span className="text-indigo-500 shrink-0 font-bold">{i + 1}.</span>
                    {t}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-gray-400 italic">Chưa có khuyến nghị chi tiết cho khách hàng này.</p>
            )}
          </section>

          <div className="flex flex-wrap gap-2 pt-2 border-t border-gray-100">
            <Button
              type="button"
              size="xs"
              disabled={isSaving}
              className="text-[11px] normal-case tracking-normal font-medium bg-gradient-to-r from-violet-600 to-indigo-600 hover:from-violet-700 hover:to-indigo-700 border-0"
              onClick={onAssignAccounting}
            >
              Giao xử lý
            </Button>
            <Button
              type="button"
              variant="outline"
              size="xs"
              className="text-[11px] normal-case tracking-normal font-medium"
              onClick={() => openMailtoCustomer(customer.name)}
            >
              Gửi email
            </Button>
            <Button
              type="button"
              variant="outline"
              size="xs"
              className="text-[11px] normal-case tracking-normal font-medium border-violet-200 text-violet-700"
              onClick={onAskCopilot}
            >
              Hỏi AI Copilot
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="xs"
              disabled={isSaving}
              className="text-[11px] normal-case tracking-normal font-medium"
              onClick={onMarkWatch}
            >
              Theo dõi
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}

type Props = {
  limit?: number
}

export default function TopRiskCustomers({ limit = 10 }: Props) {
  const { data: customers, isLoading, isPending, isError } = useTopRisk(limit)
  const navigate = useNavigate()
  const [selected, setSelected] = useState<TopRiskCustomer | null>(null)
  const closeModal = useCallback(() => setSelected(null), [])
  const createTask = useCreateCustomTask()
  const [taskHint, setTaskHint] = useState<string | null>(null)

  const display = customers?.slice(0, 5)

  return (
    <div className="bg-white rounded-2xl border border-gray-100 shadow-sm overflow-hidden">
      {/* Header */}
      <div className="px-5 pt-5 pb-4 border-b border-gray-50">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-gray-900">Khách hàng rủi ro cao nhất</h3>
            <p className="text-[11px] text-gray-400 mt-0.5">
              {limit} khách hàng có rủi ro thu hồi hiện tại cao nhất
            </p>
          </div>
          <Link
            to="/admin/risk-customers"
            className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700"
          >
            Xem tất cả <ArrowUpRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      </div>

      {taskHint ? (
        <div className="mx-5 mt-3 text-xs text-emerald-800 bg-emerald-50 border border-emerald-100 rounded-xl px-3 py-2">
          {taskHint}
        </div>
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
                title: `Xử lý rủi ro — ${c.name}`,
                customer_name: c.name,
                amount: fmtTy(c.total_debt),
                priority: "Cao",
                reason: `Risk Score ${c.risk_score}/100 — Revenue Impact ${fmtTy(c.total_debt)}.`,
                icon: "alert-circle",
              },
              {
                onSuccess: () =>
                  setTaskHint('Đã tạo task — xem mục "Việc cần làm hôm nay".'),
                onError: () => window.alert("Không tạo được task — kiểm tra đăng nhập/API."),
              }
            )
          }}
          onMarkWatch={() => {
            setTaskHint(null)
            const c = selected
            createTask.mutate(
              {
                title: `Theo dõi rủi ro — ${c.name}`,
                customer_name: c.name,
                amount: fmtTy(c.overdue_debt ?? 0),
                priority: "Trung bình",
                reason: `Theo dõi khách hàng ${c.customer_id} — Risk ${c.risk_score}.`,
                icon: "file-text",
              },
              {
                onSuccess: () => setTaskHint("Đã ghi nhận theo dõi."),
                onError: () => window.alert("Không tạo được task — kiểm tra đăng nhập/API."),
              }
            )
          }}
        />
      ) : null}

      {(isLoading || isPending) && (
        <div className="flex items-center justify-center py-10">
          <Loader2 className="w-5 h-5 text-indigo-600 animate-spin" />
          <span className="ml-2 text-sm text-gray-500">Đang tải...</span>
        </div>
      )}

      {isError && (
        <div className="py-8 text-center text-sm text-rose-500">
          Không thể tải danh sách khách hàng
        </div>
      )}

      {!isLoading && !isPending && !isError && (!customers || customers.length === 0) && (
        <div className="py-8 text-center text-sm text-gray-400">Chưa có dữ liệu</div>
      )}

      {!isLoading && !isPending && !isError && display && display.length > 0 && (
        <>
          {/* Table header */}
          <div className="grid grid-cols-[auto_1fr_auto_auto_auto] gap-x-3 px-5 py-2.5 border-b border-gray-50">
            <span className="text-[10px] font-bold uppercase tracking-wider text-gray-400">#</span>
            <span className="text-[10px] font-bold uppercase tracking-wider text-gray-400">
              Khách hàng
            </span>
            <span className="text-[10px] font-bold uppercase tracking-wider text-gray-400 text-right">
              Rủi ro thu hồi
            </span>
            <span className="text-[10px] font-bold uppercase tracking-wider text-gray-400 text-right">
              Dư nợ
            </span>
            <span className="text-[10px] font-bold uppercase tracking-wider text-gray-400 text-center">
              Hành động
            </span>
          </div>

          {/* Table rows */}
          <div className="divide-y divide-gray-50">
            {display.map((customer) => {
              const risk = getRiskLevel(customer.risk_score)
              const actionLabel = getRiskAction(customer.risk_score)
              return (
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
                    }
                  }}
                  className="grid grid-cols-[auto_1fr_auto_auto_auto] gap-x-3 items-center px-5 py-3 hover:bg-gray-50/70 cursor-pointer transition-colors text-left"
                >
                  {/* Rank */}
                  <span className="text-[11px] font-black text-gray-300 w-4 text-center">
                    {customer.rank}
                  </span>

                  {/* Name + ID */}
                  <div className="min-w-0">
                    <p className="text-sm font-semibold text-gray-900 truncate">{customer.name}</p>
                    <p className="text-[10px] text-gray-400">{customer.customer_id}</p>
                  </div>

                  {/* Risk badge */}
                  <div className="flex flex-col items-end gap-1">
                    <span
                      className={cn(
                        "inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-full border",
                        risk.cls
                      )}
                    >
                      <span className={cn("w-1.5 h-1.5 rounded-full", risk.dot)} />
                      {customer.risk_score}
                    </span>
                  </div>

                  {/* Dư nợ */}
                  <div className="text-right">
                    {customer.data_quality_warning ? (
                      <p className="text-[10px] font-semibold text-amber-600 whitespace-nowrap">
                        Số liệu cần kiểm tra
                      </p>
                    ) : (
                      <>
                        <p className="text-xs font-semibold text-gray-800 tabular-nums">
                          {fmtTy(customer.total_debt)}
                        </p>
                        <p className="text-[10px] text-gray-400">dư nợ</p>
                      </>
                    )}
                  </div>

                  {/* AI action label + actions */}
                  <div
                    className="flex items-center gap-1"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <span className="text-[10px] font-semibold text-indigo-600 whitespace-nowrap">
                      {actionLabel}
                    </span>
                    <button
                      type="button"
                      className="w-7 h-7 rounded-lg hover:bg-indigo-50 text-gray-400 hover:text-indigo-600 flex items-center justify-center transition-colors ml-1"
                      title="Gửi email"
                      onClick={() => openMailtoCustomer(customer.name)}
                    >
                      <Mail className="w-3.5 h-3.5" />
                    </button>
                    <DropdownMenu>
                      <DropdownMenuTrigger asChild>
                        <button
                          type="button"
                          className="w-7 h-7 rounded-lg hover:bg-gray-100 text-gray-400 flex items-center justify-center"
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
                            navigate(
                              `/admin/risk-customers?q=${encodeURIComponent(customer.name)}`
                            )
                          }
                        >
                          Phân tích chi tiết
                        </DropdownMenuItem>
                        <DropdownMenuItem
                          onClick={() => {
                            dispatchCopilotPrefill(
                              `Phân tích rủi ro khách hàng ${customer.name} (mã ${customer.customer_id}).`
                            )
                          }}
                        >
                          Hỏi AI Copilot
                        </DropdownMenuItem>
                      </DropdownMenuContent>
                    </DropdownMenu>
                  </div>
                </div>
              )
            })}
          </div>
        </>
      )}
    </div>
  )
}
