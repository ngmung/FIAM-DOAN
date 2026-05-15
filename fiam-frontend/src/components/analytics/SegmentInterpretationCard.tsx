import { cn } from "@/lib/utils"

type BoxProps = { group: "A" | "B" | "C"; title: string; body: string }

function SegmentExplainBox({ group, title, body }: BoxProps) {
  const ring =
    group === "A"
      ? "border-emerald-200 bg-emerald-50/80"
      : group === "B"
        ? "border-amber-200 bg-amber-50/80"
        : "border-rose-200 bg-rose-50/80"

  return (
    <div className={cn("rounded-lg border px-3 py-2.5", ring)}>
      <p className="text-[11px] font-bold text-gray-900">
        Nhóm {group} — {title}
      </p>
      <p className="mt-1 text-[11px] leading-relaxed text-gray-700">{body}</p>
    </div>
  )
}

export function SegmentInterpretationCard() {
  return (
    <div className="h-full rounded-2xl border border-gray-200 bg-white p-5 shadow-sm">
      <h3 className="mb-3 text-lg font-semibold text-gray-900">Diễn giải phân khúc</h3>
      <div className="space-y-2">
        <SegmentExplainBox
          group="A"
          title="Tốt"
          body="Thanh toán tốt, doanh thu ổn định, rủi ro thấp."
        />
        <SegmentExplainBox
          group="B"
          title="Trung bình"
          body="Có dấu hiệu chậm thanh toán, cần theo dõi."
        />
        <SegmentExplainBox
          group="C"
          title="Rủi ro cao"
          body="Quá hạn cao, rủi ro mất vốn lớn."
        />
      </div>
    </div>
  )
}
