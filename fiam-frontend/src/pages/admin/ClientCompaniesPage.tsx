/**
 * ClientCompaniesPage — Quản lý công ty khách hàng
 * Route: /admin/companies
 * Quyền: CompanyAdmin (chỉ thấy công ty của mình), SuperAdmin (tất cả)
 */
import { useState, useEffect } from "react"
import { useNavigate } from "react-router-dom"
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import {
  Building2,
  Plus,
  Users,
  Trash2,
  UserPlus,
  RefreshCw,
  X,
  ChevronRight,
  CheckCircle2,
  AlertCircle,
  Loader2,
  CheckCircle,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { useAuthStore } from "@/stores/authStore"
import { useSelectedCompanyStore } from "@/stores/selectedCompanyStore"
import {
  companyAdminService,
  type ClientCompany,
  type CompanyMember,
  type CreateCompanyPayload,
} from "@/services/companyAdmin.service"
import { employeesService, type EmployeeDto } from "@/services/employees.service"

// ─── Shared input class (box style, overrides base underline Input) ──────────
const inputCls =
  "w-full h-11 rounded-xl border border-[#dbe3ef] bg-white px-3.5 text-sm text-slate-800 " +
  "placeholder:text-slate-400 transition-all outline-none " +
  "hover:border-slate-300 " +
  "focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/15 " +
  "disabled:opacity-60 disabled:cursor-not-allowed"

// ─── Field wrapper with label + inline error ─────────────────────────────────
function Field({
  label,
  required,
  error,
  children,
}: {
  label: string
  required?: boolean
  error?: string
  children: React.ReactNode
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <label className="text-xs font-semibold text-slate-600">
        {label}
        {required && <span className="text-rose-500 ml-0.5">*</span>}
      </label>
      {children}
      {error && (
        <p className="flex items-center gap-1 text-xs text-rose-600">
          <AlertCircle className="h-3 w-3 shrink-0" />
          {error}
        </p>
      )}
    </div>
  )
}

// ─── Inline toast banner ──────────────────────────────────────────────────────
function Toast({
  type,
  message,
  onDismiss,
}: {
  type: "success" | "error"
  message: string
  onDismiss: () => void
}) {
  useEffect(() => {
    if (type === "success") {
      const t = setTimeout(onDismiss, 3000)
      return () => clearTimeout(t)
    }
  }, [type, onDismiss])

  const cls =
    type === "success"
      ? "bg-emerald-50 border-emerald-200 text-emerald-800"
      : "bg-rose-50 border-rose-200 text-rose-700"

  return (
    <div
      className={`flex items-start gap-2 rounded-xl border px-3.5 py-3 text-sm ${cls}`}
    >
      {type === "success" ? (
        <CheckCircle className="h-4 w-4 shrink-0 mt-0.5" />
      ) : (
        <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
      )}
      <span className="flex-1 text-sm">{message}</span>
      <button onClick={onDismiss} className="shrink-0 opacity-60 hover:opacity-100">
        <X className="h-3.5 w-3.5" />
      </button>
    </div>
  )
}

// ─── Validation ───────────────────────────────────────────────────────────────
type FormErrors = Partial<Record<keyof CreateCompanyPayload, string>>

function validateForm(form: CreateCompanyPayload): FormErrors {
  const errs: FormErrors = {}
  if (!form.name.trim()) {
    errs.name = "Tên công ty không được để trống."
  } else if (form.name.trim().length < 2) {
    errs.name = "Tên công ty phải có ít nhất 2 ký tự."
  }
  if (form.tax && !/^\d{10,13}$/.test(form.tax.trim())) {
    errs.tax = "Mã số thuế phải gồm 10–13 chữ số."
  }
  if (form.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim())) {
    errs.email = "Email không đúng định dạng."
  }
  return errs
}

// ─── Create company modal (redesigned) ───────────────────────────────────────
function CreateCompanyModal({
  open,
  onClose,
  onCreated,
}: {
  open: boolean
  onClose: () => void
  onCreated: (id: string) => void
}) {
  const qc = useQueryClient()
  const emptyForm: CreateCompanyPayload = {
    name: "",
    tax: "",
    industry: "",
    phone: "",
    city: "",
    email: "",
  }
  const [form, setForm] = useState<CreateCompanyPayload>(emptyForm)
  const [errors, setErrors] = useState<FormErrors>({})
  const [serverMsg, setServerMsg] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  )

  const reset = () => {
    setForm(emptyForm)
    setErrors({})
    setServerMsg(null)
  }

  const handleClose = () => {
    reset()
    onClose()
  }

  const mutation = useMutation({
    mutationFn: (payload: CreateCompanyPayload) =>
      companyAdminService.createClientCompany(payload),
    onSuccess: (res) => {
      if (!res.ok) {
        setServerMsg({ type: "error", text: res.message })
        return
      }
      setServerMsg({
        type: "success",
        text: `Đã tạo "${form.name.trim()}" thành công!`,
      })
      void qc.invalidateQueries({ queryKey: ["my-companies"] })
      onCreated(res.company_id ?? "")
      setTimeout(() => {
        reset()
        onClose()
      }, 1400)
    },
    onError: () =>
      setServerMsg({ type: "error", text: "Lỗi kết nối server. Vui lòng thử lại." }),
  })

  const handleSubmit = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const errs = validateForm(form)
    setErrors(errs)
    if (Object.keys(errs).length > 0) return
    setServerMsg(null)
    const payload: CreateCompanyPayload = { name: form.name.trim() }
    if (form.tax?.trim())      payload.tax      = form.tax.trim()
    if (form.industry?.trim()) payload.industry = form.industry.trim()
    if (form.phone?.trim())    payload.phone    = form.phone.trim()
    if (form.city?.trim())     payload.city     = form.city.trim()
    if (form.email?.trim())    payload.email    = form.email.trim()
    mutation.mutate(payload)
  }

  const set = (key: keyof CreateCompanyPayload) => (e: React.ChangeEvent<HTMLInputElement>) => {
    setForm((p) => ({ ...p, [key]: e.target.value }))
    if (errors[key]) setErrors((p) => ({ ...p, [key]: undefined }))
  }

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ background: "rgba(15,23,42,0.45)", backdropFilter: "blur(4px)" }}
      onClick={(e) => e.target === e.currentTarget && handleClose()}
    >
      <div
        className="w-full max-w-lg overflow-hidden rounded-2xl bg-white"
        style={{ boxShadow: "0 24px 64px -12px rgba(15,23,42,0.22), 0 0 0 1px rgba(226,232,240,0.8)" }}
      >
        {/* ── Header ── */}
        <div className="flex items-start justify-between gap-3 px-6 pt-6 pb-5 border-b border-slate-100">
          <div className="flex items-center gap-3">
            <div
              className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl"
              style={{ background: "linear-gradient(135deg,#eef2ff 0%,#e0e7ff 100%)" }}
            >
              <Building2 className="h-5 w-5 text-indigo-600" />
            </div>
            <div>
              <h2 className="text-[15px] font-bold text-slate-900 leading-snug">
                Thêm công ty khách hàng
              </h2>
              <p className="mt-0.5 text-xs text-slate-500 leading-snug">
                Tạo tenant để upload dữ liệu, chạy pipeline và xem dashboard riêng.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleClose}
            className="mt-0.5 shrink-0 rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 transition-colors"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* ── Form body ── */}
        <form onSubmit={handleSubmit} className="px-6 py-5">
          <div className="flex flex-col gap-4">
            {/* Toast banner */}
            {serverMsg && (
              <Toast
                type={serverMsg.type}
                message={serverMsg.text}
                onDismiss={() => setServerMsg(null)}
              />
            )}

            {/* Tên công ty — full width */}
            <Field label="Tên công ty" required error={errors.name}>
              <input
                className={inputCls}
                placeholder="Ví dụ: CÔNG TY TNHH ABC VIỆT NAM"
                value={form.name}
                onChange={set("name")}
                autoFocus
              />
            </Field>

            {/* Mã số thuế + Tỉnh/TP — 2 cols */}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Mã số thuế" error={errors.tax}>
                <input
                  className={inputCls}
                  placeholder="0123456789"
                  value={form.tax}
                  onChange={set("tax")}
                  inputMode="numeric"
                />
              </Field>
              <Field label="Tỉnh / Thành phố">
                <input
                  className={inputCls}
                  placeholder="Hà Nội, TP. HCM…"
                  value={form.city}
                  onChange={set("city")}
                />
              </Field>
            </div>

            {/* Ngành nghề — full width */}
            <Field label="Ngành nghề">
              <input
                className={inputCls}
                placeholder="Thương mại, Sản xuất, Xây dựng…"
                value={form.industry}
                onChange={set("industry")}
              />
            </Field>

            {/* Điện thoại + Email — 2 cols */}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Số điện thoại">
                <input
                  className={inputCls}
                  placeholder="024 xxxx xxxx"
                  value={form.phone}
                  onChange={set("phone")}
                  inputMode="tel"
                />
              </Field>
              <Field label="Email liên hệ" error={errors.email}>
                <input
                  type="email"
                  className={inputCls}
                  placeholder="contact@company.vn"
                  value={form.email}
                  onChange={set("email")}
                />
              </Field>
            </div>
          </div>

          {/* ── Footer buttons ── */}
          <div className="mt-6 flex items-center justify-end gap-2 border-t border-slate-100 pt-5">
            <button
              type="button"
              onClick={handleClose}
              disabled={mutation.isPending}
              className="h-9 rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-600 hover:bg-slate-50 hover:border-slate-300 transition-colors disabled:opacity-50"
            >
              Hủy
            </button>
            <button
              type="submit"
              disabled={mutation.isPending || !form.name.trim()}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-indigo-600 px-5 text-sm font-semibold text-white shadow-sm hover:bg-indigo-700 active:bg-indigo-800 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {mutation.isPending ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Đang tạo…
                </>
              ) : (
                <>
                  <Plus className="h-3.5 w-3.5" />
                  Tạo công ty
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// ─── Status badge ─────────────────────────────────────────────────────────────
function StatusBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    active: "bg-emerald-100 text-emerald-700",
    pending: "bg-amber-100 text-amber-700",
    inactive: "bg-slate-100 text-slate-500",
    rejected: "bg-rose-100 text-rose-600",
  }
  const label: Record<string, string> = {
    active: "Hoạt động",
    pending: "Chờ duyệt",
    inactive: "Tạm ngưng",
    rejected: "Từ chối",
  }
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ${map[status] ?? "bg-slate-100 text-slate-500"}`}
    >
      {label[status] ?? status}
    </span>
  )
}

// ─── Member management modal ──────────────────────────────────────────────────
function MembersModal({
  company,
  open,
  onClose,
}: {
  company: ClientCompany | null
  open: boolean
  onClose: () => void
}) {
  const qc = useQueryClient()
  const user = useAuthStore((s) => s.user)
  const [addUserId, setAddUserId] = useState("")
  const [addMsg, setAddMsg] = useState("")
  const [addErr, setAddErr] = useState("")

  const { data: members = [], isLoading: membersLoading } = useQuery<CompanyMember[]>({
    queryKey: ["company-members", company?.id],
    queryFn: () => companyAdminService.getCompanyMembers(company!.id),
    enabled: open && !!company?.id,
  })

  const { data: employees = [] } = useQuery<EmployeeDto[]>({
    queryKey: ["employees-for-assign"],
    queryFn: () => employeesService.listEmployees(),
    enabled: open,
  })

  const addMutation = useMutation({
    mutationFn: ({ cid, uid }: { cid: string; uid: number }) =>
      companyAdminService.addCompanyMember(cid, uid),
    onSuccess: (res) => {
      if (!res.ok) { setAddErr(res.message); return }
      setAddMsg(res.message)
      setAddUserId("")
      setAddErr("")
      void qc.invalidateQueries({ queryKey: ["company-members", company?.id] })
      void qc.invalidateQueries({ queryKey: ["my-companies"] })
    },
    onError: () => setAddErr("Lỗi kết nối. Thử lại."),
  })

  const removeMutation = useMutation({
    mutationFn: ({ cid, uid }: { cid: string; uid: number }) =>
      companyAdminService.removeCompanyMember(cid, uid),
    onSuccess: (res) => {
      if (!res.ok) return
      void qc.invalidateQueries({ queryKey: ["company-members", company?.id] })
      void qc.invalidateQueries({ queryKey: ["my-companies"] })
    },
  })

  const memberIds = new Set(members.map((m) => m.user_id))
  const availableEmployees = employees.filter((e) => !memberIds.has(e.id))

  const handleAdd = () => {
    const uid = parseInt(addUserId, 10)
    if (!uid || !company) { setAddErr("Chọn nhân viên cần gán."); return }
    setAddErr(""); setAddMsg("")
    addMutation.mutate({ cid: company.id, uid })
  }

  const ROLE_VI: Record<string, string> = {
    CompanyAdmin: "Admin",
    Accountant: "Kế toán",
    Manager: "Quản lý",
    SuperAdmin: "SuperAdmin",
  }

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ background: "rgba(15,23,42,0.45)", backdropFilter: "blur(4px)" }}
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        className="w-full max-w-lg overflow-hidden rounded-2xl bg-white"
        style={{ boxShadow: "0 24px 64px -12px rgba(15,23,42,0.22), 0 0 0 1px rgba(226,232,240,0.8)" }}
      >
        <div className="flex items-center justify-between border-b border-slate-100 px-6 py-4">
          <div>
            <h2 className="text-[15px] font-bold text-slate-900">Thành viên</h2>
            <p className="mt-0.5 text-xs text-slate-500 truncate max-w-[320px]">
              {company?.name ?? ""}
            </p>
          </div>
          <button
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 transition-colors"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-6 space-y-5">
          {/* Current members */}
          <div>
            <p className="mb-2.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Đang quản lý ({members.length})
            </p>
            {membersLoading ? (
              <p className="flex items-center gap-2 text-sm text-slate-400">
                <Loader2 className="h-3.5 w-3.5 animate-spin" /> Đang tải…
              </p>
            ) : members.length === 0 ? (
              <p className="text-sm italic text-slate-400">Chưa có thành viên.</p>
            ) : (
              <ul className="max-h-52 space-y-1.5 overflow-y-auto pr-1">
                {members.map((m) => (
                  <li
                    key={m.user_id}
                    className="flex items-center justify-between rounded-xl bg-slate-50 px-3.5 py-2.5"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-800">{m.full_name}</p>
                      <p className="text-xs text-slate-400">
                        {ROLE_VI[m.role] ?? m.role} · {m.username}
                      </p>
                    </div>
                    {m.user_id !== user?.id && (
                      <button
                        onClick={() => company && removeMutation.mutate({ cid: company.id, uid: m.user_id })}
                        disabled={removeMutation.isPending}
                        className="ml-3 shrink-0 rounded-lg p-1.5 text-slate-300 hover:bg-rose-50 hover:text-rose-500 transition-colors"
                        title="Gỡ khỏi công ty"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Add member */}
          <div className="border-t border-slate-100 pt-4">
            <p className="mb-2.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Gán nhân viên
            </p>
            <div className="flex gap-2">
              <select
                className="flex-1 rounded-xl border border-[#dbe3ef] bg-white px-3.5 py-2 text-sm text-slate-700 focus:outline-none focus:border-indigo-500 focus:ring-2 focus:ring-indigo-500/15 transition-all"
                value={addUserId}
                onChange={(e) => { setAddUserId(e.target.value); setAddErr(""); setAddMsg("") }}
              >
                <option value="">— Chọn nhân viên —</option>
                {availableEmployees.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.full_name} ({ROLE_VI[e.role] ?? e.role})
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={handleAdd}
                disabled={addMutation.isPending || !addUserId}
                className="inline-flex h-10 shrink-0 items-center gap-1.5 rounded-xl bg-indigo-600 px-4 text-sm font-semibold text-white hover:bg-indigo-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <UserPlus className="h-3.5 w-3.5" />
                Gán
              </button>
            </div>
            {addErr && <p className="mt-1.5 flex items-center gap-1 text-xs text-rose-600"><AlertCircle className="h-3 w-3" />{addErr}</p>}
            {addMsg && <p className="mt-1.5 flex items-center gap-1 text-xs text-emerald-600"><CheckCircle className="h-3 w-3" />{addMsg}</p>}
            {availableEmployees.length === 0 && !membersLoading && (
              <p className="mt-1.5 text-xs text-slate-400">
                Tất cả nhân viên đã trong công ty này.
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}

// ─── Main page ────────────────────────────────────────────────────────────────
export function ClientCompaniesPage() {
  const user = useAuthStore((s) => s.user)
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [showCreate, setShowCreate] = useState(false)
  const [membersCompany, setMembersCompany] = useState<ClientCompany | null>(null)

  const activeCompanyId = useSelectedCompanyStore((s) => s.selectedCompanyId)
  const setActiveCompany = useSelectedCompanyStore((s) => s.setSelectedCompany)

  const handleSelectCompany = (c: ClientCompany) => {
    setActiveCompany(c.id, c.name)
    navigate("/admin")
  }

  const { data: companies = [], isLoading, isError, refetch } = useQuery<ClientCompany[]>({
    queryKey: ["my-companies"],
    queryFn: () => companyAdminService.listMyCompanies(),
    staleTime: 0,
  })

  const handleCreated = (_id: string) => {
    void qc.invalidateQueries({ queryKey: ["my-companies"] })
  }

  const isSuperAdmin = user?.role === "SuperAdmin"

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Quản trị" }, { label: "Công ty khách hàng" }]}
      title="Công ty khách hàng"
      subtitle={
        isSuperAdmin
          ? "Tất cả công ty trong hệ thống (SuperAdmin)."
          : "Danh sách công ty bạn đang quản lý. Tạo mới hoặc gán nhân viên phụ trách."
      }
      actions={
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={() => refetch()}
            disabled={isLoading}
            className="text-xs"
          >
            <RefreshCw className={`h-3.5 w-3.5 mr-1 ${isLoading ? "animate-spin" : ""}`} />
            Làm mới
          </Button>
          {user?.role !== "Accountant" && (
            <Button size="sm" onClick={() => setShowCreate(true)} className="text-xs">
              <Plus className="h-3.5 w-3.5 mr-1" />
              Thêm công ty
            </Button>
          )}
        </div>
      }
    >
      {/* Summary strip */}
      <div className="flex items-center gap-4 rounded-xl bg-slate-50 border border-slate-100 px-4 py-3 mb-1">
        <Building2 className="h-5 w-5 text-slate-400 shrink-0" />
        <div>
          <p className="text-sm font-semibold text-slate-700">
            {isLoading ? "Đang tải…" : `${companies.length} công ty`}
          </p>
          <p className="text-xs text-slate-400">
            {isSuperAdmin ? "Toàn hệ thống" : "Trong danh mục quản lý của bạn"}
          </p>
        </div>
      </div>

      {isError && (
        <div className="rounded-xl bg-rose-50 border border-rose-100 px-4 py-3 text-sm text-rose-700">
          Không tải được danh sách công ty. Kiểm tra kết nối API.
        </div>
      )}

      {/* Company list */}
      {!isLoading && !isError && companies.length === 0 && (
        <div className="rounded-2xl border-2 border-dashed border-slate-200 flex flex-col items-center py-16 text-center">
          <Building2 className="h-10 w-10 text-slate-300 mb-3" />
          <p className="text-sm font-medium text-slate-600">Chưa có công ty nào</p>
          <p className="text-xs text-slate-400 mt-1 mb-4">
            Chưa có công ty khách hàng. Hãy thêm công ty hoặc upload dữ liệu.
          </p>
          <Button size="sm" onClick={() => setShowCreate(true)}>
            <Plus className="h-3.5 w-3.5 mr-1" />
            Thêm công ty
          </Button>
        </div>
      )}

      {companies.length > 0 && (
        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b bg-slate-50 text-xs font-semibold text-slate-500 uppercase tracking-wide">
                <th className="px-4 py-3 text-left">Công ty</th>
                <th className="px-4 py-3 text-left hidden sm:table-cell">Mã / Thuế</th>
                <th className="px-4 py-3 text-left hidden md:table-cell">Ngành nghề</th>
                <th className="px-4 py-3 text-left hidden lg:table-cell">Tỉnh / TP</th>
                <th className="px-4 py-3 text-center">Trạng thái</th>
                <th className="px-4 py-3 text-center">Thành viên</th>
                <th className="px-4 py-3"></th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {companies.map((c) => (
                <tr key={c.id} className="hover:bg-slate-50/70 transition-colors group">
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-2.5">
                      <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-emerald-400 to-emerald-600 flex items-center justify-center shrink-0">
                        <Building2 className="h-4 w-4 text-white" />
                      </div>
                      <div className="min-w-0">
                        <p className="font-medium text-slate-800 truncate max-w-[220px]">
                          {c.name}
                        </p>
                        <p className="text-xs text-slate-400 font-mono">{c.id}</p>
                      </div>
                    </div>
                  </td>
                  <td className="px-4 py-3 hidden sm:table-cell">
                    <span className="text-xs text-slate-500 font-mono">{c.tax ?? "—"}</span>
                  </td>
                  <td className="px-4 py-3 hidden md:table-cell">
                    <span className="text-xs text-slate-600">{c.industry ?? "—"}</span>
                  </td>
                  <td className="px-4 py-3 hidden lg:table-cell">
                    <span className="text-xs text-slate-600">{c.city ?? "—"}</span>
                  </td>
                  <td className="px-4 py-3 text-center">
                    <StatusBadge status={c.status} />
                  </td>
                  <td className="px-4 py-3 text-center">
                    <button
                      onClick={() => setMembersCompany(c)}
                      className="inline-flex items-center gap-1 rounded-full bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-600 hover:bg-blue-100 transition-colors"
                    >
                      <Users className="h-3 w-3" />
                      {c.member_count ?? 0}
                    </button>
                  </td>
                  <td className="px-4 py-3 text-right">
                    <div className="flex items-center justify-end gap-1.5">
                      {c.id === activeCompanyId && (
                        <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500 shrink-0" />
                      )}
                      <button
                        onClick={() => handleSelectCompany(c)}
                        className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium text-emerald-700 bg-emerald-50 hover:bg-emerald-100 transition-colors"
                      >
                        Làm việc
                        <ChevronRight className="h-3.5 w-3.5" />
                      </button>
                      <button
                        onClick={() => setMembersCompany(c)}
                        className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs text-slate-500 hover:bg-slate-100 transition-colors opacity-0 group-hover:opacity-100"
                      >
                        Quản lý
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Modals */}
      <CreateCompanyModal
        open={showCreate}
        onClose={() => setShowCreate(false)}
        onCreated={handleCreated}
      />
      <MembersModal
        company={membersCompany}
        open={!!membersCompany}
        onClose={() => setMembersCompany(null)}
      />
    </ErpWorkbenchShell>
  )
}
