import { Loader2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import type { UploadPreviewResult } from "@/lib/uploadPreview"

type Props = {
  preview: UploadPreviewResult | null
  previewLoading: boolean
  previewErr: string | null
  hasDraft: boolean
  showSparsePreviewCols: boolean
  onToggleSparsePreviewCols: () => void
}

export function ValidationSummaryCard({
  preview, previewLoading, previewErr, hasDraft,
  showSparsePreviewCols, onToggleSparsePreviewCols,
}: Props) {
  if (!hasDraft) {
    return (
      <div className="rounded-xl border border-dashed border-gray-200 bg-gray-50/50 p-6 text-center text-sm text-gray-400">
        Chọn tệp để xem kết quả kiểm tra dữ liệu.
      </div>
    )
  }

  if (previewLoading) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-gray-200 bg-white p-6 text-sm text-gray-500 shadow-sm">
        <Loader2 className="h-4 w-4 animate-spin text-violet-600" />
        Đang đọc dữ liệu…
      </div>
    )
  }

  if (previewErr) {
    return (
      <div className="rounded-xl border border-red-200 bg-red-50/80 p-4 text-sm text-red-700">
        {previewErr}
      </div>
    )
  }

  if (!preview) return null

  const hiddenCount = preview.hiddenSparseLabels?.length ?? 0

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm space-y-3">
      <h3 className="text-sm font-bold text-gray-900">Kết quả kiểm tra</h3>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div className="rounded-lg border border-emerald-100 bg-emerald-50/80 px-3 py-2.5">
          <p className="text-[10px] font-bold uppercase text-emerald-800">Sạch</p>
          <p className="text-lg font-bold text-emerald-900 tabular-nums">{preview.validRows.toLocaleString("vi-VN")}</p>
        </div>
        <div className="rounded-lg border border-amber-100 bg-amber-50/80 px-3 py-2.5">
          <p className="text-[10px] font-bold uppercase text-amber-900">Cảnh báo</p>
          <p className="text-lg font-bold text-amber-950 tabular-nums">{preview.warnRows.toLocaleString("vi-VN")}</p>
        </div>
        <div className="rounded-lg border border-red-100 bg-red-50/80 px-3 py-2.5">
          <p className="text-[10px] font-bold uppercase text-red-900">Lỗi</p>
          <p className="text-lg font-bold text-red-950 tabular-nums">{preview.errRows.toLocaleString("vi-VN")}</p>
        </div>
        <div className="rounded-lg border border-sky-100 bg-sky-50/80 px-3 py-2.5">
          <p className="text-[10px] font-bold uppercase text-sky-900">Khả dụng</p>
          <p className="text-lg font-bold text-sky-950 tabular-nums">{preview.rowHealthPct}%</p>
        </div>
      </div>
      {hiddenCount > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-violet-50 bg-violet-50/40 px-3 py-2 text-[11px] text-violet-950/90">
          <span>Đã ẩn {hiddenCount} cột trống / phụ.</span>
          <Button type="button" variant="outline" size="sm" className="h-7 border-violet-200 bg-white text-xs"
            onClick={onToggleSparsePreviewCols}>
            {showSparsePreviewCols ? "Chỉ hiện cột chính" : "Hiện cột đã ẩn"}
          </Button>
        </div>
      )}
      <p className="rounded-lg border border-gray-100 bg-gray-50/80 px-3 py-2 text-[11px] text-gray-600 leading-snug">
        <span className="font-semibold text-gray-800">Chất lượng tuyệt đối: </span>
        {preview.strictQualityPct}% — dòng hoàn toàn không có cảnh báo hay lỗi.
      </p>
    </div>
  )
}
