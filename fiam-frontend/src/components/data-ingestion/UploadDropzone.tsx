import { CloudUpload, FileSpreadsheet, X } from "lucide-react"
import type { DragEvent, RefObject } from "react"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"

export type QueuedFileMeta = {
  id: string
  name: string
  sizeLabel: string
  status: "draft" | "received"
}

type Props = {
  inputId: string
  inputRef: RefObject<HTMLInputElement | null>
  isDragging: boolean
  primaryDraft: QueuedFileMeta | undefined
  draftCount: number
  disabled?: boolean
  onDrop: (e: DragEvent<HTMLDivElement>) => void
  onDragOver: () => void
  onDragLeave: () => void
  onChange: (files: FileList | null) => void
  onPickFiles: () => void
  onRemove: (id: string) => void
}

export function UploadDropzone({
  inputId, inputRef, isDragging, primaryDraft, draftCount,
  disabled, onDrop, onDragOver, onDragLeave, onChange, onPickFiles, onRemove,
}: Props) {
  return (
    <div className="space-y-3">
      <input
        id={inputId}
        ref={inputRef}
        type="file"
        accept=".csv,.xlsx,.xls"
        multiple
        className="sr-only"
        onChange={(e) => { onChange(e.target.files); e.target.value = "" }}
      />
      <div
        onDragOver={(e) => { e.preventDefault(); onDragOver() }}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
        className={cn(
          "cursor-pointer rounded-2xl border-2 border-dashed px-6 py-12 text-center transition-all select-none",
          isDragging ? "border-violet-400 bg-violet-50/60" : "border-gray-200 bg-gray-50/50 hover:border-violet-300 hover:bg-violet-50/20",
          disabled && "pointer-events-none opacity-50"
        )}
        onClick={() => !disabled && onPickFiles()}
        role="button"
        tabIndex={disabled ? -1 : 0}
        onKeyDown={(e) => e.key === "Enter" && !disabled && onPickFiles()}
      >
        <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-violet-500 to-blue-600 shadow-lg shadow-violet-500/25">
          <CloudUpload className="h-7 w-7 text-white" />
        </div>
        <p className="mt-4 text-base font-bold text-gray-900">Kéo thả tệp vào đây</p>
        <p className="mt-1 text-sm text-gray-500">hoặc bấm để chọn tệp từ máy</p>
        <p className="mt-2 text-xs text-gray-400">Hỗ trợ .xlsx, .xls, .csv · tối đa 50 MB mỗi tệp</p>
        <Button
          type="button"
          className="mt-5 bg-violet-600 hover:bg-violet-700 text-white rounded-xl normal-case tracking-normal font-semibold"
          onClick={(e) => { e.stopPropagation(); !disabled && onPickFiles() }}
          disabled={disabled}
        >
          Chọn file từ máy
        </Button>
      </div>

      {primaryDraft && (
        <div className="flex items-center gap-3 rounded-xl border border-emerald-200 bg-emerald-50/80 px-4 py-3">
          <FileSpreadsheet className="h-8 w-8 shrink-0 text-emerald-600" />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold text-gray-900">{primaryDraft.name}</p>
            <p className="text-xs text-gray-500">
              {primaryDraft.sizeLabel}
              {draftCount > 1 && <span className="ml-1.5 text-amber-700">+ {draftCount - 1} tệp khác</span>}
            </p>
          </div>
          <button
            type="button"
            className="shrink-0 rounded-lg p-1.5 text-gray-400 hover:bg-red-50 hover:text-red-600 transition-colors"
            onClick={() => onRemove(primaryDraft.id)}
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}
    </div>
  )
}
