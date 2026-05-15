import { Link, Navigate } from "react-router-dom"
import { useMemo, useState } from "react"
import { Loader2 } from "lucide-react"
import { ErpWorkbenchShell, ErpContentCard } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import { cn } from "@/lib/utils"
import { usePatchCompanyStatus, useSystemCompanies } from "@/hooks/useSuperAdmin"
import type { SystemCompanyRow } from "@/services/systemAdmin.service"

const FILTERS = [
  { id: "all", label: "Tất cả" },
  { id: "pending", label: "Chờ duyệt" },
  { id: "active", label: "Hoạt động" },
  { id: "inactive", label: "Ngưng" },
  { id: "rejected", label: "Từ chối" },
] as const

function StatusPill({ status }: { status: string }) {
  const s = status?.toLowerCase() || ""
  const cls =
    s === "active"
      ? "bg-emerald-100 text-emerald-900"
      : s === "pending"
        ? "bg-amber-100 text-amber-950"
        : s === "rejected"
          ? "bg-red-100 text-red-900"
          : "bg-gray-100 text-gray-800"
  return (
    <span className={cn("px-2 py-0.5 rounded text-[11px] font-semibold uppercase", cls)}>
      {status}
    </span>
  )
}

export default function SuperAdminCompaniesPage({
  initialFilter = "all",
}: {
  initialFilter?: string
}) {
  const role = useAuthStore((s) => s.user?.role)
  const [filter, setFilter] = useState<string>(initialFilter)
  const statusParam = filter === "all" ? undefined : filter
  const { data, isPending, isError, error, refetch } = useSystemCompanies(statusParam)
  const patch = usePatchCompanyStatus()

  const rows = data ?? []

  const title =
    initialFilter === "pending" ? "Yêu cầu đăng ký" : "Quản lý công ty"

  const subtitle = useMemo(() => {
    if (initialFilter === "pending")
      return "Công ty có status pending — duyệt (active) hoặc từ chối (rejected)."
    return "Danh sách tenant trong CSDL. SuperAdmin có thể đổi trạng thái pháp nhân."
  }, [initialFilter])

  const onApprove = (row: SystemCompanyRow) => {
    patch.mutate(
      { companyId: row.id, status: "active" },
      {
        onSuccess: () => refetch(),
        onError: (e) => window.alert(e instanceof Error ? e.message : "Lỗi"),
      }
    )
  }

  const onReject = (row: SystemCompanyRow) => {
    const reason = window.prompt(`Lý do từ chối công ty "${row.name}"?`, "Không đủ hồ sơ")
    if (reason === null) return
    if (!reason.trim()) {
      window.alert("Cần nhập lý do.")
      return
    }
    patch.mutate(
      { companyId: row.id, status: "rejected", rejected_reason: reason.trim() },
      {
        onSuccess: () => refetch(),
        onError: (e) => window.alert(e instanceof Error ? e.message : "Lỗi"),
      }
    )
  }

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  return (
    <ErpWorkbenchShell
      breadcrumbs={[
        { label: "SuperAdmin" },
        { label: initialFilter === "pending" ? "Đăng ký" : "Công ty" },
      ]}
      title={title}
      subtitle={subtitle}
      actions={
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" className="text-xs" asChild>
            <Link to="/platform/overview">Tổng quan</Link>
          </Button>
          <Button
            type="button"
            size="sm"
            className="text-xs"
            disabled={isPending}
            onClick={() => void refetch()}
          >
            {isPending ? <Loader2 className="size-3.5 animate-spin" /> : null}
            Tải lại
          </Button>
        </div>
      }
    >
      {initialFilter !== "pending" ? (
        <div className="flex flex-wrap gap-1.5 mb-4">
          {FILTERS.map((f) => {
            const on = filter === f.id
            return (
              <button
                key={f.id}
                type="button"
                onClick={() => setFilter(f.id)}
                className={cn(
                  "px-3 py-1.5 text-xs font-semibold rounded-lg border transition-colors",
                  on
                    ? "border-violet-600 bg-violet-600 text-white"
                    : "border-gray-200 bg-white text-gray-700 hover:bg-gray-50"
                )}
              >
                {f.label}
              </button>
            )
          })}
        </div>
      ) : null}

      {initialFilter === "pending" ? (
        <p className="mb-4 text-sm text-gray-600">
          <Link
            to="/platform/tenants"
            className="text-violet-700 font-semibold hover:underline"
          >
            → Xem toàn bộ công ty (mọi trạng thái)
          </Link>
        </p>
      ) : null}

      {isError ? (
        <ErpContentCard className="max-w-xl border-red-200 bg-red-50/80 mb-4">
          <p className="text-sm text-red-900">
            {error instanceof Error ? error.message : "Lỗi tải"}
          </p>
        </ErpContentCard>
      ) : null}

      <ErpContentCard title="Danh sách">
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead>
              <tr className="border-b border-gray-200 text-left text-xs text-gray-500 uppercase">
                <th className="py-2 pr-3 font-semibold">Mã / Tên</th>
                <th className="py-2 pr-3 font-semibold">TP / Ngành</th>
                <th className="py-2 pr-3 font-semibold">Trạng thái</th>
                <th className="py-2 pr-3 font-semibold">Tạo lúc</th>
                <th className="py-2 font-semibold w-48">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {isPending ? (
                <tr>
                  <td colSpan={5} className="py-8 text-center text-gray-500">
                    <Loader2 className="inline size-5 animate-spin mr-2 align-middle" />
                    Đang tải…
                  </td>
                </tr>
              ) : rows.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-8 text-center text-gray-500">
                    Không có bản ghi.
                  </td>
                </tr>
              ) : (
                rows.map((r) => (
                  <tr key={r.id} className="border-b border-gray-100 hover:bg-gray-50/80">
                    <td className="py-2 pr-3">
                      <div className="font-mono text-xs text-violet-800">{r.id}</div>
                      <div className="font-medium text-gray-900">{r.name}</div>
                    </td>
                    <td className="py-2 pr-3 text-gray-700">
                      <div>{r.city || "—"}</div>
                      <div className="text-xs text-gray-500">{r.industry || "—"}</div>
                    </td>
                    <td className="py-2 pr-3">
                      <StatusPill status={r.status} />
                    </td>
                    <td className="py-2 pr-3 text-xs text-gray-600 tabular-nums whitespace-nowrap">
                      {r.created_at ? r.created_at.replace("T", " ").slice(0, 16) : "—"}
                    </td>
                    <td className="py-2">
                      <div className="flex flex-wrap gap-1">
                        {r.status === "pending" ? (
                          <>
                            <Button
                              type="button"
                              size="sm"
                              className="h-7 text-[11px] px-2 bg-emerald-600 hover:bg-emerald-700"
                              disabled={patch.isPending}
                              onClick={() => onApprove(r)}
                            >
                              Duyệt
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-7 text-[11px] px-2 border-red-200 text-red-800"
                              disabled={patch.isPending}
                              onClick={() => onReject(r)}
                            >
                              Từ chối
                            </Button>
                          </>
                        ) : (
                          <span className="text-xs text-gray-400">—</span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </ErpContentCard>
    </ErpWorkbenchShell>
  )
}
