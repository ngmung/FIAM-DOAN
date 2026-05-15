import { useCallback, useEffect, useMemo, useState } from "react"
import { useQueryClient } from "@tanstack/react-query"
import type { AxiosError } from "axios"
import {
  Database,
  RefreshCw,
  Save,
  Server,
  SlidersHorizontal,
  Building2,
  Sparkles,
} from "lucide-react"
import { ErpWorkbenchShell, ErpContentCard } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { useMartMeta } from "@/hooks/useDashboard"
import { useAuthStore } from "@/stores/authStore"
import { cn } from "@/lib/utils"
import {
  companyAdminService,
  type CompanyProfileDto,
} from "@/services/companyAdmin.service"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  formatDataApiError,
  runLandingIngestion,
  type IngestionResponse,
} from "@/services/data.service"

const SETTINGS_KEY = "fiam_tenant_settings_demo_v1"

type TenantForm = {
  companyName: string
  taxId: string
  industry: string
  phone: string
  email: string
  city: string
  fiscalYear: string
  currency: string
  timezone: string
  riskThreshold: number
  overdueAlertDays: number
  overdueHighDays: number
  dailyPriorityCustomers: number
  autoTasksFromAi: boolean
}

/** Form trống — không điền sẵn như dữ liệu tenant thật. */
const EMPTY_FORM: TenantForm = {
  companyName: "",
  taxId: "",
  industry: "",
  phone: "",
  email: "",
  city: "",
  fiscalYear: "",
  currency: "",
  timezone: "",
  riskThreshold: 0,
  overdueAlertDays: 0,
  overdueHighDays: 0,
  dailyPriorityCustomers: 0,
  autoTasksFromAi: false,
}

function tenantAiActive(f: TenantForm): boolean {
  return (
    f.riskThreshold > 0 ||
    f.overdueAlertDays > 0 ||
    f.overdueHighDays > 0 ||
    f.dailyPriorityCustomers > 0 ||
    f.autoTasksFromAi
  )
}

function pickExtraStr(
  extra: Record<string, unknown>,
  k: string,
  prev: string
): string {
  if (!(k in extra)) return prev
  const v = extra[k]
  if (typeof v === "string") return v
  if (v == null) return ""
  return String(v)
}

function pickExtraNum(
  extra: Record<string, unknown>,
  k: string,
  prev: number
): number {
  if (!(k in extra)) return prev
  const v = extra[k]
  if (typeof v === "number" && !Number.isNaN(v)) return v
  if (typeof v === "string") return Number(v) || 0
  return 0
}

function pickExtraBool(
  extra: Record<string, unknown>,
  k: string,
  prev: boolean
): boolean {
  if (!(k in extra)) return prev
  return Boolean(extra[k])
}

function mergeTenantFromApi(
  prev: TenantForm,
  company: CompanyProfileDto,
  extra: Record<string, unknown>
): TenantForm {
  return {
    ...prev,
    companyName: (company.name ?? "").trim(),
    taxId: (company.tax ?? "").trim(),
    industry: (company.industry ?? "").trim(),
    phone: (company.phone ?? "").trim(),
    email: (company.email ?? "").trim(),
    city: (company.city ?? "").trim(),
    fiscalYear: pickExtraStr(extra, "fiscalYear", prev.fiscalYear),
    currency: pickExtraStr(extra, "currency", prev.currency),
    timezone: pickExtraStr(extra, "timezone", prev.timezone),
    riskThreshold: pickExtraNum(extra, "riskThreshold", prev.riskThreshold),
    overdueAlertDays: pickExtraNum(
      extra,
      "overdueAlertDays",
      prev.overdueAlertDays
    ),
    overdueHighDays: pickExtraNum(
      extra,
      "overdueHighDays",
      prev.overdueHighDays
    ),
    dailyPriorityCustomers: pickExtraNum(
      extra,
      "dailyPriorityCustomers",
      prev.dailyPriorityCustomers
    ),
    autoTasksFromAi: pickExtraBool(
      extra,
      "autoTasksFromAi",
      prev.autoTasksFromAi
    ),
  }
}

type TabId = "info" | "data" | "ai"

const TABS: { id: TabId; label: string; icon: typeof Building2 }[] = [
  { id: "info", label: "Thông tin công ty", icon: Building2 },
  { id: "data", label: "Cấu hình dữ liệu", icon: Database },
  { id: "ai", label: "Cấu hình AI & rủi ro", icon: Sparkles },
]

function loadStored(): TenantForm | null {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY)
    if (!raw) return null
    const p = JSON.parse(raw) as Partial<TenantForm>
    return { ...EMPTY_FORM, ...p }
  } catch {
    return null
  }
}

export function AdminSettingsPage() {
  const queryClient = useQueryClient()
  const user = useAuthStore((s) => s.user)
  const isSuperAdmin = user?.role === "SuperAdmin"
  const [companyScopeId, setCompanyScopeId] = useState("")
  const [profileLoading, setProfileLoading] = useState(false)
  const [profileErr, setProfileErr] = useState<string | null>(null)

  const { data: mart, isPending: martLoading, isError: martError } =
    useMartMeta()

  const [tab, setTab] = useState<TabId>("info")
  const [form, setForm] = useState<TenantForm>(() => loadStored() ?? {
    ...EMPTY_FORM,
  })

  /** Chưa có tham số AI nào được chọn (khác với “lỗi load”). */
  const isAiUnset = (f: TenantForm) =>
    f.riskThreshold === 0 &&
    f.overdueAlertDays === 0 &&
    f.overdueHighDays === 0 &&
    f.dailyPriorityCustomers === 0 &&
    !f.autoTasksFromAi

  const [aiControlsOpen, setAiControlsOpen] = useState(
    () => tenantAiActive(loadStored() ?? EMPTY_FORM)
  )

  const [saving, setSaving] = useState(false)
  const [pipelineBusy, setPipelineBusy] = useState(false)

  const ingestionCompanyParam = useMemo(() => {
    if (isSuperAdmin && companyScopeId.trim()) return companyScopeId.trim()
    return undefined
  }, [isSuperAdmin, companyScopeId])

  const runDataPipelineSync = useCallback(async () => {
    setPipelineBusy(true)
    setProfileErr(null)
    try {
      const res = await runLandingIngestion(ingestionCompanyParam)
      if (!res.ok) {
        const tail = (res.stderr || res.stdout || "").trim()
        throw new Error(
          tail
            ? `Ingestion lỗi (mã ${res.returncode ?? "?"}): ${tail.slice(0, 520)}`
            : `Bước Excel → raw thất bại (mã ${res.returncode ?? "?"}).`
        )
      }
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] })
      window.alert(
        "Đã chạy: copy Excel từ kho upload công ty → data/landing + script src/ingestion/excel_to_raw.py. Cache dashboard đã xóa; thời điểm mart chỉ đổi nếu pipeline ghi file mart."
      )
    } catch (e: unknown) {
      const ax = e as AxiosError<IngestionResponse>
      const body = ax.response?.data
      const fromBody =
        body &&
        typeof body === "object" &&
        (body.stderr || body.stdout)
          ? String(body.stderr || body.stdout).trim().slice(0, 600)
          : ""
      const msg =
        fromBody ||
        (e instanceof Error && e.message ? e.message : "") ||
        formatDataApiError(e)
      setProfileErr(msg)
      window.alert(msg)
    } finally {
      setPipelineBusy(false)
    }
  }, [ingestionCompanyParam, queryClient])

  useEffect(() => {
    setCompanyScopeId((prev) =>
      user?.company_id != null && String(user.company_id).trim()
        ? String(user.company_id).trim()
        : prev
    )
  }, [user?.company_id])

  const applyProfileToForm = useCallback(
    (company: CompanyProfileDto, extra: Record<string, unknown>) => {
      setForm((prev) => {
        const next = mergeTenantFromApi(prev, company, extra)
        setAiControlsOpen(tenantAiActive(next))
        return next
      })
    },
    []
  )

  const loadFromServer = useCallback(async () => {
    const cid = isSuperAdmin ? companyScopeId.trim() : undefined
    if (isSuperAdmin && !cid) {
      setProfileErr(
        'SuperAdmin: nhập mã công ty (PB2025) rồi bấm "Tải từ server".'
      )
      return
    }
    setProfileLoading(true)
    setProfileErr(null)
    try {
      const res = await companyAdminService.getProfile(cid)
      if (!res) {
        setProfileErr("Không đọc được hồ sơ công ty (404 hoặc chưa đăng nhập).")
        return
      }
      applyProfileToForm(res.company, res.extra)
    } catch (e: unknown) {
      setProfileErr(e instanceof Error ? e.message : "Lỗi tải")
    } finally {
      setProfileLoading(false)
    }
  }, [isSuperAdmin, companyScopeId, applyProfileToForm])

  useEffect(() => {
    if (isSuperAdmin) return
    void loadFromServer()
  }, [isSuperAdmin, loadFromServer])

  const tenantId = useMemo(() => {
    if (user?.company_id && String(user.company_id).trim()) {
      return String(user.company_id).trim()
    }
    return "—"
  }, [user?.company_id])

  const scopeForPath = useMemo(() => {
    if (isSuperAdmin && companyScopeId.trim()) return companyScopeId.trim()
    if (tenantId !== "—") return tenantId
    return "—"
  }, [isSuperAdmin, companyScopeId, tenantId])

  const storagePath = useMemo(() => {
    if (scopeForPath === "—") return "—"
    const slug = scopeForPath.replace(/[^a-z0-9_]/gi, "_").toLowerCase()
    return `data/companies/${slug}`
  }, [scopeForPath])

  const dataSourceLabel =
    martLoading || martError
      ? "—"
      : mart?.using_demo_mart
        ? "API báo đang dùng mart mẫu (using_demo_mart)"
        : "Theo mart gắn với phiên đăng nhập"

  const persist = async () => {
    const cid = isSuperAdmin ? companyScopeId.trim() : undefined
    if (isSuperAdmin && !cid) {
      window.alert("SuperAdmin: nhập mã công ty trước khi lưu.")
      return
    }
    setSaving(true)
    setProfileErr(null)
    try {
      const extra_settings = {
        fiscalYear: form.fiscalYear,
        currency: form.currency,
        timezone: form.timezone,
        riskThreshold: form.riskThreshold,
        overdueAlertDays: form.overdueAlertDays,
        overdueHighDays: form.overdueHighDays,
        dailyPriorityCustomers: form.dailyPriorityCustomers,
        autoTasksFromAi: form.autoTasksFromAi,
      }
      const res = await companyAdminService.patchProfile(
        {
          name: form.companyName,
          tax: form.taxId,
          industry: form.industry,
          phone: form.phone,
          email: form.email,
          city: form.city,
          extra_settings,
        },
        cid
      )
      if (!res.ok) throw new Error(res.message || "Lưu thất bại")
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(form))
      window.alert(res.message || "Đã lưu lên server.")
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : "Lỗi lưu"
      setProfileErr(msg)
      window.alert(msg)
    } finally {
      setSaving(false)
    }
  }

  const showAiSliders = aiControlsOpen || !isAiUnset(form)

  const openAiControlsManual = () => setAiControlsOpen(true)

  const applySuggestedAi = () => {
    setForm((f) => ({
      ...f,
      riskThreshold: 70,
      overdueAlertDays: 30,
      overdueHighDays: 90,
      dailyPriorityCustomers: 5,
      autoTasksFromAi: false,
    }))
    setAiControlsOpen(true)
  }

  const fmtSliderLabel = (n: number, suffix = "") =>
    n === 0 ? (
      <span className="text-gray-500 font-normal tabular-nums">0{suffix}</span>
    ) : (
      <span className="tabular-nums text-violet-700">
        {n}
        {suffix}
      </span>
    )

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Quản trị" }, { label: "Cấu hình công ty" }]}
      title="Cấu hình công ty"
      subtitle="Thông tin pháp nhân và tham số AI lưu qua GET/PATCH /api/company/profile (cột companies + extra_settings). Tab Dữ liệu hiển thị mart theo phiên đăng nhập."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="rounded tracking-normal normal-case font-medium border-gray-300"
            disabled={profileLoading || saving}
            onClick={() => void loadFromServer()}
          >
            <RefreshCw
              className={cn(
                "w-3.5 h-3.5",
                profileLoading && "animate-spin"
              )}
            />
            Tải từ server
          </Button>
          <Button
            type="button"
            size="sm"
            className="rounded bg-violet-600 hover:bg-violet-700 text-white tracking-normal normal-case font-semibold disabled:opacity-60"
            disabled={saving || profileLoading}
            onClick={() => void persist()}
          >
            <Save className="w-3.5 h-3.5" />
            {saving ? "Đang lưu…" : "Lưu thay đổi"}
          </Button>
        </div>
      }
    >
      <div className="flex flex-wrap gap-1.5 mb-4 p-1 bg-white rounded border border-gray-300 shadow-sm w-fit">
        {TABS.map((t) => {
          const Icon = t.icon
          const on = tab === t.id
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={cn(
                "inline-flex items-center gap-2 px-3 py-2 text-xs font-semibold rounded transition-colors",
                on
                  ? "bg-violet-600 text-white"
                  : "text-gray-600 hover:bg-gray-50"
              )}
            >
              <Icon className="w-3.5 h-3.5" />
              {t.label}
            </button>
          )
        })}
      </div>

      {isSuperAdmin ? (
        <div className="mb-4 max-w-4xl rounded border border-amber-200 bg-amber-50/80 px-3 py-3 text-sm space-y-2">
          <p className="text-amber-950 font-medium">SuperAdmin — chọn công ty</p>
          <div className="flex flex-wrap items-end gap-2">
            <div className="space-y-1 min-w-[200px]">
              <Label className="text-xs text-amber-900">Mã công ty</Label>
              <Input
                className="h-9 text-sm bg-white"
                placeholder="VD: PB2025"
                value={companyScopeId}
                onChange={(e) => setCompanyScopeId(e.target.value)}
              />
            </div>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="rounded border-amber-400"
              disabled={profileLoading}
              onClick={() => void loadFromServer()}
            >
              Tải hồ sơ
            </Button>
          </div>
        </div>
      ) : null}

      {profileErr ? (
        <div className="mb-4 max-w-4xl rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-900">
          {profileErr}
        </div>
      ) : null}

      {!isSuperAdmin && profileLoading ? (
        <p className="mb-4 text-xs text-gray-500">Đang tải hồ sơ từ server…</p>
      ) : null}

      {tab === "info" ? (
        <div className="grid gap-4 max-w-4xl">
          <ErpContentCard title="Thông tin pháp nhân & vận hành">
            <div className="p-4 grid gap-4 sm:grid-cols-2">
              <p className="sm:col-span-2 text-[12px] text-gray-600 -mt-1">
                Bấm <strong>Lưu thay đổi</strong> để ghi lên cơ sở dữ liệu (kỳ tài
                chính, tiền tệ, múi giờ và ngưỡng AI nằm trong{" "}
                <code className="bg-gray-100 px-1 rounded text-[11px]">
                  extra_settings
                </code>
                ).
              </p>
              <label className="block text-xs">
                <span className="text-gray-500 font-medium">Tên công ty</span>
                <input
                  className="mt-1 w-full h-9 border border-gray-300 px-2 text-sm rounded"
                  placeholder="Chưa nhập"
                  value={form.companyName}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, companyName: e.target.value }))
                  }
                />
              </label>
              <label className="block text-xs">
                <span className="text-gray-500 font-medium">Mã số thuế</span>
                <input
                  className="mt-1 w-full h-9 border border-gray-300 px-2 text-sm rounded"
                  placeholder="Chưa nhập"
                  value={form.taxId}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, taxId: e.target.value }))
                  }
                />
              </label>
              <label className="block text-xs">
                <span className="text-gray-500 font-medium">Ngành nghề</span>
                <input
                  className="mt-1 w-full h-9 border border-gray-300 px-2 text-sm rounded"
                  placeholder="Chưa nhập"
                  value={form.industry}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, industry: e.target.value }))
                  }
                />
              </label>
              <label className="block text-xs">
                <span className="text-gray-500 font-medium">Điện thoại</span>
                <input
                  className="mt-1 w-full h-9 border border-gray-300 px-2 text-sm rounded"
                  placeholder="Chưa nhập"
                  value={form.phone}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, phone: e.target.value }))
                  }
                />
              </label>
              <label className="block text-xs">
                <span className="text-gray-500 font-medium">Email</span>
                <input
                  className="mt-1 w-full h-9 border border-gray-300 px-2 text-sm rounded"
                  placeholder="Chưa nhập"
                  value={form.email}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, email: e.target.value }))
                  }
                />
              </label>
              <label className="block text-xs">
                <span className="text-gray-500 font-medium">Thành phố</span>
                <input
                  className="mt-1 w-full h-9 border border-gray-300 px-2 text-sm rounded"
                  placeholder="Chưa nhập"
                  value={form.city}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, city: e.target.value }))
                  }
                />
              </label>
              <label className="block text-xs">
                <span className="text-gray-500 font-medium">Kỳ tài chính</span>
                <input
                  className="mt-1 w-full h-9 border border-gray-300 px-2 text-sm rounded"
                  placeholder="VD: 01/2025 – 12/2025"
                  value={form.fiscalYear}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, fiscalYear: e.target.value }))
                  }
                />
              </label>
              <label className="block text-xs">
                <span className="text-gray-500 font-medium">Tiền tệ</span>
                <select
                  className="mt-1 w-full h-9 border border-gray-300 px-2 text-sm rounded bg-white"
                  value={form.currency}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, currency: e.target.value }))
                  }
                >
                  <option value="">— Chưa chọn —</option>
                  <option value="VND">VND</option>
                  <option value="USD">USD</option>
                </select>
              </label>
              <label className="block text-xs">
                <span className="text-gray-500 font-medium">Múi giờ</span>
                <select
                  className="mt-1 w-full h-9 border border-gray-300 px-2 text-sm rounded bg-white"
                  value={form.timezone}
                  onChange={(e) =>
                    setForm((f) => ({ ...f, timezone: e.target.value }))
                  }
                >
                  <option value="">— Chưa chọn —</option>
                  <option value="GMT+07:00 (Asia/Ho_Chi_Minh)">
                    GMT+07:00 — Hồ Chí Minh
                  </option>
                  <option value="GMT+00:00 (UTC)">GMT+00:00 — UTC</option>
                </select>
              </label>
            </div>
          </ErpContentCard>
          <p className="text-xs text-gray-500 px-1">
            Tenant / phạm vi hiện tại:{" "}
            <code className="bg-gray-100 px-1 rounded">{scopeForPath}</code>
          </p>
        </div>
      ) : null}

      {tab === "data" ? (
        <div className="grid gap-4 max-w-4xl">
          <ErpContentCard title="Cấu hình dữ liệu tenant">
            <div className="p-4 space-y-4">
              <div className="grid sm:grid-cols-2 gap-3 text-sm">
                <div className="rounded border border-gray-200 bg-[#f8fafc] p-3">
                  <div className="text-[11px] font-semibold text-gray-500 uppercase flex items-center gap-1.5">
                    <Server className="w-3.5 h-3.5" />
                    Thư mục tenant
                  </div>
                  <div className="mt-1 font-mono text-xs text-gray-800 break-all">
                    {storagePath}
                  </div>
                </div>
                <div className="rounded border border-gray-200 bg-[#f8fafc] p-3">
                  <div className="text-[11px] font-semibold text-gray-500 uppercase">
                    Tenant ID
                  </div>
                  <div className="mt-1 font-mono text-xs text-gray-800">
                    {scopeForPath}
                  </div>
                </div>
              </div>
              <div className="rounded border border-gray-200 p-3">
                <div className="text-[11px] font-semibold text-gray-500 uppercase mb-2">
                  Nguồn dữ liệu hiện tại
                </div>
                <p className="text-sm text-gray-800">{dataSourceLabel}</p>
                <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
                  <span className="text-gray-500">File mart đang dùng:</span>
                  <code className="bg-gray-100 px-2 py-0.5 rounded">
                    {martLoading
                      ? "Đang tải…"
                      : martError
                        ? "Không đọc được meta (kiểm tra API)"
                        : mart?.filename ?? "—"}
                  </code>
                  {mart && !martLoading && !martError ? (
                    mart.using_demo_mart ? (
                      <span className="px-1.5 py-0.5 rounded bg-amber-100 text-amber-900 font-medium">
                        Mart mẫu
                      </span>
                    ) : (
                      <span className="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-900 font-medium">
                        Theo API
                      </span>
                    )
                  ) : null}
                </div>
                <div className="mt-3 flex flex-wrap gap-4 text-xs text-gray-600">
                  <span>
                    Đồng bộ gần nhất:{" "}
                    <strong className="text-gray-900">
                      {mart?.last_updated_label ??
                        mart?.relative_sync_label ??
                        "—"}
                    </strong>
                  </span>
                  <span>
                    Trạng thái API:{" "}
                    <strong className="text-gray-900">
                      {martLoading ? "…" : mart?.status ?? "—"}
                    </strong>
                  </span>
                </div>
                <p className="text-[11px] text-gray-500 leading-relaxed">
                  Gọi <code className="bg-gray-100 px-1 rounded">POST /api/data/run-ingestion</code>
                  : đồng bộ file Excel mới nhất từ{" "}
                  <code className="bg-gray-100 px-1 rounded">uploads/</code> lên{" "}
                  <code className="bg-gray-100 px-1 rounded">data/landing</code> rồi chạy{" "}
                  <code className="bg-gray-100 px-1 rounded">excel_to_raw.py</code>.{" "}
                  {isSuperAdmin
                    ? "SuperAdmin: nhập mã công ty ở trên để chạy cho đúng tenant; để trống thì backend dùng công ty mặc định."
                    : null}
                </p>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="rounded tracking-normal normal-case text-xs font-medium border-gray-300 disabled:opacity-60"
                    disabled={pipelineBusy || saving || profileLoading}
                    onClick={() => void runDataPipelineSync()}
                  >
                    <RefreshCw
                      className={cn(
                        "w-3.5 h-3.5",
                        pipelineBusy && "animate-spin"
                      )}
                    />
                    {pipelineBusy ? "Đang chạy pipeline…" : "Đồng bộ dữ liệu ngay"}
                  </Button>
                </div>
              </div>
            </div>
          </ErpContentCard>
        </div>
      ) : null}

      {tab === "ai" ? (
        <div className="grid gap-4 max-w-4xl">
          <ErpContentCard title="Tham số rủi ro & tự động hoá AI">
            {!showAiSliders ? (
              <div className="p-8 sm:p-10 text-center">
                <div className="inline-flex size-14 items-center justify-center rounded-2xl bg-gradient-to-br from-violet-100 to-fuchsia-100 text-violet-700 mb-4">
                  <Sparkles className="size-7" />
                </div>
                <h3 className="text-base font-semibold text-gray-900">
                  Chưa cấu hình AI &amp; rủi ro
                </h3>
                <p className="mt-2 text-sm text-gray-600 max-w-md mx-auto leading-relaxed">
                  Chưa có tham số trong <strong>extra_settings</strong> trên
                  server (hoặc bạn chưa tải hồ sơ). Đây là trạng thái bình
                  thường nếu tenant mới.
                </p>
                <p className="mt-3 text-xs text-gray-500 max-w-md mx-auto">
                  Khi bạn mở bảng điều chỉnh, số <strong>0</strong> là đầu thang;
                  kéo để đặt ngưỡng. Lưu qua{" "}
                  <code className="text-[11px] bg-gray-100 px-1 rounded">
                    PATCH /api/company/profile
                  </code>{" "}
                  (trường <code className="text-[11px] bg-gray-100 px-1 rounded">extra_settings</code>
                  ).
                </p>
                <div className="mt-8 flex flex-wrap items-center justify-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    className="rounded bg-violet-600 hover:bg-violet-700 text-white tracking-normal normal-case font-semibold"
                    onClick={openAiControlsManual}
                  >
                    <SlidersHorizontal className="w-3.5 h-3.5" />
                    Thiết lập thủ công
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="rounded border-gray-300 tracking-normal normal-case font-medium text-gray-800"
                    onClick={applySuggestedAi}
                  >
                    Điền gợi ý FIAM (70 / 30 / 90 / 5)
                  </Button>
                </div>
              </div>
            ) : (
              <div className="p-4 space-y-5">
                <div className="rounded-md border border-emerald-200 bg-emerald-50/80 px-3 py-2 text-[12px] text-emerald-950 flex gap-2 items-start">
                  <Sparkles className="w-4 h-4 shrink-0 mt-0.5 text-emerald-700" />
                  <span>
                    Bạn đang chỉnh tham số trên form; số cạnh mỗi thanh là giá
                    trị thực (0 = tối thiểu). Bấm <strong>Lưu thay đổi</strong>{" "}
                    để ghi vào server (<code className="text-[11px] bg-emerald-100 px-1 rounded">
                      extra_settings
                    </code>
                    ); bản sao nhẹ vẫn lưu trong trình duyệt sau khi lưu thành
                    công.
                  </span>
                </div>
                {isAiUnset(form) ? (
                  <div className="text-xs text-amber-900 bg-amber-50 border border-amber-200 rounded px-3 py-2 flex flex-wrap items-center justify-between gap-2">
                    <span>
                      Các thanh đang ở <strong>0</strong> — đó là giá trị số thật
                      trên thang tối thiểu; kéo để tăng hoặc dùng gợi ý.
                    </span>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="rounded border-amber-300/80 text-amber-950 normal-case tracking-normal text-xs shrink-0"
                      onClick={applySuggestedAi}
                    >
                      Điền gợi ý FIAM
                    </Button>
                  </div>
                ) : null}
                <label className="block text-xs">
                  <div className="flex justify-between text-gray-600 font-medium gap-2">
                    <span>Ngưỡng rủi ro cao (điểm)</span>
                    <span>{fmtSliderLabel(form.riskThreshold)}</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={95}
                    value={form.riskThreshold || 0}
                    onChange={(e) =>
                      setForm((f) => ({
                        ...f,
                        riskThreshold: Number(e.target.value),
                      }))
                    }
                    className="mt-2 w-full accent-violet-600"
                  />
                </label>
                <label className="block text-xs">
                  <div className="flex justify-between text-gray-600 font-medium gap-2">
                    <span>Số ngày quá hạn để cảnh báo</span>
                    <span>
                      {fmtSliderLabel(form.overdueAlertDays, " ngày")}
                    </span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={120}
                    value={form.overdueAlertDays || 0}
                    onChange={(e) =>
                      setForm((f) => ({
                        ...f,
                        overdueAlertDays: Number(e.target.value),
                      }))
                    }
                    className="mt-2 w-full accent-violet-600"
                  />
                </label>
                <label className="block text-xs">
                  <div className="flex justify-between text-gray-600 font-medium gap-2">
                    <span>Ngưỡng quá hạn nặng (rủi ro cao)</span>
                    <span>
                      {fmtSliderLabel(form.overdueHighDays, " ngày")}
                    </span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={180}
                    value={form.overdueHighDays || 0}
                    onChange={(e) =>
                      setForm((f) => ({
                        ...f,
                        overdueHighDays: Number(e.target.value),
                      }))
                    }
                    className="mt-2 w-full accent-violet-600"
                  />
                </label>
                <label className="block text-xs">
                  <div className="flex justify-between text-gray-600 font-medium gap-2">
                    <span>Số khách hàng ưu tiên mỗi ngày</span>
                    <span>
                      {fmtSliderLabel(form.dailyPriorityCustomers)}
                    </span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={30}
                    value={form.dailyPriorityCustomers || 0}
                    onChange={(e) =>
                      setForm((f) => ({
                        ...f,
                        dailyPriorityCustomers: Number(e.target.value),
                      }))
                    }
                    className="mt-2 w-full accent-violet-600"
                  />
                </label>
                <div className="flex items-center justify-between gap-4 rounded border border-gray-200 bg-violet-50/50 px-3 py-3">
                  <div>
                    <div className="text-sm font-semibold text-gray-900">
                      Tự động tạo việc từ AI insight
                    </div>
                    <div className="text-xs text-gray-600 mt-0.5">
                      <span className="font-medium text-gray-700">Tắt</span> /{" "}
                      <span className="font-medium text-gray-700">Bật</span> —
                      rõ ràng, không phải trạng thái tải dữ liệu.
                    </div>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={form.autoTasksFromAi}
                    onClick={() =>
                      setForm((f) => ({
                        ...f,
                        autoTasksFromAi: !f.autoTasksFromAi,
                      }))
                    }
                    className={cn(
                      "relative inline-flex h-7 w-12 shrink-0 rounded-full border-2 border-transparent transition-colors",
                      form.autoTasksFromAi ? "bg-violet-600" : "bg-gray-300"
                    )}
                  >
                    <span
                      className={cn(
                        "pointer-events-none inline-block size-6 transform rounded-full bg-white shadow transition",
                        form.autoTasksFromAi
                          ? "translate-x-5"
                          : "translate-x-0.5"
                      )}
                    />
                  </button>
                </div>
                {isAiUnset(form) ? (
                  <button
                    type="button"
                    className="text-xs text-violet-700 font-medium hover:underline"
                    onClick={() => setAiControlsOpen(false)}
                  >
                    ← Quay lại màn hình giới thiệu (ẩn thanh trượt)
                  </button>
                ) : null}
              </div>
            )}
          </ErpContentCard>
        </div>
      ) : null}
    </ErpWorkbenchShell>
  )
}
