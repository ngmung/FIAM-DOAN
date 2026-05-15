import { Link } from "react-router-dom"
import {
  CheckCircle2,
  Circle,
  Loader2,
  Sparkles,
  Upload,
  BarChart3,
  Database,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import type { TenantSnapshot } from "@/types/tenant"
import { cn } from "@/lib/utils"

type Step = {
  id: string
  label: string
  done: boolean
  hint?: string
}

function stepsFromTenant(t: TenantSnapshot | null | undefined): Step[] {
  const on = t?.onboarding
  const pipe = t?.pipeline
  return [
    {
      id: "sales",
      label: "Upload dữ liệu bán hàng",
      done: !!on?.sales_uploaded,
    },
    {
      id: "payment",
      label: "Upload dữ liệu thu tiền / thanh toán",
      done: !!on?.payment_uploaded,
    },
    {
      id: "verify",
      label: "Validate dữ liệu",
      done: !!pipe?.validated || (pipe?.uploaded ?? false),
      hint: "Kiểm tra preview trên trang upload",
    },
    {
      id: "mart",
      label: "Generate marts",
      done: !!pipe?.mart_generated,
    },
    {
      id: "dash",
      label: "Activate dashboard",
      done: t?.tenant_status === "ACTIVE" || !!pipe?.dashboard_active,
    },
  ]
}

function ProcessingRail({ t }: { t: TenantSnapshot | null | undefined }) {
  const pipe = t?.pipeline
  const phases: { key: string; label: string; on: boolean }[] = [
    { key: "u", label: "Uploaded", on: !!pipe?.uploaded },
    { key: "v", label: "Validated", on: !!pipe?.validated },
    { key: "m", label: "Mapped", on: !!pipe?.mapped },
    { key: "e", label: "ETL", on: !!pipe?.etl_running },
    { key: "g", label: "Mart", on: !!pipe?.mart_generated },
    { key: "d", label: "Dashboard", on: !!pipe?.dashboard_active },
  ]
  return (
    <div className="rounded-lg border border-gray-200 bg-white p-3">
      <p className="text-[10px] font-bold uppercase tracking-wide text-gray-500 mb-2">
        Processing timeline
      </p>
      <div className="flex flex-wrap gap-1.5">
        {phases.map((p, i) => (
          <span key={p.key} className="flex items-center gap-1 text-[11px] text-gray-600">
            {i > 0 ? <span className="text-gray-300">→</span> : null}
            <span
              className={cn(
                "rounded-full px-2 py-0.5 font-medium",
                p.on ? "bg-emerald-100 text-emerald-800" : "bg-gray-100 text-gray-500"
              )}
            >
              {p.label}
            </span>
          </span>
        ))}
      </div>
    </div>
  )
}

type Props = {
  tenant: TenantSnapshot | null | undefined
  isLoading: boolean
  companyName?: string | null
  /** Mã tenant / company_id — mỗi mã tương ứng một kho dữ liệu riêng khi upload */
  companyId?: string | null
  /** Chưa có company_id — không thể gọi API tenant */
  missingCompany?: boolean
}

export default function TenantActivationEmptyState({
  tenant,
  isLoading,
  companyName,
  companyId,
  missingCompany,
}: Props) {
  const steps = stepsFromTenant(tenant)
  const doneCount = steps.filter((s) => s.done).length

  if (missingCompany) {
    return (
      <div className="min-h-[60vh] flex flex-col items-center justify-start pt-4 pb-12 px-4">
        <div className="max-w-[640px] w-full space-y-6">
          <div className="text-center space-y-2">
            <div className="inline-flex items-center justify-center rounded-full bg-amber-100 p-3 text-amber-800">
              <Sparkles className="size-8" />
            </div>
            <h1 className="text-2xl font-bold text-gray-900 tracking-tight">
              Tài khoản chưa gán doanh nghiệp
            </h1>
            <p className="text-sm text-gray-600 leading-relaxed">
              Để kích hoạt <strong>AI Command Center</strong>, tài khoản cần được gán{" "}
              <strong>mã công ty</strong>. Hãy liên hệ quản trị hệ thống để hoàn tất bước này.
            </p>
          </div>
          <div className="rounded-2xl border border-gray-200 bg-white shadow-sm p-6 text-sm text-gray-700">
            <p>
              Sau khi được gán doanh nghiệp, bạn sẽ thấy checklist onboarding: upload bán hàng &amp; thu
              tiền → validate → sinh mart → bật dashboard.
            </p>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-[60vh] flex flex-col items-center justify-start pt-4 pb-12 px-4">
      <div className="max-w-[640px] w-full space-y-6">
        <div className="text-center space-y-2">
          <div className="inline-flex items-center justify-center rounded-full bg-violet-100 p-3 text-violet-700">
            <Sparkles className="size-8" />
          </div>
          <h1 className="text-2xl font-bold text-gray-900 tracking-tight">
            Doanh nghiệp chưa kích hoạt AI Command Center
          </h1>
          <p className="text-sm text-gray-600 leading-relaxed">
            {companyName ? (
              <>
                Doanh nghiệp{" "}
                <span className="font-medium text-gray-800">{companyName}</span> chưa có mart phân
                tích để bật đầy đủ dashboard.
              </>
            ) : (
              <>Chưa có mart phân tích trong workspace công ty — dashboard nâng cao chưa bật.</>
            )}{" "}
            Hoàn tất các bước dưới đây để đưa tenant sang <strong>ACTIVE</strong> như một SaaS thật.
          </p>
          {companyId != null && String(companyId).trim() !== "" ? (
            <p className="text-xs text-gray-600 pt-1">
              Dữ liệu upload và mart gắn với mã workspace{" "}
              <code className="rounded border border-violet-200 bg-white px-1.5 py-0.5 font-mono text-[11px] font-semibold text-violet-900">
                {String(companyId).trim()}
              </code>
              — không trộn với công ty khác.
            </p>
          ) : null}
        </div>

        <div className="rounded-2xl border border-violet-200/80 bg-gradient-to-b from-violet-50/90 to-white shadow-sm p-6 space-y-4">
          <div className="flex items-center gap-2 text-violet-900">
            <Database className="size-5 shrink-0" />
            <span className="font-semibold text-sm">Trạng thái tenant</span>
            {isLoading ? (
              <Loader2 className="size-4 animate-spin ml-auto text-violet-600" />
            ) : (
              <span className="ml-auto text-xs font-mono font-bold uppercase tracking-wide bg-white/80 border border-violet-100 px-2 py-1 rounded">
                {tenant?.tenant_status ?? "—"}
              </span>
            )}
          </div>

          <p className="text-xs text-gray-600 leading-relaxed">
            Tiến độ checklist:{" "}
            <span className="font-semibold text-gray-900">
              {doneCount}/{steps.length}
            </span>
          </p>

          <ul className="space-y-2.5">
            {steps.map((s) => (
              <li
                key={s.id}
                className="flex gap-3 text-sm text-gray-800 items-start rounded-lg border border-gray-100 bg-white/80 px-3 py-2"
              >
                {s.done ? (
                  <CheckCircle2 className="size-5 text-emerald-600 shrink-0 mt-0.5" />
                ) : (
                  <Circle className="size-5 text-gray-300 shrink-0 mt-0.5" />
                )}
                <div>
                  <span className={cn(s.done && "text-gray-500 line-through")}>{s.label}</span>
                  {s.hint && !s.done ? (
                    <p className="text-[11px] text-gray-500 mt-0.5">{s.hint}</p>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>

          <ProcessingRail t={tenant} />

          <div className="flex flex-col sm:flex-row gap-2 pt-2">
            <Button asChild className="bg-violet-600 hover:bg-violet-700">
              <Link to="/admin/data/upload" className="inline-flex items-center gap-2">
                <Upload className="size-4" />
                Upload dữ liệu
              </Link>
            </Button>
            <Button variant="outline" asChild>
              <Link to="/admin/data/status" className="inline-flex items-center gap-2">
                <BarChart3 className="size-4" />
                Trạng thái pipeline
              </Link>
            </Button>
          </div>
        </div>

        <p className="text-center text-[11px] text-gray-500">
          Sau khi mart được tạo trong thư mục công ty, trạng thái chuyển sang{" "}
          <strong>ACTIVE</strong> và dashboard đầy đủ sẽ hiển thị tự động.
        </p>
      </div>
    </div>
  )
}
