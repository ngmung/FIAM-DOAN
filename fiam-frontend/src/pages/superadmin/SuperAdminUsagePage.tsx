import { Link, Navigate } from "react-router-dom"
import { Loader2 } from "lucide-react"
import { ErpWorkbenchShell, ErpContentCard } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import { useUsageSnapshot } from "@/hooks/useSuperAdmin"

function formatBytes(n: number | undefined) {
  const v = n ?? 0
  if (!v) return "0 B"
  let i = 0
  let x = v
  const u = ["B", "KB", "MB", "GB", "TB"]
  while (x >= 1024 && i < u.length - 1) {
    x /= 1024
    i++
  }
  return `${x.toFixed(i > 1 ? 1 : 0)} ${u[i]}`
}

export default function SuperAdminUsagePage() {
  const role = useAuthStore((s) => s.user?.role)
  const { data, isPending, refetch } = useUsageSnapshot()

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  const rows = data ?? []

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "SuperAdmin" }, { label: "Gói & Usage" }]}
      title="Gói dịch vụ & Usage"
      subtitle="Bảng SaaS: giới hạn user theo gói, dung lượng thư mục tenant, metrics giả lập API/AI 30 ngày."
      actions={
        <div className="flex gap-2">
          <Button type="button" variant="outline" size="sm" className="text-xs" asChild>
            <Link to="/platform/overview">Tổng quan</Link>
          </Button>
          <Button type="button" size="sm" variant="outline" className="text-xs" disabled={isPending} onClick={() => void refetch()}>
            {isPending ? <Loader2 className="size-3.5 animate-spin" /> : null}
            Tải lại
          </Button>
        </div>
      }
    >
      <ErpContentCard title="Theo công ty">
        <div className="overflow-x-auto">
          <table className="min-w-[1000px] w-full text-sm">
            <thead>
              <tr className="border-b text-left text-[11px] uppercase text-gray-500">
                <th className="py-2 pr-3">Công ty</th>
                <th className="py-2 pr-3">Gói</th>
                <th className="py-2 pr-3">User limit</th>
                <th className="py-2 pr-3">Dung lượng</th>
                <th className="py-2 pr-3">Dòng xử lý*</th>
                <th className="py-2 pr-3">API 30d*</th>
                <th className="py-2">AI 30d*</th>
              </tr>
            </thead>
            <tbody>
              {isPending ? (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-gray-500">
                    <Loader2 className="size-5 animate-spin inline mr-2" /> Đang tải…
                  </td>
                </tr>
              ) : (
                rows.map((r) => (
                  <tr key={r.company_id} className="border-b border-gray-100">
                    <td className="py-2 pr-3 font-medium">
                      {r.company_name}
                      <div className="text-[11px] font-mono text-gray-500">{r.company_id}</div>
                    </td>
                    <td className="py-2 pr-3 text-xs uppercase">{r.plan}</td>
                    <td className="py-2 pr-3 tabular-nums">{r.user_limit}</td>
                    <td className="py-2 pr-3 text-xs">{formatBytes(r.storage_bytes)}</td>
                    <td className="py-2 pr-3 tabular-nums">{r.rows_processed?.toLocaleString()}</td>
                    <td className="py-2 pr-3 tabular-nums">{r.api_calls_30d}</td>
                    <td className="py-2 tabular-nums">{r.ai_calls_30d}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        <p className="text-[11px] text-gray-500 px-4 pb-4">
          *Các cột đánh dấu là heuristic / demo cho giao diện vận hành SaaS.
        </p>
      </ErpContentCard>
    </ErpWorkbenchShell>
  )
}
