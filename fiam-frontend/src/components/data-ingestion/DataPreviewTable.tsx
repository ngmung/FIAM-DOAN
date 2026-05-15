import { cn } from "@/lib/utils"

type Props = {
  columns: string[]
  rows: Record<string, unknown>[]
  total: number
}

export function DataPreviewTable({ columns, rows, total }: Props) {
  if (!columns.length || !rows.length) return null

  return (
    <div className="overflow-hidden rounded-xl border border-gray-100 shadow-sm">
      <div className="overflow-x-auto">
        <table className="w-full min-w-[560px] text-left text-xs">
          <thead>
            <tr className="border-b border-gray-200 bg-gray-50 text-[10px] font-bold uppercase tracking-wide text-gray-500">
              <th className="w-10 px-2 py-2 text-center">#</th>
              {columns.map((col) => <th key={col} className="px-2 py-2 whitespace-nowrap">{col}</th>)}
              <th className="w-20 px-2 py-2">Trạng thái</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-100">
            {rows.map((row, i) => {
              const cells = columns.map((k) => String(row[k] ?? ""))
              const ok = cells.join("").length > 0 && !cells.every((c) => !c.trim())
              return (
                <tr key={i} className="bg-white hover:bg-gray-50/50">
                  <td className="px-2 py-1.5 text-center text-gray-400 tabular-nums">{i + 1}</td>
                  {columns.map((k) => (
                    <td key={k} className="max-w-[140px] truncate px-2 py-1.5 text-gray-800">{String(row[k] ?? "")}</td>
                  ))}
                  <td className="px-2 py-1.5">
                    <span className={cn(
                      "inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold",
                      ok ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"
                    )}>
                      {ok ? "Hợp lệ" : "Lỗi"}
                    </span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <div className="flex items-center border-t border-gray-100 px-4 py-2 text-xs text-gray-500">
        <span>Hiển thị {rows.length} / {total.toLocaleString("vi-VN")} dòng</span>
      </div>
    </div>
  )
}
