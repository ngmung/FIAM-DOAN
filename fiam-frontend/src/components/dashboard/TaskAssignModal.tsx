import { X, Loader2 } from "lucide-react"
import { useEffect, useState } from "react"
import type { TaskItem } from "@/types/dashboard"
import { Button } from "@/components/ui/button"
import { Label } from "@/components/ui/label"
import { cn } from "@/lib/utils"

type TaskAssignModalProps = {
  open: boolean
  task: TaskItem | null
  defaultAssignees?: string[]
  onOpenChange: (open: boolean) => void
  onConfirm: (payload: {
    assignee: string
    due_at: string
    note: string
    priority: TaskItem["priority"]
    send_email: boolean
  }) => void
  isPending: boolean
}

export default function TaskAssignModal({
  open,
  task,
  defaultAssignees = ["Kế toán trưởng", "Phòng kế toán", "CSKH", "Ban TGĐ"],
  onOpenChange,
  onConfirm,
  isPending,
}: TaskAssignModalProps) {
  const [assignee, setAssignee] = useState("")
  const [due, setDue] = useState("")
  const [note, setNote] = useState("")
  const [priority, setPriority] = useState<TaskItem["priority"]>("Cao")
  const [sendEmail, setSendEmail] = useState(false)

  useEffect(() => {
    if (open && task) {
      setAssignee((task.assignee && task.assignee !== "Chưa gán" ? task.assignee : "") || "")
      setPriority(task.priority)
      setNote("")
      setSendEmail(false)
      const d = new Date()
      d.setDate(d.getDate() + 3)
      setDue(d.toISOString().slice(0, 10))
    }
  }, [open, task])

  if (!open || !task) return null

  const customer =
    task.customer_name ||
    task.title.replace(/^.*?cho\s+/i, "").replace(/^.*?của\s+/i, "").trim() ||
    "Khách hàng"

  return (
    <div className="fixed inset-0 z-[100] flex items-end sm:items-center justify-center p-4 bg-black/40">
      <div
        className="absolute inset-0"
        role="presentation"
        aria-hidden
        onClick={() => !isPending && onOpenChange(false)}
      />
      <div
        className={cn(
          "relative z-[101] w-full max-w-lg rounded-xl border border-slate-200 bg-white shadow-2xl",
          "max-h-[90vh] overflow-y-auto"
        )}
      >
        <div className="flex items-start justify-between gap-3 px-5 py-4 border-b border-slate-100">
          <div className="min-w-0">
            <p className="text-[10px] font-bold uppercase tracking-wide text-violet-700">Giao việc</p>
            <h2 className="text-base font-bold text-slate-900 leading-snug mt-0.5">{task.title}</h2>
            <p className="text-xs text-slate-500 mt-1 truncate" title={customer}>
              {customer}
            </p>
          </div>
          <button
            type="button"
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100"
            onClick={() => !isPending && onOpenChange(false)}
            aria-label="Đóng"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-5 py-4 space-y-4">
          <div className="space-y-2">
            <Label className="text-xs">Giao cho</Label>
            <input
              list="task-assignees"
              value={assignee}
              onChange={(e) => setAssignee(e.target.value)}
              placeholder="Chọn hoặc nhập tên người phụ trách"
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
            />
            <datalist id="task-assignees">
              {defaultAssignees.map((n) => (
                <option key={n} value={n} />
              ))}
            </datalist>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2">
              <Label className="text-xs">Deadline</Label>
              <input
                type="date"
                value={due}
                onChange={(e) => setDue(e.target.value)}
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
              />
            </div>
            <div className="space-y-2">
              <Label className="text-xs">Ưu tiên</Label>
              <select
                value={priority}
                onChange={(e) => setPriority(e.target.value as TaskItem["priority"])}
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm bg-white"
              >
                <option value="Cao">Cao</option>
                <option value="Trung bình">Trung bình</option>
                <option value="Thấp">Thấp</option>
              </select>
            </div>
          </div>

          <div className="space-y-2">
            <Label className="text-xs">Ghi chú / chỉ đạo</Label>
            <textarea
              value={note}
              onChange={(e) => setNote(e.target.value)}
              rows={3}
              placeholder="Ví dụ: gọi xác nhận trong 24h, chụp biên bản đối chiếu..."
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm resize-none"
            />
          </div>

          <label className="flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={sendEmail}
              onChange={(e) => setSendEmail(e.target.checked)}
              className="rounded border-slate-300"
            />
            Gửi email thông báo sau khi giao
          </label>

          <div className="flex flex-wrap gap-2 pt-2">
            <Button
              type="button"
              disabled={isPending || !assignee.trim()}
              className="text-sm"
              onClick={() =>
                onConfirm({
                  assignee: assignee.trim(),
                  due_at: due
                    ? new Date(due + "T12:00:00").toLocaleDateString("vi-VN")
                    : task.due_at || "Theo hạn giao",
                  note: note.trim(),
                  priority,
                  send_email: sendEmail,
                })
              }
            >
              {isPending ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin mr-1" />
                  Đang lưu…
                </>
              ) : (
                "Xác nhận giao việc"
              )}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={isPending}
              className="text-sm"
              onClick={() => onOpenChange(false)}
            >
              Hủy
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}
