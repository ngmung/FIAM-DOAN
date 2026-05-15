import { AlertTriangle, Building2 } from "lucide-react"
import { cn } from "@/lib/utils"

type Props = {
  companyName?: string | null
  companyId?: string | null
  className?: string
}

/**
 * Nhắc rõ upload / pipeline gắn với một tenant (company_id) để tránh hiểu nhầm «chỉ là upload chung».
 */
export function WorkspaceScopeBanner({ companyName, companyId, className }: Props) {
  const id = companyId != null ? String(companyId).trim() : ""
  if (!id) {
    return (
      <div
        className={cn(
          "flex gap-3 rounded-xl border border-amber-200 bg-amber-50/95 px-4 py-3 text-sm text-amber-950",
          className
        )}
        role="status"
      >
        <AlertTriangle className="size-5 shrink-0 text-amber-600 mt-0.5" aria-hidden />
        <div className="min-w-0 space-y-1">
          <p className="font-semibold text-amber-950">Chưa có mã công ty trên phiên đăng nhập</p>
          <p className="text-xs text-amber-900/90 leading-relaxed">
            Khi chưa gán <span className="font-mono font-semibold">company_id</span>, hệ thống không biết
            lưu file vào tenant nào — cần quản trị gán doanh nghiệp trước khi upload.
          </p>
        </div>
      </div>
    )
  }

  const name =
    companyName != null && String(companyName).trim() !== ""
      ? String(companyName).trim()
      : null

  return (
    <div
      className={cn(
        "flex gap-3 rounded-xl border border-violet-200/80 bg-gradient-to-r from-violet-50/90 to-white px-4 py-3 text-sm text-gray-900 shadow-sm",
        className
      )}
    >
      <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-violet-100 text-violet-800">
        <Building2 className="size-5" aria-hidden />
      </div>
      <div className="min-w-0 space-y-1">
        <p className="text-[11px] font-bold uppercase tracking-wide text-violet-800">
          Phạm vi doanh nghiệp (workspace)
        </p>
        <p className="text-sm text-gray-800 leading-snug">
          {name ? (
            <>
              <span className="font-semibold text-gray-900">{name}</span>
              <span className="text-gray-400 mx-1">·</span>
            </>
          ) : null}
          <span className="text-gray-600">Mã tenant:</span>{" "}
          <code className="rounded bg-white/90 px-1.5 py-0.5 text-[12px] font-mono font-semibold text-violet-900 border border-violet-100">
            {id}
          </code>
        </p>
        <p className="text-[11px] text-gray-600 leading-relaxed">
          File tải lên và mart phân tích chỉ thuộc công ty này; không dùng chung với tài khoản hay doanh
          nghiệp khác.
        </p>
      </div>
    </div>
  )
}
