import { useState } from "react"
import { ChevronDown, SlidersHorizontal } from "lucide-react"
import { Button } from "@/components/ui/button"
import { PERIOD_OPTS, type AnalysisPeriodLabel } from "./analysisPeriod"

export type { AnalysisPeriodLabel }

type Props = {
  period?: AnalysisPeriodLabel
  onPeriodChange?: (p: AnalysisPeriodLabel) => void
  /** Chuỗi hiển thị khoảng ngày (từ mart hoặc cố định) */
  dateRangeLabel?: string | null
  /** Dropdown phụ: nhóm KH, trạng thái... */
  extraSelect?: {
    value: string
    onChange: (v: string) => void
    options: { value: string; label: string }[]
  }
  onFilterClick?: () => void
}

export function AnalysisToolbar({
  period = "6 tháng gần nhất",
  onPeriodChange,
  dateRangeLabel,
  extraSelect,
  onFilterClick,
}: Props) {
  const [open, setOpen] = useState(false)

  return (
    <div className="flex flex-wrap items-center gap-2">
      {dateRangeLabel ? (
        <span className="hidden sm:inline rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-[11px] font-medium text-gray-600 shadow-sm tabular-nums">
          {dateRangeLabel}
        </span>
      ) : null}

      {extraSelect ? (
        <select
          value={extraSelect.value}
          onChange={(e) => extraSelect.onChange(e.target.value)}
          className="rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-xs font-medium text-gray-700 shadow-sm"
        >
          {extraSelect.options.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      ) : null}

      <div className="relative">
        <button
          type="button"
          onClick={() => setOpen(!open)}
          className="flex items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-xs font-medium text-gray-700 shadow-sm hover:bg-gray-50"
        >
          {period}
          <ChevronDown className="size-3.5 opacity-70" />
        </button>
        {open ? (
          <>
            <button
              type="button"
              className="fixed inset-0 z-10 cursor-default bg-transparent"
              aria-label="Đóng"
              onClick={() => setOpen(false)}
            />
            <div className="absolute right-0 top-full z-20 mt-1 w-52 rounded-lg border border-gray-200 bg-white py-1 shadow-lg">
              {PERIOD_OPTS.map((opt) => (
                <button
                  key={opt}
                  type="button"
                  className="block w-full px-3 py-1.5 text-left text-xs hover:bg-gray-50"
                  onClick={() => {
                    onPeriodChange?.(opt)
                    setOpen(false)
                  }}
                >
                  {opt}
                </button>
              ))}
            </div>
          </>
        ) : null}
      </div>

      <Button
        type="button"
        variant="outline"
        size="sm"
        className="h-8 gap-1.5 border-gray-200 text-xs font-medium text-gray-700"
        onClick={onFilterClick ?? (() => {})}
      >
        <SlidersHorizontal className="size-3.5" />
        Bộ lọc
      </Button>
    </div>
  )
}
