import { Link } from "react-router-dom"
import { Button } from "@/components/ui/button"

type Props = {
  aToB: number
  bToC: number
  cToB: number
}

export function SegmentShiftTrendCard({ aToB, bToC, cToB }: Props) {
  return (
    <div className="h-full rounded-2xl border border-gray-200 bg-white p-5 shadow-sm">
      <h3 className="mb-3 text-lg font-semibold text-gray-900">
        Xu hướng dịch chuyển phân khúc (30 ngày gần nhất)
      </h3>
      <div className="grid grid-cols-3 gap-2">
        {[
          { label: "A → B", v: aToB },
          { label: "B → C", v: bToC },
          { label: "C → B", v: cToB },
        ].map((x) => (
          <div
            key={x.label}
            className="rounded-lg border border-gray-100 bg-gray-50/90 px-2 py-3 text-center"
          >
            <p className="text-[10px] font-semibold text-gray-600">{x.label}</p>
            <p className="mt-1 text-lg font-bold tabular-nums text-gray-900">{x.v}</p>
            <p className="text-[10px] text-gray-500">KH</p>
          </div>
        ))}
      </div>
      <p className="mt-3 text-[11px] text-gray-500">Theo dõi sự thay đổi trạng thái khách hàng giữa các nhóm.</p>
    </div>
  )
}

export function SegmentAiRecommendationsCard() {
  const items = [
    "Tăng hạn mức tín dụng cho nhóm A",
    "Siết chặt điều khoản với nhóm B",
    "Tập trung thu hồi và hạn chế bán chịu với nhóm C",
  ]

  return (
    <div className="flex h-full flex-col rounded-2xl border border-gray-200 bg-white p-5 shadow-sm">
      <h3 className="mb-3 text-lg font-semibold text-gray-900">Khuyến nghị AI</h3>
      <ul className="list-disc space-y-2 pl-4 text-sm text-gray-700 flex-1">
        {items.map((t) => (
          <li key={t}>{t}</li>
        ))}
      </ul>
      <Button asChild variant="outline" className="mt-4 w-full border-violet-200 text-violet-800">
        <Link to="/admin/risk-customers">Xem danh sách khách hàng theo phân khúc →</Link>
      </Button>
    </div>
  )
}
