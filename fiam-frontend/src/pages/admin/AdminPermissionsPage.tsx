import { useCallback, useEffect, useMemo, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import {
  Check,
  KeyRound,
  RotateCcw,
  Save,
  Shield,
  UserPlus,
  Users,
  RefreshCw,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { cn } from "@/lib/utils"
import { useAuthStore } from "@/stores/authStore"
import {
  companyAdminService,
  type PermissionMatrixUser,
} from "@/services/companyAdmin.service"

/** Mã quyền FIAM (lưu DB / policy) */
export type FiamPermissionKey =
  | "upload.create"
  | "pipeline.run"
  | "dashboard.view"
  | "analytics.view"
  | "risk.view"
  | "task.assign"
  | "task.update"
  | "copilot.use"
  | "simulation.use"
  | "employee.manage"
  | "company.config"

export type FiamPermissionRow = {
  key: FiamPermissionKey
  label: string
}

export type FiamPermissionGroup = {
  group: string
  items: FiamPermissionRow[]
}

/** Định nghĩa quyền theo nhóm nghiệp vụ — không gắn role cố định. */
export const FIAM_PERMISSION_GROUPS: FiamPermissionGroup[] = [
  {
    group: "Dữ liệu",
    items: [
      { key: "upload.create", label: "Upload dữ liệu" },
      { key: "pipeline.run", label: "Chạy pipeline xử lý" },
    ],
  },
  {
    group: "Phân tích",
    items: [
      { key: "dashboard.view", label: "Xem dashboard" },
      { key: "analytics.view", label: "Xem phân tích / báo cáo" },
      { key: "risk.view", label: "Xem rủi ro khách hàng" },
    ],
  },
  {
    group: "Hành động",
    items: [
      { key: "task.assign", label: "Giao việc thu hồi" },
      { key: "task.update", label: "Cập nhật tiến độ việc" },
    ],
  },
  {
    group: "AI",
    items: [
      { key: "copilot.use", label: "AI Copilot" },
      { key: "simulation.use", label: "Simulation / kịch bản" },
    ],
  },
  {
    group: "Quản trị",
    items: [
      { key: "employee.manage", label: "Quản lý nhân viên" },
      { key: "company.config", label: "Cấu hình công ty (tenant)" },
    ],
  },
]

const ALL_KEYS: FiamPermissionKey[] = FIAM_PERMISSION_GROUPS.flatMap((g) =>
  g.items.map((i) => i.key)
)

export { ALL_KEYS as ALL_FIAM_PERMISSION_KEYS }

const GROUP_BADGE: Record<
  string,
  { className: string; label: string }
> = {
  "Dữ liệu": {
    label: "DỮ LIỆU",
    className:
      "bg-emerald-100 text-emerald-900 border-emerald-300/80 shadow-sm shadow-emerald-900/5",
  },
  "Phân tích": {
    label: "PHÂN TÍCH",
    className:
      "bg-violet-100 text-violet-900 border-violet-300/80 shadow-sm shadow-violet-900/5",
  },
  "Hành động": {
    label: "HÀNH ĐỘNG",
    className:
      "bg-sky-100 text-sky-900 border-sky-300/80 shadow-sm shadow-sky-900/5",
  },
  AI: {
    label: "AI",
    className:
      "border-0 text-white shadow-sm bg-gradient-to-r from-violet-600 via-fuchsia-600 to-indigo-600",
  },
  "Quản trị": {
    label: "QUẢN TRỊ",
    className:
      "bg-red-50 text-red-900 border-red-200/90 shadow-sm shadow-red-900/5",
  },
}

export type TenantUserStub = {
  id: string
  name: string
}

function mapApiUsers(users: PermissionMatrixUser[]): TenantUserStub[] {
  return users.map((u) => ({ id: u.id, name: u.name }))
}

function GroupBadge({ group }: { group: string }) {
  const cfg = GROUP_BADGE[group] ?? {
    label: group.toUpperCase(),
    className: "bg-gray-100 text-gray-800 border-gray-300",
  }
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md border px-2 py-0.5 text-[10px] font-bold uppercase tracking-widest",
        cfg.className
      )}
    >
      {cfg.label}
    </span>
  )
}

function PermissionToggle({
  allowed,
  onChange,
  label,
}: {
  allowed: boolean
  onChange: (v: boolean) => void
  label: string
}) {
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={allowed}
      title={allowed ? "Đã bật — bấm để tắt" : "Đang tắt — bấm để bật"}
      aria-label={label}
      onClick={() => onChange(!allowed)}
      className={cn(
        "mx-auto flex size-9 items-center justify-center rounded-md border-2 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-500 focus-visible:ring-offset-1",
        allowed
          ? "border-emerald-500 bg-emerald-50 text-emerald-700"
          : "border-gray-300 bg-white text-gray-300 hover:border-gray-400 hover:bg-gray-50"
      )}
    >
      {allowed ? (
        <Check className="size-5 stroke-[2.5]" aria-hidden />
      ) : (
        <span className="size-4 rounded-sm border border-gray-300 bg-white block" aria-hidden />
      )}
    </button>
  )
}

function PermissionsEmptyState() {
  return (
    <div className="rounded border border-gray-300 bg-white shadow-sm overflow-hidden">
      <div className="flex flex-col items-center justify-center px-6 py-16 text-center max-w-lg mx-auto">
        <span className="inline-flex size-14 items-center justify-center rounded-2xl bg-violet-100 text-violet-700 mb-5">
          <Users className="size-7" />
        </span>
        <h2 className="text-lg font-semibold text-gray-900">
          Chưa có nhân viên nào
        </h2>
        <p className="mt-2 text-sm text-gray-600 leading-relaxed">
          Công ty chưa có user nào trong <code className="text-[11px]">user_companies</code>{" "}
          hoặc bạn chưa chọn đúng mã công ty (SuperAdmin). Mời nhân viên trước.
        </p>
        <Button
          asChild
          size="sm"
          className="mt-8 rounded bg-violet-600 hover:bg-violet-700 text-white tracking-normal normal-case font-semibold px-6"
        >
          <Link to="/admin/users" className="inline-flex items-center gap-2">
            <UserPlus className="w-4 h-4" />
            Mời nhân viên
          </Link>
        </Button>
      </div>
    </div>
  )
}

export function AdminPermissionsPage() {
  const currentUser = useAuthStore((s) => s.user)
  const isSuperAdmin = currentUser?.role === "SuperAdmin"
  const [searchParams] = useSearchParams()
  const [companyScopeId, setCompanyScopeId] = useState("")

  const [tenantUsers, setTenantUsers] = useState<TenantUserStub[]>([])
  const [baselineGrants, setBaselineGrants] = useState<
    Record<string, Record<FiamPermissionKey, boolean>>
  >({})
  const [grants, setGrants] = useState<
    Record<string, Record<FiamPermissionKey, boolean>>
  >({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [loadErr, setLoadErr] = useState<string | null>(null)

  useEffect(() => {
    setCompanyScopeId((prev) =>
      currentUser?.company_id != null && String(currentUser.company_id).trim()
        ? String(currentUser.company_id).trim()
        : prev
    )
  }, [currentUser?.company_id])

  useEffect(() => {
    if (!isSuperAdmin) return
    const q = (
      searchParams.get("company") ||
      searchParams.get("company_id") ||
      ""
    ).trim()
    if (q) setCompanyScopeId(q)
  }, [isSuperAdmin, searchParams])

  const companyParam = isSuperAdmin ? companyScopeId.trim() : undefined

  const loadMatrix = useCallback(async () => {
    if (isSuperAdmin && !companyScopeId.trim()) {
      setTenantUsers([])
      setGrants({})
      setBaselineGrants({})
      setLoadErr("Nhập mã công ty (ví dụ PB2025) để tải ma trận quyền.")
      setLoading(false)
      return
    }
    setLoading(true)
    setLoadErr(null)
    try {
      const res = await companyAdminService.getPermissions(companyParam)
      if (!res) {
        setTenantUsers([])
        setGrants({})
        setBaselineGrants({})
        setLoadErr("Không tải được dữ liệu (kiểm tra đăng nhập / migration DB).")
        return
      }
      const stubs = mapApiUsers(res.users)
      setTenantUsers(stubs)
      const g = res.grants as Record<string, Record<FiamPermissionKey, boolean>>
      setGrants(g)
      setBaselineGrants(
        JSON.parse(JSON.stringify(g)) as Record<
          string,
          Record<FiamPermissionKey, boolean>
        >
      )
    } catch (e: unknown) {
      setLoadErr(e instanceof Error ? e.message : "Lỗi tải")
      setTenantUsers([])
      setGrants({})
      setBaselineGrants({})
    } finally {
      setLoading(false)
    }
  }, [isSuperAdmin, companyScopeId, companyParam])

  useEffect(() => {
    void loadMatrix()
  }, [loadMatrix])

  const flatRows = useMemo(
    () =>
      FIAM_PERMISSION_GROUPS.flatMap((g) =>
        g.items.map((item) => ({ group: g.group, ...item }))
      ),
    []
  )

  const setCell = useCallback(
    (userId: string, key: FiamPermissionKey, value: boolean) => {
      setGrants((prev) => ({
        ...prev,
        [userId]: { ...prev[userId], [key]: value },
      }))
    },
    []
  )

  const resetDraft = () => {
    setGrants(
      JSON.parse(JSON.stringify(baselineGrants)) as Record<
        string,
        Record<FiamPermissionKey, boolean>
      >
    )
  }

  const saveDraft = async () => {
    if (isSuperAdmin && !companyScopeId.trim()) {
      window.alert("Nhập mã công ty trước khi lưu.")
      return
    }
    const payload: Record<string, Record<string, boolean>> = {}
    for (const u of tenantUsers) {
      const row = grants[u.id]
      if (!row) continue
      payload[u.id] = {}
      for (const k of ALL_KEYS) {
        payload[u.id][k] = Boolean(row[k])
      }
    }
    setSaving(true)
    try {
      const res = await companyAdminService.savePermissions(payload, companyParam)
      if (!res.ok) {
        window.alert(res.message ?? "Lưu thất bại.")
        return
      }
      setBaselineGrants(
        JSON.parse(JSON.stringify(grants)) as Record<
          string,
          Record<FiamPermissionKey, boolean>
        >
      )
      window.alert(res.message ?? "Đã lưu.")
    } catch (e: unknown) {
      window.alert(e instanceof Error ? e.message : "Lỗi lưu")
    } finally {
      setSaving(false)
    }
  }

  const hasUsers = tenantUsers.length > 0

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Quản trị" }, { label: "Phân quyền" }]}
      title="Phân quyền"
      subtitle="Theo API: GET/PUT /api/company/permissions — cột là nhân viên trong công ty, ô bật/tắt ghi đè so với mặc định theo role."
      actions={
        hasUsers ? (
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="rounded border-gray-300 tracking-normal normal-case font-medium text-gray-800"
              disabled={loading || saving}
              onClick={() => void loadMatrix()}
            >
              <RefreshCw
                className={cn("w-3.5 h-3.5", loading && "animate-spin")}
              />
              Tải lại
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="rounded border-gray-300 tracking-normal normal-case font-medium text-gray-800"
              disabled={loading || saving}
              onClick={resetDraft}
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Đặt lại
            </Button>
            <Button
              type="button"
              size="sm"
              className="rounded bg-violet-600 hover:bg-violet-700 text-white tracking-normal normal-case font-semibold"
              disabled={loading || saving}
              onClick={() => void saveDraft()}
            >
              <Save className="w-3.5 h-3.5" />
              {saving ? "Đang lưu…" : "Lưu thay đổi"}
            </Button>
          </div>
        ) : null
      }
    >
      {isSuperAdmin ? (
        <div className="mb-4 flex flex-wrap gap-2 items-end rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2">
          <div className="flex-1 min-w-[200px] space-y-1">
            <Label className="text-xs">Mã công ty (SuperAdmin)</Label>
            <Input
              value={companyScopeId}
              onChange={(e) => setCompanyScopeId(e.target.value)}
              placeholder="PB2025"
              className="h-9 rounded-md border-gray-300"
            />
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="rounded-md"
            onClick={() => void loadMatrix()}
          >
            Tải ma trận
          </Button>
        </div>
      ) : null}

      {loadErr ? (
        <p className="text-sm text-red-700 bg-red-50 border border-red-100 rounded-md px-3 py-2 mb-4">
          {loadErr}
        </p>
      ) : null}

      {loading ? (
        <p className="text-sm text-gray-500 mb-4">Đang tải ma trận quyền…</p>
      ) : null}

      {!loading && !hasUsers ? (
        <>
          <div className="rounded border border-dashed border-violet-200 bg-violet-50/50 px-3 py-2 text-[12px] text-gray-800 mb-4 flex gap-2 items-start">
            <Shield className="w-4 h-4 text-violet-600 shrink-0 mt-0.5" />
            <span>
              <strong>User-based permissions</strong> — dữ liệu từ backend (bảng{" "}
              <code className="text-[11px]">user_fiam_permissions</code> ghi đè
              mặc định theo role).
            </span>
          </div>
          <PermissionsEmptyState />
        </>
      ) : null}

      {!loading && hasUsers ? (
        <>
          <div className="rounded border border-dashed border-violet-200 bg-violet-50/50 px-3 py-2 text-[12px] text-gray-800 mb-4 flex gap-2 items-start">
            <Shield className="w-4 h-4 text-violet-600 shrink-0 mt-0.5" />
            <span>
              API <code className="text-[11px] bg-white/80 px-1 rounded">PUT /api/company/permissions</code>{" "}
              lưu các ô khác mặc định theo role (Accountant / Manager / CompanyAdmin).
            </span>
          </div>

          <div className="rounded border border-gray-300 bg-white shadow-sm overflow-hidden min-w-0 flex flex-col max-h-[min(70vh,calc(100vh-200px))]">
            <div className="px-4 py-3 border-b border-gray-200 flex flex-wrap items-center justify-between gap-2 shrink-0 bg-white">
              <div className="flex items-center gap-2 text-sm font-semibold text-gray-900">
                <KeyRound className="w-4 h-4 text-violet-600" />
                Ma trận quyền theo nhân viên
              </div>
              <span className="text-[11px] text-gray-500">
                {tenantUsers.length} cột · {flatRows.length} quyền
              </span>
            </div>

            <div className="overflow-auto flex-1 min-h-0 relative">
              <table className="w-full text-[13px] min-w-[640px] border-collapse">
                <thead>
                  <tr className="border-b border-gray-200">
                    <th
                      scope="col"
                      className="sticky top-0 left-0 z-[35] text-left py-3 px-4 font-semibold text-gray-700 bg-[#f0f4f8] min-w-[240px] max-w-[280px] border-r border-b border-gray-200 shadow-[4px_0_12px_-6px_rgba(0,0,0,0.12)]"
                    >
                      Quyền
                    </th>
                    {tenantUsers.map((u) => (
                      <th
                        key={u.id}
                        scope="col"
                        className="sticky top-0 z-[25] py-3 px-3 text-center font-semibold text-gray-900 bg-[#f0f4f8] border-l border-b border-gray-200 min-w-[120px] max-w-[160px] whitespace-normal shadow-[0_1px_0_0_#e5e7eb]"
                      >
                        <span className="line-clamp-2" title={u.name}>
                          {u.name}
                        </span>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {flatRows.map((row, idx) => {
                    const showGroup =
                      idx === 0 || flatRows[idx - 1].group !== row.group
                    return (
                      <tr
                        key={row.key}
                        className="group hover:bg-violet-50/40 transition-colors"
                      >
                        <td
                          className={cn(
                            "py-2.5 px-4 align-middle sticky left-0 z-[15] border-r border-gray-100 max-w-[280px]",
                            "bg-white group-hover:bg-violet-50/50",
                            "shadow-[4px_0_12px_-6px_rgba(0,0,0,0.08)]"
                          )}
                        >
                          {showGroup ? (
                            <div className="mb-1.5">
                              <GroupBadge group={row.group} />
                            </div>
                          ) : null}
                          <div className="font-medium text-gray-900 leading-snug">
                            {row.label}
                          </div>
                          <code className="mt-0.5 block text-[10px] text-gray-400 font-mono">
                            {row.key}
                          </code>
                        </td>
                        {tenantUsers.map((u) => {
                          const allowed = grants[u.id]?.[row.key] ?? false
                          return (
                            <td
                              key={u.id}
                              className="py-2 px-2 text-center align-middle border-l border-gray-100 bg-white group-hover:bg-violet-50/30"
                            >
                              <PermissionToggle
                                allowed={allowed}
                                onChange={(v) => setCell(u.id, row.key, v)}
                                label={`${row.label} — ${u.name}`}
                              />
                            </td>
                          )
                        })}
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <div className="px-4 py-3 border-t border-gray-200 flex flex-wrap items-center gap-6 text-[11px] text-gray-600 shrink-0 bg-[#fafbfc]">
              <span className="inline-flex items-center gap-2">
                <span className="inline-flex size-7 items-center justify-center rounded-md border-2 border-emerald-500 bg-emerald-50 text-emerald-700">
                  <Check className="size-4 stroke-[2.5]" />
                </span>
                Đã bật (TRUE)
              </span>
              <span className="inline-flex items-center gap-2">
                <span className="inline-flex size-7 items-center justify-center rounded-md border-2 border-gray-300 bg-white text-gray-300">
                  <span className="size-4 rounded-sm border border-gray-300 bg-white block" />
                </span>
                Chưa bật (FALSE)
              </span>
            </div>
          </div>
        </>
      ) : null}
    </ErpWorkbenchShell>
  )
}
