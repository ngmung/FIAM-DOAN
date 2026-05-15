import { X, CheckCircle2 } from "lucide-react"
import { cn } from "@/lib/utils"
import type { LastDataJob } from "@/lib/lastDataJob"
import type { TenantSnapshot } from "@/types/tenant"

type LogLine = { time: string; msg: string; tone: "ok" | "run" | "wait" | "err" }

function timeHm(d: Date): string {
  return d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })
}

function buildLines(job: LastDataJob | null, tenant: TenantSnapshot | null | undefined): LogLine[] {
  if (!job) {
    return [{ time: "—", msg: "Chưa có job trong phiên trình duyệt. Gửi file từ tab Tải dữ liệu mới.", tone: "wait" }]
  }
  const lines: LogLine[] = []
  const t0 = new Date(job.startedAt)
  lines.push({
    time: timeHm(t0),
    msg: `Upload hoàn tất — ${job.fileName}${job.sizeLabel ? ` (${job.sizeLabel})` : ""}`,
    tone: job.errorMessage ? "err" : "ok",
  })
  if (job.errorMessage) {
    lines.push({ time: timeHm(new Date()), msg: job.errorMessage, tone: "err" })
    return lines
  }
  lines.push({ time: timeHm(t0), msg: `Phát hiện ${job.categoryLabel} — gửi vào kho landing.`, tone: "ok" })
  if (job.rowCount > 0) {
    lines.push({
      time: timeHm(t0),
      msg: `Kiểm tra ${job.rowCount.toLocaleString("vi-VN")} dòng — ${job.warnRows} cảnh báo, ${job.errRows} lỗi. Chất lượng tuyệt đối ${job.strictQualityPct}%.`,
      tone: "ok",
    })
  }
  if (job.ingestionRan) {
    lines.push({ time: timeHm(new Date(job.finishedAt ?? job.startedAt)), msg: "Đã chạy bước Excel → raw.", tone: "ok" })
  }
  if (job.martApplied) {
    lines.push({ time: timeHm(new Date(job.finishedAt ?? job.startedAt)), msg: "Đang / đã áp mart CSV vào workspace.", tone: "run" })
  }
  const active = tenant?.tenant_status === "ACTIVE"
  lines.push({
    time: active ? timeHm(new Date()) : "…",
    msg: active ? "Dữ liệu đã sẵn sàng — AI Command Center đã được cập nhật." : "Đang tạo / chờ mart phân tích…",
    tone: active ? "ok" : "run",
  })
  return lines
}

type Props = {
  open: boolean
  onClose: () => void
  job: LastDataJob | null
  tenant: TenantSnapshot | null | undefined
}

export function JobLogDrawer({ open, onClose, job, tenant }: Props) {
  if (!open) return null
  const lines = buildLines(job, tenant)
  const active = tenant?.tenant_status === "ACTIVE"

  return (
    <div className="fixed inset-0 z-50 flex" role="dialog" aria-modal="true">
      <div className="absolute inset-0 bg-black/40" onClick={onClose} />
      <div className="relative z-10 ml-auto flex h-full w-full max-w-sm flex-col bg-white shadow-2xl sm:border-l sm:border-gray-200">
        <div className="flex items-center justify-between border-b border-gray-100 px-5 py-4">
          <div>
            <h2 className="text-sm font-bold text-gray-900">Nhật ký chi tiết</h2>
            <p className="text-xs text-gray-500 mt-0.5">Job gần nhất của trình duyệt</p>
          </div>
          <button type="button" onClick={onClose} className="rounded-lg p-2 text-gray-400 hover:bg-gray-100 hover:text-gray-700">
            <X className="h-5 w-5" />
          </button>
        </div>
        {job && (
          <div className="border-b border-gray-100 px-5 py-3 space-y-1 text-xs text-gray-600">
            <p><span className="font-semibold text-gray-800">File:</span> {job.fileName}</p>
            <p><span className="font-semibold text-gray-800">Loại:</span> {job.categoryLabel}</p>
            <p><span className="font-semibold text-gray-800">Dòng:</span> {job.rowCount.toLocaleString("vi-VN")}</p>
          </div>
        )}
        <ul className="flex-1 divide-y divide-gray-100 overflow-y-auto">
          {lines.map((line, i) => (
            <li key={i} className="flex items-start gap-3 px-5 py-3">
              <span className="w-11 shrink-0 tabular-nums text-xs text-gray-400">{line.time}</span>
              <span className={cn(
                "mt-1.5 h-2 w-2 shrink-0 rounded-full",
                line.tone === "ok" && "bg-emerald-500",
                line.tone === "run" && "bg-blue-500",
                line.tone === "wait" && "bg-gray-300",
                line.tone === "err" && "bg-red-500",
              )} />
              <span className="flex-1 text-sm leading-snug text-gray-800">{line.msg}</span>
            </li>
          ))}
        </ul>
        {active && (
          <div className="border-t border-emerald-100 bg-emerald-50 px-5 py-4 flex items-center gap-2 text-emerald-800">
            <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-600" />
            <p className="text-sm font-semibold">Dữ liệu đã sẵn sàng</p>
          </div>
        )}
      </div>
    </div>
  )
}
