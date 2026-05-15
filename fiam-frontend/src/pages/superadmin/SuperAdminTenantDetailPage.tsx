import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom"
import { useMemo } from "react"
import {
  Activity,
  ArrowLeft,
  CreditCard,
  ExternalLink,
  GitBranch,
  LayoutDashboard,
  ScrollText,
  Shield,
  Users,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { useAuthStore } from "@/stores/authStore"
import { useSuperAdminWorkspaceStore } from "@/stores/superAdminWorkspaceStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import { useTenantsDirectory } from "@/hooks/useSuperAdmin"
import type { TenantDirectoryRow } from "@/services/systemAdmin.service"
import { cn } from "@/lib/utils"

const TAB_IDS = ["overview", "debt", "pipeline", "users", "permissions", "audit"] as const
type TabId = (typeof TAB_IDS)[number]

function isTabId(s: string | null): s is TabId {
  return s != null && (TAB_IDS as readonly string[]).includes(s)
}

export default function SuperAdminTenantDetailPage() {
  const role = useAuthStore((s) => s.user?.role)
  const navigate = useNavigate()
  const { tenantId } = useParams()
  const [searchParams, setSearchParams] = useSearchParams()
  const tabRaw = searchParams.get("tab")
  const activeTab: TabId = isTabId(tabRaw) ? tabRaw : "overview"

  const setTab = (t: TabId) => {
    setSearchParams((p) => {
      const n = new URLSearchParams(p)
      n.set("tab", t)
      return n
    })
  }

  const { data, isPending } = useTenantsDirectory()
  const enterWorkspace_ = useSuperAdminWorkspaceStore((s) => s.enterWorkspace)

  const row = useMemo(
    () => (data ?? []).find((r) => r.company_id === tenantId),
    [data, tenantId]
  )

  const goWorkspace = (r: TenantDirectoryRow) => {
    enterWorkspace_(r.company_id, r.name ?? null)
    navigate("/admin")
  }

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  if (!tenantId?.trim()) {
    return <Navigate to="/platform/tenants" replace />
  }

  if (!isPending && data && !row) {
    return (
      <ErpWorkbenchShell
        breadcrumbs={[
          { label: "SuperAdmin" },
          { label: "Công ty / Tenant", to: "/platform/tenants" },
          { label: tenantId },
        ]}
        title="Không tìm thấy tenant"
        subtitle={`Mã ${tenantId} không có trong thư mục nền tảng.`}
        actions={
          <Button type="button" variant="outline" size="sm" asChild>
            <Link to="/platform/tenants">← Danh sách</Link>
          </Button>
        }
      >
        <p className="text-sm text-slate-600">Thử làm mới danh sách tenant trên trang Công ty / Tenant.</p>
      </ErpWorkbenchShell>
    )
  }

  const r = row!

  return (
    <ErpWorkbenchShell
      breadcrumbs={[
        { label: "SuperAdmin" },
        { label: "Công ty / Tenant", to: "/platform/tenants" },
        { label: r.company_id },
      ]}
      title={r.name || r.company_id}
      subtitle={`Điều hành tenant — mã ${r.company_id} · gói ${(r.plan_code || "starter").toUpperCase()}`}
      actions={
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" className="text-xs" asChild>
            <Link to="/platform/tenants">
              <ArrowLeft className="size-3.5" />
              Danh sách
            </Link>
          </Button>
          <Button
            type="button"
            size="sm"
            className="text-xs bg-violet-600 hover:bg-violet-700 gap-1"
            onClick={() => goWorkspace(r)}
          >
            <ExternalLink className="size-3.5" />
            Vào workspace tenant
          </Button>
        </div>
      }
    >
      <div className="flex flex-wrap gap-1 border-b border-slate-200 pb-2 mb-4">
        {(
          [
            ["overview", "Tổng quan", LayoutDashboard],
            ["debt", "Công nợ", CreditCard],
            ["pipeline", "Pipeline", GitBranch],
            ["users", "Người dùng", Users],
            ["permissions", "Phân quyền", Shield],
            ["audit", "Nhật ký", ScrollText],
          ] as const
        ).map(([id, label, Icon]) => (
          <button
            key={id}
            type="button"
            onClick={() => setTab(id)}
            className={cn(
              "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors",
              activeTab === id
                ? "bg-violet-100 text-violet-900 border border-violet-200"
                : "text-slate-600 hover:bg-slate-50 border border-transparent"
            )}
          >
            <Icon className="size-3.5" />
            {label}
          </button>
        ))}
      </div>

      {activeTab === "overview" ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 text-sm">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <p className="text-[10px] font-bold uppercase text-slate-500">Health</p>
            <p className="text-lg font-bold text-slate-900 mt-1">{r.health || "—"}</p>
            <p className="text-xs text-slate-500 mt-1">Lifecycle: {r.lifecycle_label || r.lifecycle_key || "—"}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <p className="text-[10px] font-bold uppercase text-slate-500">Pipeline</p>
            <p className="text-lg font-bold text-slate-900 mt-1">{r.pipeline_ui_status || "—"}</p>
            <p className="text-xs text-slate-500 mt-1">Last sync: {r.last_sync_at || "—"}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <p className="text-[10px] font-bold uppercase text-slate-500">Người dùng / Mart</p>
            <p className="text-lg font-bold text-slate-900 mt-1">
              {r.user_count ?? "—"} user · {r.mart_count ?? 0} mart
            </p>
            <p className="text-xs text-slate-500 mt-1">Admin: {r.admin_email || "—"}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 sm:col-span-2 lg:col-span-3">
            <p className="text-xs font-bold text-slate-700 flex items-center gap-2">
              <Activity className="size-3.5" /> AI insight
            </p>
            <ul className="mt-2 space-y-1 text-xs text-slate-600">
              {(r.ai_insights ?? []).slice(0, 5).map((ins, i) => (
                <li key={i}>
                  <span className="font-semibold text-slate-800">[{ins.severity}]</span> {ins.text}
                </li>
              ))}
              {!(r.ai_insights ?? []).length ? <li>Chưa có insight.</li> : null}
            </ul>
          </div>
        </div>
      ) : null}

      {activeTab === "debt" ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-700">
          <p className="mb-3">
            Mở dashboard công nợ trong workspace tenant (dữ liệu mart theo <code className="bg-slate-100 px-1 rounded text-xs">{r.company_id}</code>).
          </p>
          <Button type="button" size="sm" className="bg-violet-600 hover:bg-violet-700" onClick={() => goWorkspace(r)}>
            Vào workspace → Công nợ
          </Button>
          <p className="mt-3 text-xs text-slate-500">
            Sau khi vào workspace, mở menu <strong>Phân tích → Công nợ phải thu</strong>.
          </p>
        </div>
      ) : null}

      {activeTab === "pipeline" ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-700 space-y-3">
          <p>Theo dõi job &amp; bước ETL toàn nền tảng.</p>
          <Button type="button" variant="outline" size="sm" asChild>
            <Link to="/platform/pipeline">Mở Pipeline &amp; dữ liệu</Link>
          </Button>
        </div>
      ) : null}

      {activeTab === "users" ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-700 space-y-3">
          <p>Quản lý nhân sự trong phạm vi tenant qua workspace, hoặc xem danh sách hệ thống.</p>
          <div className="flex flex-wrap gap-2">
            <Button type="button" size="sm" className="bg-violet-600 hover:bg-violet-700" onClick={() => goWorkspace(r)}>
              Vào workspace → Nhân viên
            </Button>
            <Button type="button" variant="outline" size="sm" asChild>
              <Link to="/platform/system/users">Người dùng hệ thống</Link>
            </Button>
          </div>
        </div>
      ) : null}

      {activeTab === "permissions" ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-700 space-y-3">
          <p>Trung tâm phân quyền — chọn tenant <strong>{r.company_id}</strong> trong hub.</p>
          <Button type="button" variant="outline" size="sm" asChild>
            <Link to={`/platform/system/permissions`}>Mở Phân quyền hub</Link>
          </Button>
        </div>
      ) : null}

      {activeTab === "audit" ? (
        <div className="rounded-xl border border-slate-200 bg-white p-6 text-sm text-slate-700 space-y-3">
          <p>Xem nhật ký toàn hệ thống (lọc theo tenant trong trang audit).</p>
          <Button type="button" variant="outline" size="sm" asChild>
            <Link to={`/platform/audit`}>Mở Nhật ký hệ thống</Link>
          </Button>
        </div>
      ) : null}
    </ErpWorkbenchShell>
  )
}
