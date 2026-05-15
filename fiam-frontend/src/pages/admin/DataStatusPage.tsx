import { Link } from "react-router-dom"
import { useCallback, useEffect, useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  Activity,
  AlertCircle,
  Check,
  CheckCircle2,
  ChevronRight,
  FileSpreadsheet,
  Home,
  Loader2,
  Lock,
  RefreshCw,
  Sparkles,
} from "lucide-react"
import { useAuthStore } from "@/stores/authStore"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { useTenantStatus } from "@/hooks/useTenantStatus"
import type { TenantSnapshot } from "@/types/tenant"
import {
  clearLastDataJob,
  loadLastDataJob,
  type LastDataJob,
} from "@/lib/lastDataJob"
import { listDataJobs } from "@/services/data.service"
import TenantActivationEmptyState from "@/components/dashboard/TenantActivationEmptyState"
import { WorkspaceScopeBanner } from "@/components/workspace/WorkspaceScopeBanner"

type StepUi = "done" | "running" | "pending" | "error"

type TimelineStep = {
  id: string
  label: string
  state: StepUi
  detail: string
  at?: string
}

function timeHm(d: Date): string {
  return d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })
}

function timeFull(d: Date): string {
  return d.toLocaleString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  })
}

function deriveSteps(
  tenant: TenantSnapshot | null | undefined,
  job: LastDataJob | null,
  now: number
): { steps: TimelineStep[]; overall: number } {
  const pipe = tenant?.pipeline
  const tenantStatus = String(tenant?.tenant_status || "").toUpperCase()
  const active = tenant?.tenant_status === "ACTIVE" && !!pipe?.mart_generated
  const uploaded = !!pipe?.uploaded || !!job
  const validated = !!pipe?.validated || (job != null && job.rowCount > 0)
  const mapped = !!pipe?.mapped || (job != null && !job.errorMessage)
  const mart = !!pipe?.mart_generated
  const dash = !!pipe?.dashboard_active || tenant?.tenant_status === "ACTIVE"

  const startedMs = job ? new Date(job.startedAt).getTime() : 0
  const elapsedMin = job && startedMs ? (now - startedMs) / 60_000 : 0

  const err = !!job?.errorMessage && !active

  const normDone = mart || active
  const etlRunning = !!pipe?.etl_running || tenantStatus === "PROCESSING"
  const normRunning = !normDone && uploaded && mapped && etlRunning

  const s0: StepUi = err ? "error" : uploaded ? "done" : "pending"
  const s1: StepUi = err ? "pending" : validated ? "done" : uploaded ? "running" : "pending"
  const s2: StepUi = err ? "pending" : mapped ? "done" : validated ? "running" : "pending"
  let s3: StepUi = "pending"
  if (normDone) s3 = "done"
  else if (normRunning) s3 = "running"
  else if (mapped && elapsedMin < 3 && !job?.errorMessage) s3 = "running"

  let s4: StepUi = "pending"
  if (mart || active) s4 = "done"
  else if (normDone) s4 = "done"
  else if ((mapped || validated) && uploaded && !mart && etlRunning) s4 = "running"

  let s5: StepUi = "pending"
  if (dash || active) s5 = "done"
  else if (mart && !dash) s5 = "running"
  else if (s4 === "done" && !mart) s5 = "pending"

  const startedAt = job ? new Date(job.startedAt) : null
  const steps: TimelineStep[] = [
    {
      id: "up",
      label: "Tải file lên",
      state: s0,
      detail: uploaded ? "File đã vào landing zone" : "Chưa có tệp mới",
      at: startedAt && uploaded ? timeHm(startedAt) : undefined,
    },
    {
      id: "val",
      label: "Kiểm tra dữ liệu",
      state: err && s0 === "done" ? "pending" : s1,
      detail:
        job && job.rowCount > 0
          ? `Đã xem ${job.rowCount.toLocaleString("vi-VN")} dòng (preview)`
          : validated
            ? "Đã kiểm tra sơ bộ trên máy và trên server"
            : "Chờ dữ liệu",
    },
    {
      id: "map",
      label: "Ánh xạ dữ liệu",
      state: err ? "pending" : s2,
      detail: mapped ? "Đã đồng bộ pipeline với workspace" : "Ánh xạ cột theo loại dữ liệu",
    },
    {
      id: "norm",
      label: "Chuẩn hóa dữ liệu",
      state: s3 === "running" ? "running" : normDone ? "done" : err ? "pending" : "pending",
      detail:
        normDone
          ? "Chuẩn hóa & làm sạch đã ghi nhận"
          : normRunning
            ? "Loại trùng, chuẩn định dạng, kiểm tra logic nghiệp vụ…"
            : "Chờ bước trước",
    },
    {
      id: "mart",
      label: "Tạo mart phân tích",
      state: s4,
      detail: mart ? "Mart risk / dashboard có trong thư mục công ty" : "risk_dashboard_table.csv …",
    },
    {
      id: "cmd",
      label: "Cập nhật AI Command Center",
      state: s5,
      detail: active ? "Dashboard & KPI đọc được mart" : "Khi mart sẵn sàng, API sẽ phục vụ Command Center",
    },
  ]

  if (err) {
    steps[0].state = job?.errorMessage?.toLowerCase().includes("tải") ? "error" : s0
  }

  const weights = steps.map((st) => {
    if (st.state === "done") return 1
    if (st.state === "running") return 0.55
    if (st.state === "error") return 0.15
    return 0
  })
  let overall = Math.round((weights.reduce<number>((a, b) => a + b, 0) / 6) * 100)
  // Không để progress "đứng ảo" quá cao khi backend chưa chạy ETL/mart.
  if (!active && !etlRunning && !mart) {
    overall = Math.min(overall, mapped ? 56 : 42)
  }

  return { steps, overall: Math.min(100, overall) }
}

function buildLogLines(job: LastDataJob | null, tenant: TenantSnapshot | null | undefined): {
  time: string
  msg: string
  tone: "ok" | "run" | "wait" | "err"
}[] {
  if (!job) {
    if (tenant?.pipeline?.uploaded) {
      return [
        {
          time: "—",
          msg: "Workspace đã có dữ liệu tải lên. Mở Upload để gửi kỳ mới — nhật ký chi tiết theo từng lần upload sẽ hiển thị sau khi bạn gửi file.",
          tone: "wait" as const,
        },
      ]
    }
    return [
      {
        time: "—",
        msg: "Chưa có lần upload gần đây trong phiên trình duyệt. Hãy gửi file từ trang Upload.",
        tone: "wait" as const,
      },
    ]
  }
  const lines: { time: string; msg: string; tone: "ok" | "run" | "wait" | "err" }[] = []
  const t0 = new Date(job.startedAt)
  lines.push({
    time: timeHm(t0),
    msg: `Upload hoàn tất — ${job.fileName}${job.sizeLabel ? ` (${job.sizeLabel})` : ""}`,
    tone: job.errorMessage ? "err" : "ok",
  })
  if (job.errorMessage) {
    lines.push({ time: timeHm(new Date()), msg: job.errorMessage, tone: "err" })
    return lines
  }
  lines.push({
    time: timeHm(t0),
    msg: `Phát hiện ${job.categoryLabel} — gửi vào kho landing.`,
    tone: "ok",
  })
  if (job.rowCount > 0) {
    lines.push({
      time: timeHm(t0),
      msg: `Kiểm tra ${job.rowCount.toLocaleString("vi-VN")} dòng — ${job.warnRows} cảnh báo, ${job.errRows} lỗi nghiêm trọng (preview). Chất lượng tuyệt đối ${job.strictQualityPct}%.`,
      tone: "ok",
    })
  }
  lines.push({
    time: timeHm(new Date(job.finishedAt ?? job.startedAt)),
    msg: "Đưa dữ liệu vào landing / chờ pipeline mart.",
    tone: "ok",
  })
  if (job.ingestionRan) {
    lines.push({
      time: timeHm(new Date(job.finishedAt ?? job.startedAt)),
      msg: "Đã chạy bước Excel → raw (admin).",
      tone: "ok",
    })
  }
  if (job.martApplied) {
    lines.push({
      time: timeHm(new Date(job.finishedAt ?? job.startedAt)),
      msg: "Đang / đã áp mart CSV vào workspace (nếu schema hợp lệ).",
      tone: "run",
    })
  }
  const active = tenant?.tenant_status === "ACTIVE"
  if (active) {
    lines.push({
      time: timeHm(new Date()),
      msg: "Dữ liệu đã sẵn sàng — AI Command Center đã được cập nhật.",
      tone: "ok",
    })
  } else {
    lines.push({
      time: "…",
      msg: "Đang tạo / chờ mart phân tích trong thư mục công ty…",
      tone: "run",
    })
  }
  return lines
}

function StepIcon({ state }: { state: StepUi }) {
  if (state === "done") return <Check className="size-5 text-emerald-600" strokeWidth={2.5} />
  if (state === "running")
    return <Loader2 className="size-5 text-blue-600 animate-spin" />
  if (state === "error") return <AlertCircle className="size-5 text-red-600" />
  return <Lock className="size-5 text-gray-300" />
}

export function DataStatusPage() {
  const user = useAuthStore((s) => s.user)
  const isSuper = user?.role === "SuperAdmin"
  const hasCompany =
    user?.company_id != null && String(user.company_id).trim() !== ""

  const [now, setNow] = useState(() => Date.now())
  const [job, setJob] = useState<LastDataJob | null>(() => loadLastDataJob())

  const tenantQuery = useTenantStatus(!isSuper && !!hasCompany, {
    refetchInterval: (query) => {
      const d = query.state.data
      if (d == null || d.tenant_status === "ACTIVE") return false
      return 5000
    },
  })

  const jobsQuery = useQuery({
    queryKey: ["data", "jobs"],
    queryFn: listDataJobs,
    enabled: !isSuper && !!hasCompany,
    staleTime: 15_000,
    refetchInterval: 15_000,
  })

  const tenant = tenantQuery.data ?? undefined

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 2000)
    return () => clearInterval(t)
  }, [])

  const reloadLocalJob = useCallback(() => {
    setJob(loadLastDataJob())
  }, [])

  const handleRefresh = useCallback(() => {
    reloadLocalJob()
    setNow(Date.now())
    void tenantQuery.refetch()
  }, [reloadLocalJob, tenantQuery])

  const handleCancelTrack = useCallback(() => {
    clearLastDataJob()
    setJob(null)
  }, [])

  const { steps, overall } = useMemo(
    () => deriveSteps(tenant, job, now),
    [tenant, job, now]
  )

  const logs = useMemo(() => buildLogLines(job, tenant), [job, tenant])

  const active = tenant?.tenant_status === "ACTIVE"
  const hasError = !!(job?.errorMessage && !active)

  const processingMode = useMemo(
    () => job?.mode ?? (active ? "refresh" : "initial"),
    [job?.mode, active]
  )

  const modeBanner =
    processingMode === "refresh"
      ? "Chế độ xử lý: Cập nhật dữ liệu phân tích"
      : "Chế độ xử lý: Kích hoạt AI Command Center lần đầu"

  const jobStatusLabel = hasError
    ? "Lỗi"
    : active
      ? "Hoàn tất"
      : job || tenant?.pipeline?.uploaded
        ? "Đang xử lý"
        : "Chờ dữ liệu"

  const statusBadgeClass = hasError
    ? "bg-red-50 text-red-800 border-red-200"
    : active
      ? "bg-emerald-50 text-emerald-800 border-emerald-200"
      : job || tenant?.pipeline?.uploaded
        ? "bg-blue-50 text-blue-800 border-blue-200"
        : "bg-gray-50 text-gray-600 border-gray-200"

  const startedAt = job ? new Date(job.startedAt) : null
  const etaAt =
    startedAt && !active && !hasError
      ? new Date(startedAt.getTime() + 3.5 * 60_000)
      : null

  const rowRate =
    job && job.rowCount > 0
      ? Math.max(200, Math.round(job.rowCount / Math.max(3, overall / 20 || 1)))
      : 0
  const processedRows =
    job && job.rowCount > 0
      ? Math.min(job.rowCount, Math.round((job.rowCount * overall) / 100))
      : 0
  const normalizedRows = active ? processedRows : Math.max(0, processedRows - (job?.errRows ?? 0))

  if (!isSuper && !hasCompany) {
    return (
      <TenantActivationEmptyState
        tenant={undefined}
        isLoading={false}
        companyName={user?.company}
        companyId={user?.company_id}
        missingCompany
      />
    )
  }

  if (isSuper) {
    return (
      <div className="min-h-full bg-[#f4f6f9] -m-6 p-4 sm:p-6 text-[13px] text-gray-800">
        <nav className="flex flex-wrap items-center gap-x-1 gap-y-1 text-xs text-gray-500 mb-4">
          <Link to="/admin" className="inline-flex items-center gap-1 hover:text-violet-700">
            <Home className="size-3.5" />
            Trang chủ
          </Link>
          <ChevronRight className="size-3.5 text-gray-400" />
          <span>Dữ liệu</span>
          <ChevronRight className="size-3.5 text-gray-400" />
          <span className="font-medium text-violet-800">Trạng thái xử lý</span>
        </nav>
        <div className="max-w-xl rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950">
          <p className="font-semibold">SuperAdmin</p>
          <p className="mt-1 text-amber-900/90 leading-relaxed">
            Trạng thái pipeline theo <strong>tenant từng công ty</strong>. Đăng nhập tài khoản công
            ty để xem tiến độ upload → mart → Command Center.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button asChild className="bg-violet-600 hover:bg-violet-700">
              <Link to="/admin/data/upload">Upload dữ liệu</Link>
            </Button>
            <Button variant="outline" asChild>
              <Link to="/admin">Mở AI Command Center</Link>
            </Button>
          </div>
        </div>
      </div>
    )
  }

  const qa = [
    {
      q: "File nào đang được xử lý?",
      a: job?.fileName ?? (tenant?.pipeline?.uploaded ? "Đã có dữ liệu trên workspace (xem landing)" : "—"),
    },
    {
      q: "Pipeline đang chạy đến bước nào?",
      a: steps.find((s) => s.state === "running")?.label ?? (active ? "Tất cả bước hoàn tất" : "Chưa chạy"),
    },
    {
      q: "Có lỗi / cảnh báo gì không?",
      a: hasError
        ? job?.errorMessage ?? "Có lỗi"
        : job
          ? `${job.warnRows} cảnh báo preview, ${job.errRows} lỗi nghiêm trọng (preview).`
          : "Không có job cục bộ — xem trang Upload để kiểm tra.",
    },
    {
      q: "Khi nào dashboard / AI Command Center dùng được?",
      a: active
        ? "Hiện đã ACTIVE — mart có trong workspace."
        : "Khi bước “Cập nhật AI Command Center” hoàn tất và tenant chuyển sang ACTIVE.",
    },
  ]

  const modeBadgeClass =
    processingMode === "refresh"
      ? "bg-violet-50 text-violet-900 border-violet-200"
      : "bg-indigo-50 text-indigo-900 border-indigo-200"

  const btnBase =
    "rounded-lg normal-case tracking-normal text-[13px] font-semibold"

  return (
    <div className="min-h-full bg-[#f4f6f9] -m-6 p-4 sm:p-6 text-[13px] text-gray-800">
      <div className="mx-auto max-w-[1320px] space-y-4">
        <nav className="flex flex-wrap items-center gap-x-1 gap-y-1 text-xs text-gray-500">
          <Link
            to="/admin"
            className="inline-flex items-center gap-1 hover:text-violet-700 rounded px-1 py-0.5"
          >
            <Home className="size-3.5 opacity-70" />
            Trang chủ
          </Link>
          <ChevronRight className="size-3.5 shrink-0 opacity-40" />
          <span>Dữ liệu</span>
          <ChevronRight className="size-3.5 shrink-0 opacity-40" />
          <span className="font-medium text-violet-800">Trạng thái xử lý</span>
        </nav>

        <header className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
          <div>
            <h1 className="text-xl font-bold text-gray-900 tracking-tight sm:text-2xl">
              Trạng thái xử lý dữ liệu
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-gray-600 leading-relaxed">
              Cầu nối giữa <strong>Upload</strong> và <strong>AI Command Center</strong> — theo dõi
              tiến trình và mart phân tích theo workspace công ty.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className={btnBase}
              disabled={tenantQuery.isFetching}
              onClick={() => void handleRefresh()}
            >
              <RefreshCw
                className={cn("size-4", tenantQuery.isFetching && "animate-spin")}
              />
              Làm mới
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className={cn(btnBase, "border-red-200 text-red-700 hover:bg-red-50")}
              onClick={handleCancelTrack}
            >
              Hủy theo dõi (xóa job cục bộ)
            </Button>
          </div>
        </header>

        <WorkspaceScopeBanner companyName={user?.company} companyId={user?.company_id} />

        {/* 4 câu hỏi */}
        <div className="grid gap-2 sm:grid-cols-2">
          {qa.map((row) => (
            <div
              key={row.q}
              className="rounded-lg border border-gray-200 bg-white px-3 py-2.5 shadow-sm"
            >
              <p className="text-[11px] font-bold uppercase tracking-wide text-gray-500">{row.q}</p>
              <p className="mt-1 text-sm text-gray-800 leading-snug">{row.a}</p>
            </div>
          ))}
        </div>

        {/* Tóm tắt công ty + job */}
        <div className="rounded-xl border border-gray-200 shadow-sm bg-white overflow-hidden">
          <div className="flex flex-col gap-4 p-4 sm:p-5 lg:flex-row lg:items-start lg:justify-between">
            <div className="flex gap-3 min-w-0">
              <div className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-700">
                <FileSpreadsheet className="size-7" />
              </div>
              <div className="min-w-0">
                <p className="text-xs font-semibold text-gray-500">Trạng thái xử lý dữ liệu</p>
                <p className="text-sm font-bold text-gray-900">
                  Công ty: <span className="text-violet-900">{user?.company ?? "—"}</span>
                </p>
                <p className="mt-0.5 text-sm text-gray-700">
                  Job:{" "}
                  <span className="font-mono font-medium text-gray-900">
                    {job?.fileName ?? "— (chưa có job từ trình duyệt)"}
                  </span>
                </p>
                <p className="mt-1 text-xs text-gray-500">
                  Mã job: <span className="font-mono">{job?.jobId ?? "—"}</span>
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={cn(
                  "inline-flex items-center rounded-full border px-3 py-1 text-xs font-bold",
                  statusBadgeClass
                )}
              >
                Trạng thái: {jobStatusLabel}
              </span>
              <span
                className={cn(
                  "inline-flex items-center rounded-full border px-3 py-1 text-xs font-semibold",
                  modeBadgeClass
                )}
              >
                {modeBanner}
              </span>
            </div>
          </div>

          <div className="border-t border-gray-100 px-4 sm:px-5 pb-4 sm:pb-5">
            <div className="flex flex-wrap items-center justify-between gap-2 pt-3">
              <span className="text-xs font-semibold text-gray-700">
                Tiến độ tổng thể: {overall}%
              </span>
              {startedAt ? (
                <span className="text-[11px] text-gray-500">
                  Bắt đầu: {timeFull(startedAt)}
                  {etaAt ? ` · Ước tính: ${timeFull(etaAt)}` : ""}
                </span>
              ) : null}
            </div>
            <div className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-gray-100">
              <div
                className={cn(
                  "h-full rounded-full transition-all duration-500",
                  hasError ? "bg-red-500" : "bg-blue-600"
                )}
                style={{ width: `${overall}%` }}
              />
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12 lg:gap-5">
          <div className="lg:col-span-8 space-y-4">
            <section className="rounded-xl border border-gray-200 bg-white p-4 sm:p-5 shadow-sm">
              <div className="flex items-center gap-2 text-sm font-bold text-gray-900">
                <Activity className="size-4 text-blue-600" />
                Pipeline timeline
              </div>
              <p className="mt-1 text-xs text-gray-500">
                Theo dõi các bước từ tải file đến Command Center (đồng bộ với{" "}
                <code className="rounded bg-gray-100 px-1 text-[11px]">tenant_status</code> + lần
                upload gần nhất).
              </p>

              <div className="mt-4 overflow-x-auto pb-2">
                <div className="flex min-w-[720px] items-start justify-between gap-1">
                  {steps.map((step) => (
                    <div
                      key={step.id}
                      className="flex flex-1 flex-col items-center gap-1.5 text-center px-0.5"
                    >
                      <div
                        className={cn(
                          "flex size-10 items-center justify-center rounded-full border-2 transition-colors",
                          step.state === "done" &&
                            "border-emerald-500 bg-emerald-50 text-emerald-700",
                          step.state === "running" &&
                            "border-blue-500 bg-blue-50 text-blue-700",
                          step.state === "error" && "border-red-400 bg-red-50",
                          step.state === "pending" && "border-gray-200 bg-gray-50 text-gray-400"
                        )}
                      >
                        <StepIcon state={step.state} />
                      </div>
                      <span className="text-[10px] font-semibold leading-tight text-gray-900 max-w-[100px]">
                        {step.label}
                      </span>
                      <span
                        className={cn(
                          "text-[9px] font-medium",
                          step.state === "done" && "text-emerald-700",
                          step.state === "running" && "text-blue-700",
                          step.state === "pending" && "text-gray-400",
                          step.state === "error" && "text-red-700"
                        )}
                      >
                        {step.state === "done"
                          ? "Hoàn tất"
                          : step.state === "running"
                            ? "Đang chạy"
                            : step.state === "error"
                              ? "Lỗi"
                              : "Chờ xử lý"}
                      </span>
                      {step.at ? (
                        <span className="text-[9px] text-gray-400 tabular-nums">{step.at}</span>
                      ) : null}
                    </div>
                  ))}
                </div>
              </div>

              <div className="mt-4 rounded-lg border border-gray-100 bg-gray-50/80 px-3 py-2 text-xs text-gray-700">
                <strong className="text-gray-900">Bước hiện tại:</strong>{" "}
                {steps.find((s) => s.state === "running")?.detail ??
                  (active
                    ? "Tất cả bước đã hoàn tất."
                    : "Chưa có bước đang chạy — chờ upload hoặc mart.")}
              </div>
            </section>

            <section className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
              <div className="px-4 py-3 border-b border-gray-100 flex items-center justify-between">
                <span className="text-xs font-bold uppercase tracking-wide text-gray-600">
                  Nhật ký xử lý
                </span>
                <span className="text-[10px] text-gray-400">
                  Tự động làm mới tenant mỗi ~5s khi chưa ACTIVE
                </span>
              </div>
              <ul className="divide-y divide-gray-100 max-h-[320px] overflow-y-auto">
                {logs.map((line, i) => (
                  <li
                    key={i}
                    className="flex gap-3 px-4 py-2.5 text-sm text-gray-800 items-start"
                  >
                    <span className="shrink-0 tabular-nums text-xs text-gray-500 w-14">
                      {line.time}
                    </span>
                    <span
                      className={cn(
                        "mt-0.5 size-2 shrink-0 rounded-full",
                        line.tone === "ok" && "bg-emerald-500",
                        line.tone === "run" && "bg-blue-500",
                        line.tone === "wait" && "bg-gray-300",
                        line.tone === "err" && "bg-red-500"
                      )}
                    />
                    <span className="leading-snug flex-1">{line.msg}</span>
                  </li>
                ))}
              </ul>
            </section>
          </div>

          <div className="lg:col-span-4 space-y-4">
            <section className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm space-y-3">
              <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500">
                Thông tin job
              </h3>
              <dl className="space-y-2 text-sm">
                <div className="flex justify-between gap-2"> 
                  <dt className="text-gray-500">Người chạy</dt>
                  <dd className="font-medium text-gray-900 text-right">
                    {job?.uploaderName ?? user?.name ?? user?.username ?? "—"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-gray-500">Thời gian bắt đầu</dt>
                  <dd className="font-medium text-gray-900 text-right tabular-nums">
                    {startedAt ? timeFull(startedAt) : "—"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-gray-500">Loại dữ liệu</dt>
                  <dd className="font-medium text-gray-900 text-right">
                    {job?.categoryLabel ?? "—"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-gray-500">Số dòng (preview)</dt>
                  <dd className="font-medium text-gray-900 text-right tabular-nums">
                    {job?.rowCount != null ? job.rowCount.toLocaleString("vi-VN") : "—"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-gray-500">Chế độ</dt>
                  <dd className="font-medium text-right text-violet-800">
                    {processingMode === "refresh"
                      ? "Refresh analytics"
                      : "Initial activation"}
                  </dd>
                </div>
              </dl>
            </section>

            <section className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500">
                Chỉ số xử lý (ước lượng)
              </h3>
              <ul className="text-sm text-gray-700 space-y-1.5">
                <li className="flex justify-between">
                  <span>Tốc độ</span>
                  <span className="font-medium tabular-nums">
                    {rowRate ? `~ ${rowRate.toLocaleString("vi-VN")} dòng/giây` : "—"}
                  </span>
                </li>
                <li className="flex justify-between">
                  <span>Dòng đã xử lý</span>
                  <span className="font-medium tabular-nums">
                    {job?.rowCount
                      ? `${processedRows.toLocaleString("vi-VN")} / ${job.rowCount.toLocaleString("vi-VN")}`
                      : "—"}
                  </span>
                </li>
                <li className="flex justify-between">
                  <span>Dòng chuẩn hóa (ước lượng)</span>
                  <span className="font-medium tabular-nums">
                    {job?.rowCount ? normalizedRows.toLocaleString("vi-VN") : "—"}
                  </span>
                </li>
                <li className="flex justify-between">
                  <span>Tỷ lệ thành công (preview)</span>
                  <span className="font-medium text-emerald-700 tabular-nums">
                    {job?.strictQualityPct != null ? `${job.strictQualityPct}%` : "—"}
                  </span>
                </li>
              </ul>
            </section>

            <section className="rounded-xl border border-violet-100 bg-gradient-to-br from-violet-50/90 to-white p-4 shadow-sm space-y-2">
              <h3 className="text-xs font-bold uppercase tracking-wide text-violet-900 flex items-center gap-1.5">
                <Sparkles className="size-3.5" />
                Bước tiếp theo
              </h3>
              <ul className="text-sm text-gray-700 space-y-1.5 list-none">
                <li className="flex gap-2">
                  <Check className="size-4 text-emerald-600 shrink-0" />
                  Tạo mart phân tích (risk, revenue, aging…)
                </li>
                <li className="flex gap-2">
                  <Check className="size-4 text-emerald-600 shrink-0" />
                  Cập nhật dữ liệu cho AI Command Center
                </li>
                <li className="flex gap-2">
                  <Check className="size-4 text-emerald-600 shrink-0" />
                  Sinh lại chỉ số rủi ro và insight
                </li>
              </ul>
              <p className="text-[11px] text-gray-500 pt-1">
                Bạn sẽ nhận thông báo trên giao diện khi quy trình hoàn tất (email — sắp có).
              </p>
            </section>

            {active ? (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/80 p-4 shadow-sm space-y-3">
                <div className="flex items-start gap-2">
                  <CheckCircle2 className="size-6 text-emerald-600 shrink-0" />
                  <div>
                    <p className="font-bold text-emerald-950">Dữ liệu đã sẵn sàng</p>
                    <p className="text-sm text-emerald-900/90 mt-1">
                      AI Command Center đã được cập nhật theo mart trong workspace.
                    </p>
                  </div>
                </div>
                <Button asChild className="w-full bg-violet-600 hover:bg-violet-700">
                  <Link to="/admin" className={btnBase}>
                    Mở AI Command Center
                  </Link>
                </Button>
              </div>
            ) : null}

            <div className="flex flex-col gap-2">
              <Button variant="outline" asChild className={btnBase}>
                <Link to="/admin/data/upload">Quay lại Upload</Link>
              </Button>
            </div>
          </div>
        </div>

        {/* Lịch sử xử lý từ server */}
        <section className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-gray-100 flex items-center justify-between">
            <span className="text-xs font-bold uppercase tracking-wide text-gray-600">
              Lịch sử xử lý (server)
            </span>
            <span className="text-[10px] text-gray-400">
              {jobsQuery.data ? `${jobsQuery.data.length} job gần đây` : ""}
            </span>
          </div>
          {jobsQuery.isLoading ? (
            <div className="px-4 py-3 text-sm text-gray-500 flex items-center gap-2">
              <Loader2 className="size-4 animate-spin" />
              Đang tải…
            </div>
          ) : !jobsQuery.data?.length ? (
            <p className="px-4 py-3 text-sm text-gray-500">Chưa có job nào trên server.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-gray-800">
                <thead className="bg-gray-50 text-[11px] text-gray-500 uppercase tracking-wide">
                  <tr>
                    <th className="px-4 py-2 text-left font-semibold">Job ID</th>
                    <th className="px-4 py-2 text-left font-semibold">Trạng thái</th>
                    <th className="px-4 py-2 text-left font-semibold">Bước</th>
                    <th className="px-4 py-2 text-right font-semibold">%</th>
                    <th className="px-4 py-2 text-left font-semibold">Thời gian</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-100">
                  {jobsQuery.data.slice(0, 20).map((j) => (
                    <tr key={j.job_id} className="hover:bg-gray-50/50">
                      <td className="px-4 py-2 font-mono text-[11px] text-gray-600 max-w-[180px] truncate">
                        {j.job_id}
                      </td>
                      <td className="px-4 py-2">
                        <span
                          className={cn(
                            "inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold",
                            j.status === "success" && "bg-emerald-50 text-emerald-800 border-emerald-200",
                            j.status === "failed" && "bg-red-50 text-red-800 border-red-200",
                            j.status === "running" && "bg-blue-50 text-blue-800 border-blue-200",
                            j.status === "queued" && "bg-gray-50 text-gray-600 border-gray-200"
                          )}
                        >
                          {j.status}
                        </span>
                      </td>
                      <td className="px-4 py-2 text-gray-600">{j.progress?.step ?? "—"}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{j.progress?.pct ?? 0}%</td>
                      <td className="px-4 py-2 text-gray-500">
                        {j.created_at
                          ? new Date(j.created_at).toLocaleString("vi-VN", {
                              hour: "2-digit",
                              minute: "2-digit",
                              day: "2-digit",
                              month: "2-digit",
                            })
                          : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
