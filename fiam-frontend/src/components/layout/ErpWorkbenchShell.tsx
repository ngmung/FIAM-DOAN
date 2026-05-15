import { Fragment, type ReactNode } from "react"
import { Link } from "react-router-dom"
import { ChevronRight, Home } from "lucide-react"
import { cn } from "@/lib/utils"

export type ErpBreadcrumb = {
  label: string
  to?: string
}

type Props = {
  breadcrumbs: ErpBreadcrumb[]
  title: ReactNode
  subtitle?: ReactNode
  /** Bỏ giới hạn chiều rộng phụ đề (mặc định max-w-3xl). */
  subtitleFullWidth?: boolean
  actions?: ReactNode
  children: ReactNode
  className?: string
  /** Mặc định: /admin · "Làm việc" — dùng khi trang nằm dưới Platform shell. */
  shellHome?: { to: string; label: string }
  /**
   * Giới hạn + căn giữa cả breadcrumb + tiêu đề + nội dung trên màn rộng (vd. Copilot).
   * Ví dụ: `max-w-[min(100%,88rem)]`
   */
  constrainPage?: string
}

export function ErpWorkbenchShell({
  breadcrumbs,
  title,
  subtitle,
  subtitleFullWidth,
  actions,
  children,
  className,
  shellHome = { to: "/admin", label: "Làm việc" },
  constrainPage,
}: Props) {
  const headerAndBody = (
    <>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between mb-5">
        <div className="min-w-0 flex-1 sm:pr-6">
          <div className="text-xl font-semibold text-gray-900 tracking-tight">
            {title}
          </div>
          {subtitle ? (
            <p
              className={cn(
                "text-gray-500 mt-1 leading-relaxed",
                subtitleFullWidth ? "max-w-none" : "max-w-3xl"
              )}
            >
              {subtitle}
            </p>
          ) : null}
        </div>
        {actions ? (
          <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>
        ) : null}
      </div>

      {children}
    </>
  )

  const breadcrumbsNav = (
    <nav className="flex flex-wrap items-center gap-x-1 gap-y-1 text-xs text-gray-500 mb-4">
      <Link
        to={shellHome.to}
        className="inline-flex items-center gap-1 hover:text-[#0066b3] shrink-0"
      >
        <Home className="w-3.5 h-3.5" />
        {shellHome.label}
      </Link>
      {breadcrumbs.map((c, i) => {
        const isLast = i === breadcrumbs.length - 1
        return (
          <Fragment key={`${c.label}-${i}`}>
            <ChevronRight className="w-3.5 h-3.5 text-gray-400 shrink-0" />
            {c.to && !isLast ? (
              <Link to={c.to} className="hover:text-[#0066b3] shrink-0">
                {c.label}
              </Link>
            ) : (
              <span
                className={cn(
                  "shrink-0",
                  isLast ? "font-medium text-[#0066b3]" : "text-gray-700"
                )}
              >
                {c.label}
              </span>
            )}
          </Fragment>
        )
      })}
    </nav>
  )

  const inner = (
    <>
      {breadcrumbsNav}
      {headerAndBody}
    </>
  )

  return (
    <div
      className={cn(
        "min-h-full bg-[#f4f6f9] -m-6 p-6 text-[13px] text-gray-800",
        className
      )}
    >
      {constrainPage ? (
        <div className={cn("w-full mx-auto", constrainPage)}>{inner}</div>
      ) : (
        inner
      )}
    </div>
  )
}

export function ErpContentCard({
  children,
  className,
  title,
}: {
  children: ReactNode
  className?: string
  title?: string
}) {
  return (
    <div
      className={cn(
        "rounded border border-gray-300 bg-white shadow-sm overflow-hidden",
        className
      )}
    >
      {title ? (
        <div className="px-3 py-2 bg-[#f8f9fb] border-b border-gray-300 text-xs font-semibold text-gray-700 uppercase tracking-wide">
          {title}
        </div>
      ) : null}
      <div className="p-4 sm:p-5">{children}</div>
    </div>
  )
}
