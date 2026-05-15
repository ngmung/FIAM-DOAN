import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

type Props = {
  step: number
  title: string
  /** Nếu có, hiển thị cạnh tiêu đề (vd. bước 5 dùng ô vuông trong mock) */
  badgeVariant?: "circle" | "square"
  /** Tiêu đề lớn hơn (màn phân tích doanh thu) */
  emphaticTitle?: boolean
  /** Ẩn badge số — dùng khi trang gọi theo tên nghiệp vụ (vd. Follow-up) thay vì “bước” trong chuỗi phân tích */
  hideStepBadge?: boolean
}

export function AnalysisStepTitle({
  step,
  title,
  badgeVariant = "circle",
  emphaticTitle = false,
  hideStepBadge = false,
}: Props): ReactNode {
  const badgeBase =
    badgeVariant === "square"
      ? "flex size-9 shrink-0 items-center justify-center rounded-md bg-violet-600 text-sm font-bold text-white shadow-sm"
      : "flex size-10 shrink-0 items-center justify-center rounded-full bg-violet-600 text-sm font-bold text-white shadow-sm"

  return (
    <div className="flex items-center gap-3 min-w-0">
      {!hideStepBadge ? (
        <span className={badgeBase} aria-hidden>
          {step}
        </span>
      ) : null}
      <span
        className={cn(
          "truncate font-semibold text-gray-900 tracking-tight",
          emphaticTitle && "text-xl sm:text-2xl font-bold"
        )}
      >
        {title}
      </span>
    </div>
  )
}
