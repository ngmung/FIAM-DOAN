import { Link } from "react-router-dom"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"

type Props = {
  /** Hiện nút tới Command Center đầy đủ (trang /admin/overview). */
  showLinkToCommand?: boolean
  className?: string
}

/**
 * Khu điều hướng nhanh tới trang Command Center.
 * (Đã bỏ toàn bộ block "Chỉ số chính" theo yêu cầu UX.)
 */
export default function CommandOverviewSection({ showLinkToCommand, className }: Props) {
  if (!showLinkToCommand) return null

  return (
    <section className={cn("w-full min-w-0", className)}>
      <div className="flex justify-end">
        <Button variant="outline" size="sm" className="h-8 text-xs" asChild>
          <Link to="/admin">Mở Command Center đầy đủ →</Link>
        </Button>
      </div>
    </section>
  )
}
