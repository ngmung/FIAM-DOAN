import { useEffect, useMemo, useState, useCallback } from "react"
import {
  Mail,
  UserPlus,
  Lock,
  Unlock,
  Users,
  CheckCircle2,
  X,
  Upload,
  RefreshCw,
  Pencil,
  Eye,
  MoreHorizontal,
  Clock,
  Trash2,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { useAuthStore } from "@/stores/authStore"
import { authService } from "@/services/auth.service"
import { employeesService } from "@/services/employees.service"
import type { EmployeeDto } from "@/services/employees.service"
import { InvitationsPanel } from "@/pages/admin/InvitationsPanel"
import { cn } from "@/lib/utils"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

export type EmployeeRow = {
  id: string
  name: string
  email: string
  jobTitle: string
  roleKey: string
  statusUi: "active" | "locked" | "pending"
  phone: string | null
  joinedAt: string | null
}

const KPI_EMPTY_HINT = "Chưa có nhân viên trong công ty — gửi lời mời qua email"

function roleToJobTitle(role: string): string {
  const m: Record<string, string> = {
    CompanyAdmin: "Admin công ty",
    Accountant: "Kế toán",
    Manager: "Quản lý",
    SuperAdmin: "Quản trị hệ thống",
  }
  return m[role] ?? role
}

function mapEmployeeDto(r: EmployeeDto): EmployeeRow {
  const st = (r.status || "").toLowerCase()
  let statusUi: "active" | "locked" | "pending"
  if (st === "active") statusUi = "active"
  else if (st === "inactive") statusUi = "locked"
  else statusUi = "pending"

  return {
    id: String(r.id),
    name: r.full_name || r.username,
    email: r.email || "",
    jobTitle: roleToJobTitle(r.role),
    roleKey: r.role || "",
    statusUi,
    phone: r.phone?.trim() ? r.phone.trim() : null,
    joinedAt: r.joined_at ?? null,
  }
}

function fmtJoinDate(iso?: string | null) {
  if (!iso) return "—"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return "—"
  return d.toLocaleDateString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  })
}

function rolePillClass(role: string) {
  if (role === "Accountant")
    return "bg-sky-50 text-sky-800 border-sky-200"
  if (role === "Manager")
    return "bg-emerald-50 text-emerald-800 border-emerald-200"
  if (role === "CompanyAdmin")
    return "bg-violet-50 text-violet-800 border-violet-200"
  return "bg-slate-50 text-slate-800 border-slate-200"
}

function initials(name: string) {
  const p = name.trim().split(/\s+/)
  if (p.length === 0) return "?"
  if (p.length === 1) return p[0].slice(0, 2).toUpperCase()
  return (p[0][0] + p[p.length - 1][0]).toUpperCase()
}

function KpiCard({
  label,
  value,
  hint,
  secondaryHint,
  icon: Icon,
  iconClass,
}: {
  label: string
  value: string | number
  hint?: string
  secondaryHint?: string
  icon: typeof Users
  iconClass: string
}) {
  return (
    <div className="rounded-lg border border-gray-200 bg-white p-4 shadow-sm min-w-0 flex gap-3">
      <span
        className={cn(
          "inline-flex size-10 shrink-0 items-center justify-center rounded-lg border",
          iconClass
        )}
      >
        <Icon className="w-5 h-5" />
      </span>
      <div className="min-w-0">
        <div className="text-[11px] font-medium text-gray-500 uppercase tracking-wide">
          {label}
        </div>
        <div className="mt-0.5 text-2xl font-semibold text-gray-900 tabular-nums">
          {value}
        </div>
        {hint ? (
          <div className="mt-1 text-[11px] text-gray-500">{hint}</div>
        ) : null}
        {secondaryHint ? (
          <div className="mt-0.5 text-[11px] font-medium text-emerald-600">
            {secondaryHint}
          </div>
        ) : null}
      </div>
    </div>
  )
}

export function AdminUsersPage() {
  const currentUser = useAuthStore((s) => s.user)
  const canSendEmailInvite =
    currentUser?.role === "SuperAdmin" ||
    currentUser?.role === "CompanyAdmin"
  const canManageEmployeeStatus =
    currentUser?.role === "SuperAdmin" ||
    currentUser?.role === "CompanyAdmin"
  /** Danh sách nhân viên từ API; thêm thành viên chỉ qua lời mời email. */
  const [employees, setEmployees] = useState<EmployeeRow[]>([])
  const [search, setSearch] = useState("")
  const [statusFilter, setStatusFilter] = useState<string>("all")
  const [jobFilter, setJobFilter] = useState<string>("all")
  const [selected, setSelected] = useState<Set<string>>(() => new Set())
  const [page, setPage] = useState(1)
  const pageSize = 10

  const [inviteOpen, setInviteOpen] = useState(false)
  const [inviteEmail, setInviteEmail] = useState("")
  const [inviteFullName, setInviteFullName] = useState("")
  const [inviteRole, setInviteRole] = useState<string>("Manager")
  const [inviteCompanyId, setInviteCompanyId] = useState("")
  const [inviteError, setInviteError] = useState<string | null>(null)
  const [inviteSubmitting, setInviteSubmitting] = useState(false)
  const [inviteBanner, setInviteBanner] = useState<{
    kind: "success" | "error"
    text: string
  } | null>(null)

  const [userTab, setUserTab] = useState<"list" | "invitations">("list")
  const [companyScopeId, setCompanyScopeId] = useState<string>("")
  const [employeesLoading, setEmployeesLoading] = useState(false)
  const [statusBusy, setStatusBusy] = useState(false)
  const [removeBusy, setRemoveBusy] = useState(false)

  const isSuperAdmin = currentUser?.role === "SuperAdmin"

  const loadEmployeesFromApi = useCallback(async () => {
    if (!currentUser) return
    if (isSuperAdmin && !companyScopeId.trim()) {
      setEmployees([])
      return
    }
    setEmployeesLoading(true)
    try {
      const rows = await employeesService.listEmployees(
        isSuperAdmin ? companyScopeId.trim() : undefined
      )
      setEmployees(rows.map(mapEmployeeDto))
    } catch {
      setEmployees([])
    } finally {
      setEmployeesLoading(false)
    }
  }, [currentUser, isSuperAdmin, companyScopeId])

  useEffect(() => {
    setCompanyScopeId((prev) =>
      currentUser?.company_id != null && String(currentUser.company_id).trim()
        ? String(currentUser.company_id).trim()
        : prev
    )
  }, [currentUser?.company_id])

  useEffect(() => {
    if (userTab !== "list") return
    void loadEmployeesFromApi()
  }, [userTab, loadEmployeesFromApi])

  useEffect(() => {
    if (userTab === "invitations") setSelected(new Set())
  }, [userTab])

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return employees.filter((e) => {
      if (jobFilter !== "all" && e.jobTitle !== jobFilter) return false
      if (statusFilter !== "all" && e.statusUi !== statusFilter) return false
      if (!q) return true
      return (
        e.name.toLowerCase().includes(q) ||
        e.email.toLowerCase().includes(q) ||
        e.jobTitle.toLowerCase().includes(q) ||
        (e.phone && e.phone.includes(q))
      )
    })
  }, [employees, search, statusFilter, jobFilter])

  const jobTitles = useMemo(() => {
    const s = new Set(employees.map((e) => e.jobTitle))
    return Array.from(s).sort()
  }, [employees])

  const inviteRoleOptions = useMemo(() => {
    if (currentUser?.role === "SuperAdmin") {
      return [
        { value: "CompanyAdmin", label: "Admin công ty" },
        { value: "Accountant", label: "Kế toán" },
        { value: "Manager", label: "Quản lý" },
      ]
    }
    return [
      { value: "Accountant", label: "Kế toán" },
      { value: "Manager", label: "Quản lý" },
    ]
  }, [currentUser?.role])

  const hasData = employees.length > 0

  const kpis = hasData
    ? (() => {
        const list = employees
        const total = list.length
        const active = list.filter((e) => e.statusUi === "active").length
        const locked = list.filter((e) => e.statusUi === "locked").length
        const pending = list.filter((e) => e.statusUi === "pending").length
        const pct = (n: number) =>
          total ? `${((n / total) * 100).toFixed(1)}% tổng nhân viên` : "—"
        return {
          total,
          active,
          locked,
          pending,
          pctActive: pct(active),
          pctLocked: pct(locked),
          pctPending: pct(pending),
        }
      })()
    : null

  const totalPages =
    filtered.length === 0 ? 0 : Math.ceil(filtered.length / pageSize)
  const safePage =
    totalPages === 0 ? 1 : Math.min(page, Math.max(1, totalPages))
  const slice = filtered.slice((safePage - 1) * pageSize, safePage * pageSize)
  const from = filtered.length ? (safePage - 1) * pageSize + 1 : 0
  const to = Math.min(safePage * pageSize, filtered.length)

  const pageNums = useMemo(() => {
    if (totalPages <= 8) {
      return Array.from({ length: totalPages }, (_, i) => i + 1)
    }
    const s = new Set<number>([
      1,
      totalPages,
      safePage,
      safePage - 1,
      safePage + 1,
    ])
    return [...s].filter((p) => p >= 1 && p <= totalPages).sort((a, b) => a - b)
  }, [totalPages, safePage])

  const toggleRow = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const toggleAllVisible = () => {
    const ids = slice.map((r) => r.id)
    const allOn = ids.length > 0 && ids.every((id) => selected.has(id))
    setSelected((prev) => {
      const next = new Set(prev)
      if (allOn) ids.forEach((id) => next.delete(id))
      else ids.forEach((id) => next.add(id))
      return next
    })
  }

  const openInvite = () => {
    setInviteEmail("")
    setInviteFullName("")
    setInviteRole("Manager")
    setInviteCompanyId(isSuperAdmin ? companyScopeId.trim() : "")
    setInviteError(null)
    setInviteBanner(null)
    setInviteOpen(true)
  }

  const closeInvite = () => {
    setInviteOpen(false)
    setInviteError(null)
    setInviteSubmitting(false)
  }

  const submitInvite = async (e: React.FormEvent) => {
    e.preventDefault()
    const email = inviteEmail.trim().toLowerCase()
    if (!email) {
      setInviteError("Nhập email nhận lời mời.")
      return
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      setInviteError("Email không hợp lệ.")
      return
    }
    if (currentUser?.role === "SuperAdmin") {
      const cid = inviteCompanyId.trim()
      if (!cid) {
        setInviteError("Nhập mã công ty (ví dụ PB2025) cho tài khoản SuperAdmin.")
        return
      }
    }

    setInviteError(null)
    setInviteSubmitting(true)
    const companyId =
      currentUser?.role === "SuperAdmin" ? inviteCompanyId.trim() : undefined

    const res = await authService.invite({
      email,
      fullName: inviteFullName.trim() || undefined,
      role: inviteRole,
      companyId,
    })
    setInviteSubmitting(false)

    if (res.ok) {
      setInviteOpen(false)
      setInviteError(null)
      setInviteBanner({
        kind: "success",
        text:
          res.message ??
          "Đã gửi lời mời qua email.",
      })
      void loadEmployeesFromApi()
      setUserTab("invitations")
      return
    }
    setInviteError(res.message ?? "Không gửi được lời mời.")
  }

  const allVisibleSelected =
    slice.length > 0 && slice.every((r) => selected.has(r.id))

  const toggleLockOne = async (row: EmployeeRow) => {
    if (!canManageEmployeeStatus) return
    const cid = isSuperAdmin ? companyScopeId.trim() : undefined
    if (isSuperAdmin && !cid) {
      setInviteBanner({
        kind: "error",
        text: "Nhập mã công ty (SuperAdmin) trước khi khóa/mở khóa.",
      })
      return
    }
    if (row.id === String(currentUser?.id) && row.statusUi === "active") {
      setInviteBanner({
        kind: "error",
        text: "Không thể tự khóa tài khoản của chính mình.",
      })
      return
    }
    if (row.statusUi === "pending") {
      setInviteBanner({
        kind: "error",
        text: "Tài khoản chưa kích hoạt — xử lý qua duyệt đăng ký hoặc mời email.",
      })
      return
    }
    const next: "active" | "inactive" =
      row.statusUi === "active" ? "inactive" : "active"
    setStatusBusy(true)
    try {
      const res = await employeesService.setEmployeeStatus(
        Number(row.id),
        next,
        cid || undefined
      )
      if (!res.ok) {
        setInviteBanner({
          kind: "error",
          text: res.message ?? "Thao tác thất bại.",
        })
        return
      }
      await loadEmployeesFromApi()
      setInviteBanner({
        kind: "success",
        text:
          next === "inactive"
            ? "Đã khóa tài khoản."
            : "Đã mở khóa — nhân viên có thể đăng nhập lại.",
      })
    } finally {
      setStatusBusy(false)
    }
  }

  const removeEmployeeOne = async (row: EmployeeRow) => {
    if (!canManageEmployeeStatus) return
    const cid = isSuperAdmin ? companyScopeId.trim() : undefined
    if (isSuperAdmin && !cid) {
      setInviteBanner({
        kind: "error",
        text: "Nhập mã công ty (SuperAdmin) trước khi gỡ nhân viên.",
      })
      return
    }
    if (row.id === String(currentUser?.id)) {
      setInviteBanner({ kind: "error", text: "Không thể gỡ chính mình." })
      return
    }
    if (row.roleKey === "SuperAdmin") {
      setInviteBanner({ kind: "error", text: "Không thể xóa SuperAdmin." })
      return
    }
    if (row.roleKey === "CompanyAdmin" && !isSuperAdmin) {
      setInviteBanner({
        kind: "error",
        text: "Chỉ SuperAdmin mới gỡ được Admin công ty.",
      })
      return
    }
    const ok = window.confirm(
      `Gỡ "${row.name}" khỏi công ty?\n\nNếu người này không thuộc công ty nào khác, tài khoản sẽ bị xóa và bạn có thể mời lại cùng email.`
    )
    if (!ok) return
    setRemoveBusy(true)
    try {
      const res = await employeesService.removeEmployeeFromCompany(
        Number(row.id),
        cid || undefined
      )
      if (!res.ok) {
        setInviteBanner({
          kind: "error",
          text: res.message ?? "Không gỡ được nhân viên.",
        })
        return
      }
      await loadEmployeesFromApi()
      setInviteBanner({
        kind: "success",
        text: res.message ?? "Đã gỡ nhân viên.",
      })
    } finally {
      setRemoveBusy(false)
    }
  }

  useEffect(() => {
    if (!inviteOpen) return
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setInviteOpen(false)
        setInviteError(null)
        setInviteSubmitting(false)
      }
    }
    document.addEventListener("keydown", onKey)
    return () => document.removeEventListener("keydown", onKey)
  }, [inviteOpen])

  const pageSubtitle =
    userTab === "list"
      ? "Quản lý danh sách nhân viên và thông tin tài khoản."
      : "Quản lý nhân viên và lời mời tham gia hệ thống."

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Quản trị" }, { label: "Nhân viên" }]}
      title="Nhân viên"
      subtitle={pageSubtitle}
      actions={
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="rounded-md border-gray-300 text-gray-800 tracking-normal normal-case font-medium"
            disabled
            title="Nhập danh sách từ Excel — tính năng sắp có."
          >
            <Upload className="w-3.5 h-3.5" />
            Nhập từ Excel
          </Button>
          <Button
            type="button"
            size="sm"
            className="rounded-md bg-violet-600 hover:bg-violet-700 text-white tracking-normal normal-case font-medium disabled:opacity-50"
            onClick={openInvite}
            disabled={!canSendEmailInvite}
            title={
              canSendEmailInvite
                ? undefined
                : "Chỉ Admin công ty hoặc SuperAdmin được gửi lời mời."
            }
          >
            <UserPlus className="w-3.5 h-3.5" />
            Mời nhân viên
          </Button>
        </div>
      }
    >
      <div className="flex flex-wrap gap-2 mb-4 border-b border-gray-200 pb-2">
        <button
          type="button"
          className={cn(
            "rounded-t px-4 py-2 text-sm font-medium border-b-2 transition-colors",
            userTab === "list"
              ? "border-violet-600 text-violet-800"
              : "border-transparent text-gray-500 hover:text-gray-800"
          )}
          onClick={() => setUserTab("list")}
        >
          Danh sách nhân viên
        </button>
        <button
          type="button"
          className={cn(
            "rounded-t px-4 py-2 text-sm font-medium border-b-2 transition-colors",
            userTab === "invitations"
              ? "border-violet-600 text-violet-800"
              : "border-transparent text-gray-500 hover:text-gray-800"
          )}
          onClick={() => setUserTab("invitations")}
        >
          Lời mời đã gửi
        </button>
      </div>

      {inviteBanner ? (
        <div
          className={cn(
            "mb-4 flex gap-3 rounded border px-3 py-2.5 text-sm",
            inviteBanner.kind === "success"
              ? "border-emerald-200 bg-emerald-50 text-emerald-950"
              : "border-red-200 bg-red-50 text-red-950"
          )}
          role="status"
        >
          <span className="min-w-0 flex-1">{inviteBanner.text}</span>
          <button
            type="button"
            className="shrink-0 rounded px-2 text-xs font-medium text-gray-600 hover:bg-black/5"
            onClick={() => setInviteBanner(null)}
          >
            Đóng
          </button>
        </div>
      ) : null}

      {userTab === "invitations" ? (
        <InvitationsPanel
          companyScopeId={isSuperAdmin ? companyScopeId : null}
          superAdmin={isSuperAdmin}
          onScopeChange={setCompanyScopeId}
        />
      ) : (
        <>
          {isSuperAdmin ? (
            <div className="mb-3 flex flex-wrap gap-2 items-end rounded border border-amber-100 bg-amber-50/50 px-3 py-2">
              <div className="flex-1 min-w-[200px] space-y-1">
                <Label className="text-xs text-gray-700">
                  Mã công ty (xem nhân viên)
                </Label>
                <Input
                  value={companyScopeId}
                  onChange={(e) => setCompanyScopeId(e.target.value)}
                  placeholder="PB2025"
                  className="h-9 rounded border-gray-300"
                />
              </div>
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="rounded"
                onClick={() => void loadEmployeesFromApi()}
              >
                Tải danh sách
              </Button>
            </div>
          ) : null}
          {employeesLoading ? (
            <p className="text-xs text-gray-500 mb-2">Đang tải nhân viên…</p>
          ) : null}
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3 mb-4">
            <KpiCard
              label="Tổng nhân viên"
              value={kpis?.total ?? "—"}
              hint={kpis ? undefined : KPI_EMPTY_HINT}
              secondaryHint={
                kpis && kpis.total > 0
                  ? "Theo danh sách hiện tại"
                  : undefined
              }
              icon={Users}
              iconClass="bg-violet-50 text-violet-700 border-violet-200"
            />
            <KpiCard
              label="Đang hoạt động"
              value={kpis?.active ?? "—"}
              hint={kpis?.pctActive ?? KPI_EMPTY_HINT}
              icon={CheckCircle2}
              iconClass="bg-emerald-50 text-emerald-700 border-emerald-200"
            />
            <KpiCard
              label="Đã khóa"
              value={kpis?.locked ?? "—"}
              hint={kpis?.pctLocked ?? KPI_EMPTY_HINT}
              icon={Lock}
              iconClass="bg-amber-50 text-amber-700 border-amber-200"
            />
            <KpiCard
              label="Chờ xác nhận"
              value={kpis?.pending ?? "—"}
              hint={kpis?.pctPending ?? KPI_EMPTY_HINT}
              icon={Clock}
              iconClass="bg-sky-50 text-sky-700 border-sky-200"
            />
          </div>

      <div className="rounded-lg border border-gray-200 bg-white shadow-sm overflow-hidden">
        <div className="p-3 border-b border-gray-200 flex flex-col gap-2 lg:flex-row lg:items-center lg:gap-3">
          <input
            type="search"
            placeholder="Tìm kiếm nhân viên…"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value)
              setPage(1)
            }}
            className="flex-1 min-w-0 h-9 px-3 border border-gray-300 text-sm rounded-md focus:outline-none focus:ring-2 focus:ring-violet-500/30 focus:border-violet-400"
          />
          <div className="flex flex-wrap gap-2 flex-1 lg:justify-end items-center">
            <select
              value={jobFilter}
              onChange={(e) => {
                setJobFilter(e.target.value)
                setPage(1)
              }}
              className="h-9 px-2 border border-gray-300 rounded-md text-sm bg-white min-w-[160px]"
            >
              <option value="all">Vai trò: Tất cả</option>
              {jobTitles.map((j) => (
                <option key={j} value={j}>
                  {j}
                </option>
              ))}
            </select>
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value)
                setPage(1)
              }}
              className="h-9 px-2 border border-gray-300 rounded-md text-sm bg-white min-w-[170px]"
            >
              <option value="all">Trạng thái: Tất cả</option>
              <option value="active">Đang hoạt động</option>
              <option value="locked">Đã khóa</option>
              <option value="pending">Chờ xác nhận</option>
            </select>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="rounded-md border-gray-300 h-9 gap-1.5"
              onClick={() => void loadEmployeesFromApi()}
              disabled={employeesLoading}
            >
              <RefreshCw
                className={cn(
                  "w-3.5 h-3.5",
                  employeesLoading && "animate-spin"
                )}
              />
              Làm mới
            </Button>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-[13px]">
            <thead>
              <tr className="bg-[#f8fafc] text-gray-600 border-b border-gray-200 text-[11px] uppercase tracking-wide">
                <th className="py-3 px-3 w-10">
                  <input
                    type="checkbox"
                    className="rounded border-gray-300"
                    checked={allVisibleSelected}
                    disabled={slice.length === 0}
                    onChange={toggleAllVisible}
                    aria-label="Chọn tất cả trên trang"
                  />
                </th>
                <th className="py-3 px-2 font-semibold min-w-[180px]">
                  Nhân viên
                </th>
                <th className="py-3 px-2 font-semibold min-w-[100px]">
                  Vai trò
                </th>
                <th className="py-3 px-2 font-semibold min-w-[200px]">
                  Email
                </th>
                <th className="py-3 px-2 font-semibold min-w-[120px]">
                  Số điện thoại
                </th>
                <th className="py-3 px-2 font-semibold min-w-[130px]">
                  Trạng thái
                </th>
                <th className="py-3 px-2 font-semibold min-w-[110px]">
                  Ngày tham gia
                </th>
                <th className="py-3 px-2 font-semibold text-right min-w-[120px]">
                  Thao tác
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {slice.length === 0 ? (
                <tr>
                  <td
                    colSpan={8}
                    className="py-14 px-4 text-center text-sm text-gray-500"
                  >
                    <p className="font-medium text-gray-800">Chưa có nhân viên</p>
                    <p className="mt-2 max-w-md mx-auto">
                      Dùng <b className="text-gray-800">Mời nhân viên</b> để gửi
                      lời mời. Người được mời hoàn tất kích hoạt qua liên kết
                      trong email.
                    </p>
                  </td>
                </tr>
              ) : (
                slice.map((row) => {
                  const isYou = Boolean(
                    currentUser?.name && row.name === currentUser.name
                  )
                  const checked = selected.has(row.id)
                  const showRowLock =
                    canManageEmployeeStatus &&
                    (row.statusUi === "active" || row.statusUi === "locked")
                  const showRemoveEmployee =
                    canManageEmployeeStatus &&
                    row.id !== String(currentUser?.id) &&
                    row.roleKey !== "SuperAdmin" &&
                    (row.roleKey !== "CompanyAdmin" || isSuperAdmin)
                  return (
                    <tr key={row.id} className="hover:bg-gray-50/80">
                      <td className="py-3 px-3 align-middle">
                        <input
                          type="checkbox"
                          className="rounded border-gray-300"
                          checked={checked}
                          onChange={() => toggleRow(row.id)}
                          aria-label={`Chọn ${row.name}`}
                        />
                      </td>
                      <td className="py-3 px-2">
                        <div className="flex items-center gap-3">
                          <Avatar className="size-9 border border-gray-200 rounded-full">
                            <AvatarFallback className="text-xs font-semibold bg-violet-50 text-violet-800 rounded-full">
                              {initials(row.name)}
                            </AvatarFallback>
                          </Avatar>
                          <div className="min-w-0">
                            <div className="flex items-center gap-2 flex-wrap">
                              <span className="font-semibold text-gray-900 truncate">
                                {row.name}
                              </span>
                              {isYou ? (
                                <span className="text-[10px] font-semibold uppercase tracking-wide px-1.5 py-0.5 rounded bg-violet-100 text-violet-800">
                                  Bạn
                                </span>
                              ) : null}
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="py-3 px-2">
                        <span
                          className={cn(
                            "inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold",
                            rolePillClass(row.roleKey)
                          )}
                        >
                          {row.jobTitle}
                        </span>
                      </td>
                      <td className="py-3 px-2">
                        <span className="inline-flex items-center gap-1.5 text-gray-800">
                          <Mail className="w-3.5 h-3.5 text-gray-400 shrink-0" />
                          <span className="truncate">{row.email}</span>
                        </span>
                      </td>
                      <td className="py-3 px-2 text-gray-700 tabular-nums">
                        {row.phone ?? "—"}
                      </td>
                      <td className="py-3 px-2">
                        {row.statusUi === "active" ? (
                          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-800">
                            <span className="size-1.5 rounded-full bg-emerald-500" />
                            Đang hoạt động
                          </span>
                        ) : row.statusUi === "locked" ? (
                          <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-900">
                            <span className="size-1.5 rounded-full bg-amber-500" />
                            Đã khóa
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50/80 px-2.5 py-0.5 text-[11px] font-semibold text-amber-900">
                            <span className="size-1.5 rounded-full bg-amber-400" />
                            Chờ xác nhận
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-2 tabular-nums text-gray-700">
                        {fmtJoinDate(row.joinedAt)}
                      </td>
                      <td className="py-3 px-2 text-right">
                        <div className="inline-flex items-center justify-end gap-0.5">
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            className="size-8 rounded-md text-gray-500 hover:text-violet-700"
                            disabled
                            title="Chỉnh sửa — sắp tích hợp"
                          >
                            <Pencil className="size-4" />
                          </Button>
                          {showRowLock ? (
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon"
                              className="size-8 rounded-md text-gray-500 hover:text-violet-700 disabled:opacity-40"
                              disabled={
                                statusBusy ||
                                removeBusy ||
                                (row.statusUi === "active" &&
                                  row.id === String(currentUser?.id))
                              }
                              title={
                                row.statusUi === "active"
                                  ? "Khóa tài khoản"
                                  : "Mở khóa tài khoản"
                              }
                              onClick={() => void toggleLockOne(row)}
                            >
                              {row.statusUi === "active" ? (
                                <Lock className="size-4" />
                              ) : (
                                <Unlock className="size-4" />
                              )}
                            </Button>
                          ) : (
                            <Button
                              type="button"
                              variant="ghost"
                              size="icon"
                              className="size-8 rounded-md text-gray-300"
                              disabled
                              title="Khóa/mở khóa không áp dụng cho trạng thái này"
                            >
                              <Lock className="size-4" />
                            </Button>
                          )}
                          <DropdownMenu>
                            <DropdownMenuTrigger asChild>
                              <Button
                                type="button"
                                variant="ghost"
                                size="icon"
                                className="size-8 rounded-md text-gray-500 hover:text-violet-700"
                              >
                                <MoreHorizontal className="size-4" />
                              </Button>
                            </DropdownMenuTrigger>
                            <DropdownMenuContent align="end" className="w-52">
                              <DropdownMenuItem disabled>
                                <Eye className="size-4 mr-2" />
                                Xem chi tiết
                              </DropdownMenuItem>
                              <DropdownMenuItem disabled>
                                Đặt lại mật khẩu
                              </DropdownMenuItem>
                              {showRemoveEmployee ? (
                                <DropdownMenuItem
                                  className="text-red-700 focus:text-red-800"
                                  disabled={removeBusy || statusBusy}
                                  onClick={() => void removeEmployeeOne(row)}
                                >
                                  <Trash2 className="size-4 mr-2" />
                                  Gỡ khỏi công ty…
                                </DropdownMenuItem>
                              ) : null}
                            </DropdownMenuContent>
                          </DropdownMenu>
                        </div>
                      </td>
                    </tr>
                  )
                })
              )}
            </tbody>
          </table>
        </div>

        <div className="px-4 py-3 border-t border-gray-200 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between text-xs text-gray-600">
          <span>
            {filtered.length === 0
              ? "0 nhân viên"
              : `Hiển thị ${from} – ${to} / ${filtered.length} nhân viên`}
          </span>
          <div className="flex flex-wrap items-center gap-2 justify-end">
            <div className="flex items-center gap-1">
              <button
                type="button"
                disabled={totalPages <= 1 || safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="px-2 py-1 rounded-md border border-gray-300 bg-white disabled:opacity-40"
              >
                ←
              </button>
              {totalPages > 0
                ? pageNums.map((pnum) => (
                      <button
                        key={pnum}
                        type="button"
                        onClick={() => setPage(pnum)}
                        className={cn(
                          "min-w-8 px-2 py-1 rounded-md border text-xs font-medium tabular-nums",
                          pnum === safePage
                            ? "border-violet-600 bg-violet-50 text-violet-800"
                            : "border-gray-300 bg-white text-gray-700 hover:bg-gray-50"
                        )}
                      >
                        {pnum}
                      </button>
                    ))
                : null}
              <button
                type="button"
                disabled={totalPages <= 1 || safePage >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="px-2 py-1 rounded-md border border-gray-300 bg-white disabled:opacity-40"
              >
                →
              </button>
            </div>
            <span className="text-gray-400 pl-1">{pageSize} / trang</span>
          </div>
        </div>
      </div>
        </>
      )}

      {inviteOpen ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/45"
          role="presentation"
          onMouseDown={(e) => {
            if (inviteSubmitting) return
            if (e.target === e.currentTarget) closeInvite()
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="invite-title"
            className="w-full max-w-md rounded-lg border border-gray-200 bg-white shadow-xl"
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3 border-b border-gray-100 px-4 py-3">
              <div>
                <h2
                  id="invite-title"
                  className="text-base font-semibold text-gray-900"
                >
                  Mời nhân viên
                </h2>
                <p className="text-xs text-gray-500 mt-0.5">
                  Nhập email và vai trò. Người nhận sẽ nhận thư với liên kết để
                  đặt mật khẩu và tham gia công ty.
                </p>
              </div>
              <button
                type="button"
                className="rounded p-1 text-gray-400 hover:text-gray-700 hover:bg-gray-100"
                aria-label="Đóng"
                onClick={closeInvite}
              >
                <X className="size-5" />
              </button>
            </div>
            <form onSubmit={submitInvite} className="p-4 space-y-4">
              {inviteError ? (
                <p className="text-xs text-red-700 bg-red-50 border border-red-200 rounded px-2 py-1.5">
                  {inviteError}
                </p>
              ) : null}
              <div className="space-y-1.5">
                <Label
                  htmlFor="invite-email"
                  className="normal-case tracking-normal text-gray-700"
                >
                  Email
                </Label>
                <Input
                  id="invite-email"
                  type="email"
                  autoComplete="email"
                  placeholder="email@khach.vn"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  className="rounded border border-gray-300 bg-white px-3 h-10"
                />
              </div>
              <div className="space-y-1.5">
                <Label
                  htmlFor="invite-name"
                  className="normal-case tracking-normal text-gray-700"
                >
                  Họ tên{" "}
                  <span className="text-gray-400 font-normal">(khuyến nghị)</span>
                </Label>
                <Input
                  id="invite-name"
                  type="text"
                  autoComplete="name"
                  placeholder="Họ và tên"
                  value={inviteFullName}
                  onChange={(e) => setInviteFullName(e.target.value)}
                  className="rounded border border-gray-300 bg-white px-3 h-10"
                />
              </div>
              <div className="space-y-1.5">
                <Label
                  htmlFor="invite-role"
                  className="normal-case tracking-normal text-gray-700"
                >
                  Vai trò
                </Label>
                <select
                  id="invite-role"
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value)}
                  className="w-full h-10 rounded border border-gray-300 bg-white px-3 text-sm text-gray-900"
                >
                  {inviteRoleOptions.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </div>
              {currentUser?.role === "SuperAdmin" ? (
                <div className="space-y-1.5">
                  <Label
                    htmlFor="invite-company-id"
                    className="normal-case tracking-normal text-gray-700"
                  >
                    Mã công ty
                  </Label>
                  <Input
                    id="invite-company-id"
                    type="text"
                    placeholder="PB2025"
                    value={inviteCompanyId}
                    onChange={(e) => setInviteCompanyId(e.target.value)}
                    className="rounded border border-gray-300 bg-white px-3 h-10"
                  />
                  <p className="text-[11px] text-gray-500">
                    SuperAdmin chọn mã công ty nhận lời mời (ví dụ mã doanh
                    nghiệp đã đăng ký trong hệ thống).
                  </p>
                </div>
              ) : null}
              <p className="text-xs text-gray-500">
                Nếu không thấy email sau vài phút, kiểm tra mục thư rác hoặc
                spam.
              </p>
              <div className="flex justify-end gap-2 pt-2 border-t border-gray-100">
                <Button
                  type="button"
                  variant="outline"
                  className="rounded border-gray-300 normal-case tracking-normal"
                  onClick={closeInvite}
                  disabled={inviteSubmitting}
                >
                  Hủy
                </Button>
                <Button
                  type="submit"
                  disabled={inviteSubmitting}
                  className="rounded bg-violet-600 hover:bg-violet-700 text-white normal-case tracking-normal disabled:opacity-60"
                >
                  {inviteSubmitting ? "Đang gửi…" : "Gửi lời mời"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      ) : null}
    </ErpWorkbenchShell>
  )
}
