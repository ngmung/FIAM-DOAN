import { Loader2 } from "lucide-react"
import { cn } from "@/lib/utils"
import type { DataJobRow } from "@/services/data.service"

type Props = {
  jobs: DataJobRow[]
  isLoading: boolean
  onSelectJob?: (job: DataJobRow) => void
}

export function JobHistoryTable({ jobs, isLoading, onSelectJob }: Props) {
  if (isLoading) {
    return (
      <div className="flex items-center gap-2 px-4 py-6 text-sm text-gray-500">
        <Loader2 className="h-4 w-4 animate-spin" />
        Đang tải…
      </div>
    )
  }

  if (!jobs.length) {
    return <p className="px-4 py-8 text-center text-sm text-gray-400">Chưa có job nào trên server.</p>
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs text-gray-800">
        <thead className="bg-gray-50 text-[11px] uppercase tracking-wide text-gray-500">
          <tr>
            <th className="px-4 py-2.5 text-left font-semibold">Job ID</th>
            <th className="px-4 py-2.5 text-left font-semibold">Trạng thái</th>
            <th className="px-4 py-2.5 text-left font-semibold">Bước</th>
            <th className="px-4 py-2.5 text-right font-semibold">%</th>
            <th className="px-4 py-2.5 text-left font-semibold">Thời gian</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100">
          {jobs.slice(0, 20).map((j) => (
            <tr
              key={j.job_id}
              className={cn("hover:bg-gray-50/80 transition-colors", onSelectJob && "cursor-pointer")}
              onClick={() => onSelectJob?.(j)}
            >
              <td className="max-w-[160px] truncate px-4 py-2.5 font-mono text-[11px] text-gray-600">{j.job_id}</td>
              <td className="px-4 py-2.5">
                <span className={cn(
                  "inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold",
                  j.status === "success" && "border-emerald-200 bg-emerald-50 text-emerald-800",
                  j.status === "failed" && "border-red-200 bg-red-50 text-red-800",
                  j.status === "running" && "border-blue-200 bg-blue-50 text-blue-800",
                  j.status === "queued" && "border-gray-200 bg-gray-50 text-gray-600",
                )}>
                  {j.status}
                </span>
              </td>
              <td className="px-4 py-2.5 text-gray-600">{j.progress?.step ?? "—"}</td>
              <td className="px-4 py-2.5 text-right tabular-nums">{j.progress?.pct ?? 0}%</td>
              <td className="px-4 py-2.5 text-gray-500">
                {j.created_at ? new Date(j.created_at).toLocaleString("vi-VN", {
                  hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit",
                }) : "—"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
