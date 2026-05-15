import { Link, Navigate } from "react-router-dom"
import { useMemo, useState } from "react"
import {
  AlertTriangle,
  Building2,
  Check,
  CheckCircle2,
  ChevronRight,
  CircleDashed,
  Loader2,
  Mail,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useAuthStore } from "@/stores/authStore"
import {
  useBootstrapTenant,
  useSystemCompanies,
  useSystemUsers,
  useTenantsDirectory,
} from "@/hooks/useSuperAdmin"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import "./SuperAdminCreateTenantWizardPage.css"

const STEPS = [
  "Thông tin công ty",
  "Admin công ty",
  "Chọn gói",
  "Provision",
  "Hoàn tất",
] as const

const WORKSPACE_DOMAIN = "fiam.vn"

const INDUSTRY_OPTIONS: { value: string; label: string }[] = [
  { value: "", label: "— Chọn ngành —" },
  { value: "Xây dựng / VLXD", label: "Xây dựng / VLXD" },
  { value: "Sản xuất", label: "Sản xuất" },
  { value: "Thương mại / Bán lẻ", label: "Thương mại / Bán lẻ" },
  { value: "Logistics", label: "Logistics" },
  { value: "Dịch vụ / Tư vấn", label: "Dịch vụ / Tư vấn" },
  { value: "Công nghệ", label: "Công nghệ" },
  { value: "Khác", label: "Khác" },
]

const SIZE_OPTIONS: { value: string; label: string }[] = [
  { value: "", label: "— Quy mô —" },
  { value: "1–20 nhân sự", label: "1–20 nhân sự" },
  { value: "21–100 nhân sự", label: "21–100 nhân sự" },
  { value: "101–500 nhân sự", label: "101–500 nhân sự" },
  { value: "500+", label: "500+" },
]

type PlanCode = "starter" | "professional" | "enterprise"

const PLAN_DEF: Record<
  PlanCode,
  {
    label: string
    emoji: string
    accent: string
    users: number
    storageGb: number
    pipelineDaily: number
    aiTokens: number
  }
> = {
  starter: {
    label: "Starter",
    emoji: "🟢",
    accent: "rgb(16 185 129)",
    users: 10,
    storageGb: 50,
    pipelineDaily: 50,
    aiTokens: 10_000,
  },
  professional: {
    label: "Professional",
    emoji: "🟣",
    accent: "rgb(139 92 246)",
    users: 50,
    storageGb: 200,
    pipelineDaily: 200,
    aiTokens: 100_000,
  },
  enterprise: {
    label: "Enterprise",
    emoji: "🟡",
    accent: "rgb(234 179 8)",
    users: 999,
    storageGb: 2000,
    pipelineDaily: 2000,
    aiTokens: 1_000_000,
  },
}

function normalizeTenantCode(raw: string): string {
  const s = (raw || "")
    .trim()
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, "")
  return s.slice(0, 16)
}

function isValidEmail(s: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(s.trim())
}

export default function SuperAdminCreateTenantWizardPage() {
  const role = useAuthStore((s) => s.user?.role)
  const [step, setStep] = useState(0)
  const [companyId, setCompanyId] = useState("")
  const [companyName, setCompanyName] = useState("")
  const [taxCode, setTaxCode] = useState("")
  const [industry, setIndustry] = useState("")
  const [companySize, setCompanySize] = useState("")
  const [address, setAddress] = useState("")
  const [adminUser, setAdminUser] = useState("")
  const [adminPass, setAdminPass] = useState("")
  const [adminEmail, setAdminEmail] = useState("")
  const [adminName, setAdminName] = useState("")
  const [plan, setPlan] = useState<PlanCode>("starter")
  const [sendActivationEmail, setSendActivationEmail] = useState(true)
  const [provisionPhase, setProvisionPhase] = useState(0)
  const [provisionError, setProvisionError] = useState<string | null>(null)
  const [donePayload, setDonePayload] = useState<{
    company_id: string
    admin_user_id: number
    message: string
  } | null>(null)

  const bootstrap = useBootstrapTenant()
  const tenantsQ = useTenantsDirectory()
  const companiesQ = useSystemCompanies("all")
  const usersQ = useSystemUsers()

  const normalizedId = useMemo(() => normalizeTenantCode(companyId), [companyId])
  const workspaceHost = useMemo(() => {
    const slug = normalizedId.toLowerCase()
    return slug ? `${slug}.${WORKSPACE_DOMAIN}` : ""
  }, [normalizedId])
  const workspaceUrl = workspaceHost ? `https://${workspaceHost}` : "—"

  const existingIds = useMemo(() => {
    const rows = tenantsQ.data ?? []
    return new Set(rows.map((r) => r.company_id.toUpperCase()))
  }, [tenantsQ.data])

  const taxDuplicate = useMemo(() => {
    const t = taxCode.trim()
    if (t.length < 3) return false
    const rows = companiesQ.data ?? []
    return rows.some((c) => (c.tax || "").replace(/\s/g, "") === t.replace(/\s/g, ""))
  }, [companiesQ.data, taxCode])

  const emailTaken = useMemo(() => {
    const e = adminEmail.trim().toLowerCase()
    if (!e) return false
    return (usersQ.data ?? []).some((u) => (u.email || "").toLowerCase() === e)
  }, [adminEmail, usersQ.data])

  const usernameTaken = useMemo(() => {
    const want = adminUser.trim().toLowerCase().replace(/[^a-z0-9._-]/g, "")
    if (want.length < 2) return false
    return (usersQ.data ?? []).some((u) => (u.username || "").toLowerCase() === want)
  }, [adminUser, usersQ.data])

  const tenantIdOk =
    normalizedId.length >= 3 && normalizedId.length <= 16 && !existingIds.has(normalizedId)
  const companyNameOk = companyName.trim().length > 0
  const emailOk = isValidEmail(adminEmail)
  const adminStepOk =
    adminUser.trim().length >= 2 &&
    adminPass.length >= 4 &&
    emailOk &&
    !emailTaken &&
    !usernameTaken

  const step0Blocking = [
    normalizedId.length > 0 && normalizedId.length < 3 ? "Mã tenant cần ≥ 3 ký tự (sau chuẩn hoá)." : null,
    normalizedId.length >= 3 && existingIds.has(normalizedId) ? "Mã tenant đã tồn tại trong hệ thống." : null,
  ].filter(Boolean) as string[]

  const step0Valid = tenantIdOk && companyNameOk

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  const planSpec = PLAN_DEF[plan]
  const progressPct = ((step + 1) / STEPS.length) * 100

  const runProvision = async () => {
    setProvisionError(null)
    setDonePayload(null)
    setStep(3)
    setProvisionPhase(0)
    const tick = window.setInterval(() => {
      setProvisionPhase((p) => (p < 4 ? p + 1 : p))
    }, 780)
    try {
      const res = await bootstrap.mutateAsync({
        company_id: normalizedId,
        company_name: companyName.trim(),
        tax_code: taxCode.trim() || undefined,
        industry: industry.trim() || undefined,
        admin_username: adminUser.trim(),
        admin_password: adminPass,
        admin_email: adminEmail.trim(),
        admin_full_name: adminName.trim() || adminUser.trim(),
        plan_code: plan,
      })
      window.clearInterval(tick)
      setProvisionPhase(5)
      const d = res.data
      if (d) {
        setDonePayload({
          company_id: d.company_id,
          admin_user_id: d.admin_user_id,
          message: res.message || "",
        })
      }
      window.setTimeout(() => setStep(4), 900)
    } catch (e) {
      window.clearInterval(tick)
      setProvisionError(e instanceof Error ? e.message : "Provision thất bại")
      setProvisionPhase(0)
      setStep(2)
    }
  }

  const resetWizard = () => {
    setStep(0)
    setCompanyId("")
    setCompanyName("")
    setTaxCode("")
    setIndustry("")
    setCompanySize("")
    setAddress("")
    setAdminUser("")
    setAdminPass("")
    setAdminEmail("")
    setAdminName("")
    setPlan("starter")
    setSendActivationEmail(true)
    setProvisionPhase(0)
    setProvisionError(null)
    setDonePayload(null)
  }

  return (
    <>
      <ErpWorkbenchShell
        breadcrumbs={[
          { label: "SuperAdmin" },
          { label: "Công ty / Tenant", to: "/platform/tenants" },
          { label: "Tạo công ty" },
        ]}
        title="Tạo công ty (wizard)"
        subtitle="Khởi tạo tenant mới — điều hướng 5 bước, xem trước workspace & hạn mức, provision như nền tảng đám mây."
        actions={
          <Button type="button" variant="outline" size="sm" className="text-xs" asChild>
            <Link to="/platform/tenants">Quay lại danh sách</Link>
          </Button>
        }
      >
        <div className="ctw-page">
          {provisionError ? (
            <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
              <strong>Không provision được.</strong> {provisionError}
            </div>
          ) : null}

          <p className="ctw-hero-sub ctw-hero">
            5 bước: pháp nhân → admin đầu tiên → gói &amp; hạn mức → provision → xác nhận.{" "}
            <code className="rounded bg-slate-100 px-1 text-[11px]">POST /api/system/bootstrap-tenant</code>
          </p>

          <div className="ctw-rail" role="list" aria-label="Tiến trình">
            {STEPS.map((label, i) => (
              <div
                key={label}
                role="listitem"
                className={`ctw-rail-step ${i < step ? "is-done" : ""} ${i === step ? "is-active" : ""}`}
              >
                <div className="ctw-rail-badge">
                  {i < step ? <Check className="size-3.5" strokeWidth={3} /> : <span>{i + 1}</span>}
                </div>
                <span className="ctw-rail-label">{label}</span>
              </div>
            ))}
          </div>

          <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
            <div className="min-w-0 space-y-6">
              {step === 0 ? (
                <div className="ctw-card-main">
                  <div className="ctw-section-label">Thông tin công ty</div>
                  <div className="space-y-4">
                    <div className="grid gap-4 sm:grid-cols-2">
                      <div className="space-y-1.5 sm:col-span-2">
                        <Label htmlFor="cname">Tên công ty</Label>
                        <div className="ctw-input-wrap">
                          <Input
                            id="cname"
                            className="ctw-input pr-9"
                            value={companyName}
                            onChange={(e) => setCompanyName(e.target.value)}
                            placeholder="Công ty TNHH …"
                            autoComplete="organization"
                          />
                          {companyNameOk ? (
                            <span className="ctw-input-icon text-emerald-600">
                              <Check className="size-4" strokeWidth={2.5} />
                            </span>
                          ) : null}
                        </div>
                      </div>
                      <div className="space-y-1.5 sm:col-span-2">
                        <Label htmlFor="cid">Mã tenant (workspace ID)</Label>
                        <div className="ctw-input-wrap">
                          <Input
                            id="cid"
                            className="ctw-input pr-9 font-mono uppercase"
                            value={companyId}
                            onChange={(e) => setCompanyId(e.target.value.toUpperCase())}
                            placeholder="VD: PB2025"
                            autoComplete="off"
                          />
                          {normalizedId.length >= 3 ? (
                            <span
                              className={`ctw-input-icon ${tenantIdOk ? "text-emerald-600" : "text-amber-600"}`}
                            >
                              {tenantIdOk ? (
                                <Check className="size-4" strokeWidth={2.5} />
                              ) : (
                                <AlertTriangle className="size-4" />
                              )}
                            </span>
                          ) : null}
                        </div>
                        {workspaceHost ? (
                          <div className="ctw-hint-url">
                            Workspace URL: <span className="font-medium">{workspaceUrl}</span>
                          </div>
                        ) : null}
                      </div>
                      <div className="space-y-1.5">
                        <Label htmlFor="tax">Mã số thuế</Label>
                        <div className="ctw-input-wrap">
                          <Input
                            id="tax"
                            className="ctw-input pr-9"
                            value={taxCode}
                            onChange={(e) => setTaxCode(e.target.value)}
                            placeholder="Tuỳ chọn"
                          />
                          {taxCode.trim().length >= 3 ? (
                            <span className={`ctw-input-icon ${taxDuplicate ? "text-amber-600" : "text-emerald-600"}`}>
                              {taxDuplicate ? <AlertTriangle className="size-4" /> : <Check className="size-4" />}
                            </span>
                          ) : null}
                        </div>
                      </div>
                      <div className="space-y-1.5">
                        <Label htmlFor="ind">Ngành nghề</Label>
                        <select
                          id="ind"
                          className="ctw-select"
                          value={industry}
                          onChange={(e) => setIndustry(e.target.value)}
                       >
                          {INDUSTRY_OPTIONS.map((o) => (
                            <option key={o.label} value={o.value}>
                              {o.label}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="space-y-1.5">
                        <Label htmlFor="size">Quy mô công ty</Label>
                        <select
                          id="size"
                          className="ctw-select"
                          value={companySize}
                          onChange={(e) => setCompanySize(e.target.value)}
                        >
                          {SIZE_OPTIONS.map((o) => (
                            <option key={o.label} value={o.value}>
                              {o.label}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="space-y-1.5 sm:col-span-2">
                        <Label htmlFor="addr">Địa chỉ (tuỳ chọn)</Label>
                        <Input
                          id="addr"
                          className="ctw-input"
                          value={address}
                          onChange={(e) => setAddress(e.target.value)}
                          placeholder="Phục vụ xem trước — chưa lưu DB"
                        />
                      </div>
                    </div>

                    {step0Blocking.length > 0 ? (
                      <div className="ctw-validation-strip ctw-validation-strip--warn">
                        {step0Blocking.map((t) => (
                          <div key={t} className="ctw-val-row">
                            <AlertTriangle className="size-4 shrink-0 text-amber-700" />
                            <span>{t}</span>
                          </div>
                        ))}
                      </div>
                    ) : null}
                    {step0Valid ? (
                      <div className="ctw-validation-strip">
                        <div className="ctw-val-row">
                          <Check className="size-4 shrink-0 text-emerald-600" />
                          <span>
                            ✓ Tenant ID <strong className="font-mono">{normalizedId}</strong> khả dụng · ✓ Tên công
                            ty đã nhập · ✓ Workspace{" "}
                            <span className="font-medium text-emerald-800">{workspaceHost || "—"}</span> sẽ được gắn
                          </span>
                        </div>
                      </div>
                    ) : null}
                    {step0Valid && taxCode.trim().length >= 3 && taxDuplicate ? (
                      <div className="ctw-validation-strip ctw-validation-strip--warn mt-2">
                        <div className="ctw-val-row">
                          <AlertTriangle className="size-4 shrink-0 text-amber-700" />
                          <span>⚠ Mã số thuế có thể đã dùng — kiểm tra lại trước khi tiếp tục.</span>
                        </div>
                      </div>
                    ) : null}
                  </div>
                </div>
              ) : null}

              {step === 1 ? (
                <div className="ctw-card-main">
                  <div className="ctw-section-label">Admin công ty (Owner)</div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-1.5 sm:col-span-2">
                      <Label htmlFor="an">Họ tên hiển thị</Label>
                      <Input
                        id="an"
                        className="ctw-input"
                        value={adminName}
                        onChange={(e) => setAdminName(e.target.value)}
                        placeholder="Nguyễn Văn A"
                      />
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="au">Username</Label>
                      <div className="ctw-input-wrap">
                        <Input
                          id="au"
                          className="ctw-input pr-9 font-mono"
                          value={adminUser}
                          onChange={(e) => setAdminUser(e.target.value)}
                          autoComplete="off"
                          placeholder="pb.admin"
                        />
                        {adminUser.length >= 2 ? (
                          <span className={`ctw-input-icon ${usernameTaken ? "text-amber-600" : "text-emerald-600"}`}>
                            {usernameTaken ? <AlertTriangle className="size-4" /> : <Check className="size-4" />}
                          </span>
                        ) : null}
                      </div>
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="ap">Mật khẩu</Label>
                      <Input
                        id="ap"
                        type="password"
                        className="ctw-input"
                        value={adminPass}
                        onChange={(e) => setAdminPass(e.target.value)}
                        autoComplete="new-password"
                      />
                      <p className="text-[11px] text-slate-500">Demo: lưu plain text như backend hiện tại; tối thiểu 4 ký tự.</p>
                    </div>
                    <div className="space-y-1.5 sm:col-span-2">
                      <Label htmlFor="ae">Email</Label>
                      <div className="ctw-input-wrap">
                        <Input
                          id="ae"
                          type="email"
                          className="ctw-input pr-9"
                          value={adminEmail}
                          onChange={(e) => setAdminEmail(e.target.value)}
                          autoComplete="email"
                        />
                        {adminEmail.length > 0 ? (
                          <span className={`ctw-input-icon ${emailOk && !emailTaken ? "text-emerald-600" : "text-amber-600"}`}>
                            {emailOk && !emailTaken ? (
                              <Check className="size-4" />
                            ) : (
                              <AlertTriangle className="size-4" />
                            )}
                          </span>
                        ) : null}
                      </div>
                    </div>
                    <label className="flex cursor-pointer items-center gap-2 sm:col-span-2">
                      <input
                        type="checkbox"
                        checked={sendActivationEmail}
                        onChange={(e) => setSendActivationEmail(e.target.checked)}
                        className="size-4 rounded border-slate-300 text-violet-600 focus:ring-violet-500"
                      />
                      <span className="text-sm text-slate-700">Gửi email kích hoạt sau khi tạo (cần SMTP trên Control Panel)</span>
                    </label>
                  </div>
                  {adminEmail.length > 0 && !emailOk ? (
                    <div className="ctw-validation-strip ctw-validation-strip--warn mt-4">
                      <div className="ctw-val-row">
                        <AlertTriangle className="size-4 shrink-0 text-amber-700" />
                        <span>Email chưa hợp lệ.</span>
                      </div>
                    </div>
                  ) : null}
                  {emailTaken ? (
                    <div className="ctw-validation-strip ctw-validation-strip--warn mt-2">
                      <div className="ctw-val-row">
                        <AlertTriangle className="size-4 shrink-0 text-amber-700" />
                        <span>⚠ Email đã tồn tại trong hệ thống.</span>
                      </div>
                    </div>
                  ) : null}
                  {usernameTaken ? (
                    <div className="ctw-validation-strip ctw-validation-strip--warn mt-2">
                      <div className="ctw-val-row">
                        <AlertTriangle className="size-4 shrink-0 text-amber-700" />
                        <span>⚠ Username đã được dùng.</span>
                      </div>
                    </div>
                  ) : null}
                  {adminStepOk ? (
                    <div className="ctw-validation-strip mt-4">
                      <div className="ctw-val-row">
                        <Check className="size-4 shrink-0 text-emerald-600" />
                        <span>
                          ✓ Email hợp lệ · ✓ Username khả dụng · ✓ Sẵn sàng gắn với workspace{" "}
                          <strong className="font-mono">{workspaceHost || normalizedId}</strong>
                        </span>
                      </div>
                    </div>
                  ) : null}
                </div>
              ) : null}

              {step === 2 ? (
                <div className="ctw-card-main">
                  <div className="ctw-section-label">Chọn gói &amp; hạn mức</div>
                  <p className="mb-4 text-sm text-slate-600">
                    Gói lưu vào <code className="rounded bg-slate-100 px-1 text-xs">extra_settings.plan_code</code>. Hạn mức hiển thị cho
                    onboarding; enforcement API có thể bổ sung sau.
                  </p>
                  <div className="ctw-plan-grid">
                    {(Object.keys(PLAN_DEF) as PlanCode[]).map((key) => {
                      const p = PLAN_DEF[key]
                      const sel = plan === key
                      return (
                        <button
                          key={key}
                          type="button"
                          className={`ctw-plan-card ${sel ? "is-selected" : ""}`}
                          onClick={() => setPlan(key)}
                          style={sel ? { borderColor: p.accent } : undefined}
                        >
                          <div className="ctw-plan-emoji">{p.emoji}</div>
                          <div className="ctw-plan-name">{p.label}</div>
                          <div className="ctw-plan-meta">
                            Users: {p.users === 999 ? "Không giới hạn (demo)" : p.users}
                            <br />
                            Storage: {p.storageGb} GB
                            <br />
                            Pipeline/ngày: {p.pipelineDaily} job
                            <br />
                            AI quota: {p.aiTokens.toLocaleString("vi-VN")} tokens/tháng
                          </div>
                        </button>
                      )
                    })}
                  </div>
                </div>
              ) : null}

              {step === 3 ? (
                <div className="ctw-card-main">
                  <div className="ctw-section-label">Đang provision workspace</div>
                  <p className="mb-2 text-sm text-slate-600">
                    Đang khởi tạo hạ tầng cho tenant <strong className="font-mono">{normalizedId}</strong>…
                  </p>
                  <div className="ctw-provision">
                    {[
                      "Đang tạo bản ghi CSDL tenant…",
                      "Đang tạo workspace trên đĩa (data/companies/…)…",
                      "Đang chuẩn bị marts &amp; pipeline mặc định…",
                      "Đang gán phân quyền CompanyAdmin…",
                      "Đồng bộ cấu hình &amp; audit…",
                    ].map((text, i) => {
                      const done = provisionPhase > i || provisionPhase >= 5
                      const active = provisionPhase === i && !done
                      return (
                        <div
                          key={text}
                          className={`ctw-provision-line ${done ? "is-done" : ""} ${active ? "is-active" : ""}`}
                        >
                          {done ? (
                            <CheckCircle2 className="size-4 shrink-0 text-emerald-600" />
                          ) : active ? (
                            <Loader2 className="ctw-spin size-4 shrink-0 text-violet-600" />
                          ) : (
                            <CircleDashed className="size-4 shrink-0 text-slate-300" />
                          )}
                          <span>{text}</span>
                        </div>
                      )
                    })}
                  </div>
                </div>
              ) : null}

              {step === 4 ? (
                <div className="ctw-card-main">
                  <div className="ctw-done-hero">
                    <div className="ctw-done-icon">
                      <Check className="size-9" strokeWidth={2.5} />
                    </div>
                    <h2 className="text-lg font-bold text-slate-900">Tenant đã được tạo</h2>
                    <p className="mt-1 text-sm text-slate-600">
                      Workspace sẵn sàng. {donePayload?.message ? <span className="block mt-1 text-xs opacity-90">{donePayload.message}</span> : null}
                    </p>
                  </div>
                  <dl className="ctw-preview-dl mx-auto max-w-md">
                    <div>
                      <dt>Tenant ID</dt>
                      <dd className="font-mono">{donePayload?.company_id ?? normalizedId}</dd>
                    </div>
                    <div>
                      <dt>Workspace URL</dt>
                      <dd>
                        <a href={workspaceUrl} className="text-blue-600 underline" target="_blank" rel="noreferrer">
                          {workspaceUrl}
                        </a>
                      </dd>
                    </div>
                    <div>
                      <dt>Admin email</dt>
                      <dd>{adminEmail.trim()}</dd>
                    </div>
                    <div>
                      <dt>Email kích hoạt</dt>
                      <dd>
                        {sendActivationEmail
                          ? "Đã đánh dấu gửi — kiểm tra SMTP / hàng đợi (demo)"
                          : "Không gửi (tuỳ chọn)"}
                      </dd>
                    </div>
                    <div>
                      <dt>Gói</dt>
                      <dd>
                        {planSpec.emoji} {planSpec.label}
                      </dd>
                    </div>
                  </dl>
                  <div className="mt-6 flex flex-wrap justify-center gap-2">
                    <Button type="button" size="sm" variant="outline" asChild>
                      <Link to="/platform/tenants">Danh sách tenant</Link>
                    </Button>
                    <Button type="button" size="sm" onClick={resetWizard}>
                      Tạo tenant khác
                    </Button>
                  </div>
                </div>
              ) : null}
            </div>

            {/* Preview */}
            <aside className="ctw-preview" aria-label="Xem trước tenant">
              <div className="ctw-preview-head">
                <h2 className="ctw-preview-title">Xem trước</h2>
                <span className="ctw-preview-badge">Mới</span>
              </div>
              <div className="ctw-preview-company">
                <div className="ctw-preview-icon">
                  <Building2 className="size-5" />
                </div>
                <div>
                  <div className="ctw-preview-co-name">{companyName.trim() || "Tên công ty"}</div>
                  <div className="ctw-preview-co-sub">Tenant staging · SuperAdmin</div>
                </div>
              </div>
              <dl className="ctw-preview-dl">
                <div>
                  <dt>Tenant ID</dt>
                  <dd className="font-mono">{normalizedId || "—"}</dd>
                </div>
                <div>
                  <dt>Workspace</dt>
                  <dd>
                    {workspaceHost ? (
                      <a href={workspaceUrl} className="text-blue-600 font-semibold underline" target="_blank" rel="noreferrer">
                        {workspaceUrl}
                      </a>
                    ) : (
                      "—"
                    )}
                  </dd>
                </div>
                <div>
                  <dt>MST</dt>
                  <dd>{taxCode.trim() || "—"}</dd>
                </div>
                <div>
                  <dt>Ngành</dt>
                  <dd>{industry || "—"}</dd>
                </div>
                <div>
                  <dt>Quy mô</dt>
                  <dd>{companySize || "—"}</dd>
                </div>
                <div>
                  <dt>Địa chỉ</dt>
                  <dd>{address.trim() || "—"}</dd>
                </div>
                <div>
                  <dt>Admin</dt>
                  <dd>{adminEmail.trim() || adminUser.trim() || "—"}</dd>
                </div>
                <div>
                  <dt>Gói &amp; hạn mức</dt>
                  <dd>
                    {planSpec.label} · {planSpec.users === 999 ? "∞" : planSpec.users} user · {planSpec.storageGb} GB ·{" "}
                    {planSpec.aiTokens.toLocaleString("vi-VN")} AI/mo
                  </dd>
                </div>
              </dl>
              <div className="ctw-preview-note">
                Hạn mức mặc định theo gói; bước 3 có thể thay đổi trước khi provision. Workspace URL là quy ước demo (
                {WORKSPACE_DOMAIN}).
              </div>
            </aside>
          </div>
        </div>
      </ErpWorkbenchShell>

      <footer className="ctw-footer">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="text-slate-600"
          disabled={step === 3}
          asChild={step !== 3}
        >
          {step === 3 ? (
            <span>Hủy</span>
          ) : (
            <Link to="/platform/tenants">Hủy</Link>
          )}
        </Button>
        <div className="ctw-footer-progress">
          <div className="ctw-footer-bar" aria-hidden>
            <span style={{ width: `${progressPct}%` }} />
          </div>
          <div className="ctw-footer-meta">
            Bước {Math.min(step + 1, STEPS.length)} / {STEPS.length}
            {step < 3 ? ` · ${STEPS[step]}` : null}
          </div>
        </div>
        {step < 2 ? (
          <div className="flex gap-2">
            <Button type="button" variant="outline" size="sm" disabled={step === 0 || step === 3} onClick={() => setStep((s) => s - 1)}>
              Trước
            </Button>
              <Button
              type="button"
              size="sm"
              className="gap-1 bg-violet-600 hover:bg-violet-700"
              disabled={(step === 0 && !step0Valid) || (step === 1 && !adminStepOk) || step === 3}
              onClick={() => setStep((s) => s + 1)}
            >
              Tiếp theo
              <ChevronRight className="size-4" />
            </Button>
          </div>
        ) : null}
        {step === 2 ? (
          <div className="flex gap-2">
            <Button type="button" variant="outline" size="sm" disabled={bootstrap.isPending} onClick={() => setStep(1)}>
              Trước
            </Button>
            <Button
              type="button"
              size="sm"
              className="gap-1 bg-violet-600 hover:bg-violet-700"
              disabled={bootstrap.isPending}
              onClick={() => void runProvision()}
            >
              <Mail className="size-4" />
              Provision workspace
            </Button>
          </div>
        ) : null}
        {step === 4 ? (
          <Button type="button" size="sm" variant="outline" asChild>
            <Link to="/platform/tenants">Đóng</Link>
          </Button>
        ) : null}
      </footer>
    </>
  )
}
