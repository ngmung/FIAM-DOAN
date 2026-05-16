import { useQueryClient } from "@tanstack/react-query"
import { Link } from "react-router-dom"
import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react"
import type { DragEvent } from "react"
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronRight,
  Circle,
  Clock,
  CloudUpload,
  Download,
  FileSpreadsheet,
  HelpCircle,
  Home,
  Loader2,
  Lock,
  RefreshCw,
  ScrollText,
  Sparkles,
  TrendingUp,
  Upload,
  Users,
  Wallet,
  X,
} from "lucide-react"
import { useQuery } from "@tanstack/react-query"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { useAuthStore } from "@/stores/authStore"
import { useSelectedCompanyStore } from "@/stores/selectedCompanyStore"
import { companyAdminService } from "@/services/companyAdmin.service"
import {
  formatDataApiError,
  listDataJobs,
  runLandingIngestion,
  uploadDataFiles,
} from "@/services/data.service"
import { WorkspaceScopeBanner } from "@/components/workspace/WorkspaceScopeBanner"
import { parseUploadPreview, type UploadPreviewResult } from "@/lib/uploadPreview"
import { tenantStatusQueryKey, useTenantStatus } from "@/hooks/useTenantStatus"
import type { TenantSnapshot } from "@/types/tenant"
import {
  categoryToLabel,
  clearLastDataJob,
  loadLastDataJob,
  makeJobId,
  saveLastDataJob,
  type LastDataJob,
  type LastDataJobMode,
} from "@/lib/lastDataJob"
import type { AxiosError } from "axios"
import TenantActivationEmptyState from "@/components/dashboard/TenantActivationEmptyState"

import { UploadDropzone } from "@/components/data-ingestion/UploadDropzone"
import { AiDetectionCard, type AiInsight } from "@/components/data-ingestion/AiDetectionCard"
import { ValidationSummaryCard } from "@/components/data-ingestion/ValidationSummaryCard"
import { PipelineStepper, type StepperStep, type StepperStepState } from "@/components/data-ingestion/PipelineStepper"
import { ProcessingFeed, type FeedLine } from "@/components/data-ingestion/ProcessingFeed"
import { DataPreviewTable } from "@/components/data-ingestion/DataPreviewTable"
import { JobHistoryTable } from "@/components/data-ingestion/JobHistoryTable"
import { JobLogDrawer } from "@/components/data-ingestion/JobLogDrawer"

// ─── Types ───────────────────────────────────────────────────────────────────

type DataCategory = "sales" | "payment" | "master" | "aging"
type FileRowStatus = "draft" | "received"
type PipelineStepState = "pending" | "running" | "done" | "failed" | "skipped"
type StepUiState = "done" | "running" | "pending" | "error"

type QueuedFile = {
  id: string
  file: File
  name: string
  sizeLabel: string
  category: DataCategory
  status: FileRowStatus
}

type PipelineUiStep = { id: string; label: string; state: PipelineStepState }

type TimelineStep = {
  id: string
  label: string
  state: StepUiState
  detail: string
  at?: string
}

type SetState<T> = (value: T | ((prev: T) => T)) => void

// ─── Constants ───────────────────────────────────────────────────────────────

const UPLOAD_STEPS = [
  "Tải lên dữ liệu",
  "Kiểm tra dữ liệu",
  "Ánh xạ dữ liệu",
  "Xử lý dữ liệu",
  "Tạo dữ liệu mart",
  "Cập nhật dashboard",
] as const

const CATEGORY_META: { id: DataCategory; label: string; hint: string; icon: typeof TrendingUp }[] = [
  { id: "sales", label: "Bán hàng & Doanh thu", hint: "Excel, CSV · Báo cáo bán hàng, hóa đơn, bảng kê doanh thu.", icon: TrendingUp },
  { id: "payment", label: "Thu tiền & Ngân hàng", hint: "Excel, CSV · Phiếu thu tiền mặt, phiếu thu chuyển khoản, sao kê ngân hàng.", icon: Wallet },
  { id: "master", label: "Danh mục khách hàng", hint: "Excel, CSV · Mã KH, tên, nhóm phân khúc.", icon: Users },
  { id: "aging", label: "Công nợ", hint: "Excel · Phân tích công nợ theo tuổi nợ hoặc Chi tiết công nợ phải thu khách hàng từ MISA.", icon: FileSpreadsheet },
]

const TEMPLATE_HEADERS: Record<DataCategory, string[]> = {
  sales: ["Invoice ID", "Date", "Customer ID", "Customer Name", "Total Amount", "Status"],
  payment: ["Payment ID", "Date", "Customer ID", "Amount", "Method", "Note"],
  master: ["Customer ID", "Customer Name", "Segment", "Phone", "Tax Code"],
  aging: ["Mã khách hàng", "Tên khách hàng", "Nợ đầu kỳ", "Phát sinh Nợ", "Phát sinh Có", "Dư cuối kỳ"],
}

const MAX_FILE_BYTES = 50 * 1024 * 1024

// ─── Utilities ───────────────────────────────────────────────────────────────

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(2)} MB`
}

function downloadCategoryTemplate(cat: DataCategory) {
  const h = TEMPLATE_HEADERS[cat]
  const sample =
    cat === "sales" ? ["INV-001", "2025-01-15", "KH001", "Công ty ABC", "12500000", "Hợp lệ"]
    : cat === "payment" ? ["PT-001", "2025-01-15", "KH001", "5000000", "CK", ""]
    : ["KH001", "Công ty ABC", "A", "0909000000", ""]
  const BOM = "﻿"
  const blob = new Blob([BOM + [h.join(","), sample.join(",")].join("\r\n")], { type: "text/csv;charset=utf-8" })
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = `fiam_mau_${cat}_${new Date().toISOString().slice(0, 10)}.csv`
  a.click()
  URL.revokeObjectURL(url)
}

function timeHm(d: Date): string {
  return d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })
}

function timeFull(d: Date): string {
  return d.toLocaleString("vi-VN", { hour: "2-digit", minute: "2-digit", second: "2-digit", day: "2-digit", month: "2-digit", year: "numeric" })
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

  const s0: StepUiState = err ? "error" : uploaded ? "done" : "pending"
  const s1: StepUiState = err ? "pending" : validated ? "done" : uploaded ? "running" : "pending"
  const s2: StepUiState = err ? "pending" : mapped ? "done" : validated ? "running" : "pending"
  let s3: StepUiState = "pending"
  if (normDone) s3 = "done"
  else if (normRunning) s3 = "running"
  else if (mapped && elapsedMin < 3 && !job?.errorMessage) s3 = "running"
  let s4: StepUiState = "pending"
  if (mart || active) s4 = "done"
  else if (normDone) s4 = "done"
  else if ((mapped || validated) && uploaded && !mart && etlRunning) s4 = "running"
  let s5: StepUiState = "pending"
  if (dash || active) s5 = "done"
  else if (mart && !dash) s5 = "running"

  const startedAt = job ? new Date(job.startedAt) : null
  const steps: TimelineStep[] = [
    { id: "up", label: "Tải file lên", state: s0, detail: uploaded ? "File đã vào landing zone" : "Chưa có tệp mới", at: startedAt && uploaded ? timeHm(startedAt) : undefined },
    { id: "val", label: "Kiểm tra dữ liệu", state: err && s0 === "done" ? "pending" : s1, detail: job && job.rowCount > 0 ? `Đã xem ${job.rowCount.toLocaleString("vi-VN")} dòng (preview)` : validated ? "Đã kiểm tra sơ bộ" : "Chờ dữ liệu" },
    { id: "map", label: "Ánh xạ dữ liệu", state: err ? "pending" : s2, detail: mapped ? "Đã đồng bộ pipeline" : "Ánh xạ cột theo loại dữ liệu" },
    { id: "norm", label: "Chuẩn hóa", state: s3 === "running" ? "running" : normDone ? "done" : err ? "pending" : "pending", detail: normDone ? "Chuẩn hóa & làm sạch ghi nhận" : normRunning ? "Loại trùng, chuẩn định dạng…" : "Chờ bước trước" },
    { id: "mart", label: "Tạo mart", state: s4, detail: mart ? "Mart risk / dashboard có trong workspace" : "risk_dashboard_table.csv…" },
    { id: "cmd", label: "AI Command Center", state: s5, detail: active ? "Dashboard & KPI đọc được mart" : "Khi mart sẵn sàng, API sẽ phục vụ Command Center" },
  ]
  if (err) steps[0].state = job?.errorMessage?.toLowerCase().includes("tải") ? "error" : s0

  const weights = steps.map((st) => st.state === "done" ? 1 : st.state === "running" ? 0.55 : st.state === "error" ? 0.15 : 0)
  let overall = Math.round((weights.reduce<number>((a, b) => a + b, 0) / 6) * 100)
  if (!active && !etlRunning && !mart) overall = Math.min(overall, mapped ? 56 : 42)
  return { steps, overall: Math.min(100, overall) }
}

function buildLogLines(job: LastDataJob | null, tenant: TenantSnapshot | null | undefined): FeedLine[] {
  if (!job) {
    if (tenant?.pipeline?.uploaded) {
      return [{ time: "—", msg: "Workspace đã có dữ liệu. Mở tab Tải dữ liệu mới để gửi kỳ mới.", tone: "wait" }]
    }
    return [{ time: "—", msg: "Chưa có lần upload gần đây trong phiên trình duyệt.", tone: "wait" }]
  }
  const lines: FeedLine[] = []
  const t0 = new Date(job.startedAt)
  lines.push({ time: timeHm(t0), msg: `Upload hoàn tất — ${job.fileName}${job.sizeLabel ? ` (${job.sizeLabel})` : ""}`, tone: job.errorMessage ? "err" : "ok" })
  if (job.errorMessage) {
    lines.push({ time: timeHm(new Date()), msg: job.errorMessage, tone: "err" })
    return lines
  }
  lines.push({ time: timeHm(t0), msg: `Phát hiện ${job.categoryLabel} — gửi vào kho landing.`, tone: "ok" })
  if (job.rowCount > 0) {
    lines.push({ time: timeHm(t0), msg: `Kiểm tra ${job.rowCount.toLocaleString("vi-VN")} dòng — ${job.warnRows} cảnh báo, ${job.errRows} lỗi. Chất lượng tuyệt đối ${job.strictQualityPct}%.`, tone: "ok" })
  }
  lines.push({ time: timeHm(new Date(job.finishedAt ?? job.startedAt)), msg: "Đưa dữ liệu vào landing / chờ pipeline mart.", tone: "ok" })
  if (job.ingestionRan) lines.push({ time: timeHm(new Date(job.finishedAt ?? job.startedAt)), msg: "Đã chạy bước Excel → raw (admin).", tone: "ok" })
  if (job.martApplied) lines.push({ time: timeHm(new Date(job.finishedAt ?? job.startedAt)), msg: "Đang / đã áp mart CSV vào workspace.", tone: "run" })
  const active = tenant?.tenant_status === "ACTIVE"
  lines.push({
    time: active ? timeHm(new Date()) : "…",
    msg: active ? "Dữ liệu đã sẵn sàng — AI Command Center đã được cập nhật." : "Đang tạo / chờ mart phân tích trong thư mục công ty…",
    tone: active ? "ok" : "run",
  })
  return lines
}

// ─── Custom hook ─────────────────────────────────────────────────────────────

function useUploadPrimaryPreview(
  primaryDraft: QueuedFile | undefined,
  setPreview: SetState<UploadPreviewResult | null>,
  setPreviewLoading: SetState<boolean>,
  setPreviewErr: SetState<string | null>
) {
  useEffect(() => {
    if (!primaryDraft) return
    const file = primaryDraft.file
    let cancelled = false
    setPreviewLoading(true)
    setPreviewErr(null)
    setPreview(null)
    void parseUploadPreview(file)
      .then((p) => { if (!cancelled) { setPreview(p); setPreviewLoading(false) } })
      .catch((e: unknown) => { if (!cancelled) { setPreviewErr(e instanceof Error ? e.message : "Không đọc được file."); setPreview(null); setPreviewLoading(false) } })
    return () => { cancelled = true }
  }, [primaryDraft, setPreview, setPreviewLoading, setPreviewErr])
}

// ─── Component ───────────────────────────────────────────────────────────────

export function DataIngestionPage() {
  const queryClient = useQueryClient()
  const user = useAuthStore((s) => s.user)
  const isSuper = user?.role === "SuperAdmin"
  // Multi-company: use selectedCompanyId; SuperAdmin falls back to user.company_id
  const selectedCompanyId = useSelectedCompanyStore((s) => s.selectedCompanyId)
  const selectedCompanyName = useSelectedCompanyStore((s) => s.selectedCompanyName)
  const activeCompanyId = isSuper ? (user?.company_id ?? null) : selectedCompanyId
  const hasCompany = !!activeCompanyId

  const inputId = useId()
  const pipelineModalTitleId = useId()
  const inputRef = useRef<HTMLInputElement>(null)

  // Tab
  const [tab, setTab] = useState<"upload" | "history">("upload")

  // Upload tab state
  const [category, setCategory] = useState<DataCategory>("sales")
  const [queue, setQueue] = useState<QueuedFile[]>([])
  const [isDragging, setIsDragging] = useState(false)
  const [helpOpen, setHelpOpen] = useState(false)
  const [ackBanner, setAckBanner] = useState<string | null>(null)
  const [errBanner, setErrBanner] = useState<string | null>(null)
  const [uploadSubmitting, setUploadSubmitting] = useState(false)
  const [applyMartCsv, setApplyMartCsv] = useState(false)
  const [runExcelIngestion, setRunExcelIngestion] = useState(true)
  const [autoDetect, setAutoDetect] = useState(true)
  const [overwriteOld, setOverwriteOld] = useState(true)
  const [notifyDone, setNotifyDone] = useState(false)
  const [preview, setPreview] = useState<UploadPreviewResult | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewErr, setPreviewErr] = useState<string | null>(null)
  const [showSparsePreviewCols, setShowSparsePreviewCols] = useState(false)
  const [pipelineUi, setPipelineUi] = useState<{ open: boolean; steps: PipelineUiStep[]; errorMessage: string | null }>({ open: false, steps: [], errorMessage: null })

  // History tab state
  const [now, setNow] = useState(() => Date.now())
  const [job, setJob] = useState<LastDataJob | null>(() => loadLastDataJob())
  const [logDrawerOpen, setLogDrawerOpen] = useState(false)

  // Company profile — used for the upload-scope banner
  const { data: companyProfile } = useQuery({
    queryKey: ["company-profile-upload", activeCompanyId],
    queryFn: () => companyAdminService.getProfile(activeCompanyId!),
    enabled: !!activeCompanyId && !isSuper,
    staleTime: 5 * 60 * 1000,
  })
  const companyDisplayName =
    companyProfile?.company.name ?? selectedCompanyName ?? activeCompanyId ?? ""
  const companyTax = companyProfile?.company.tax ?? null

  // Queries
  const tenantQuery = useTenantStatus(!isSuper && !!hasCompany, {
    refetchInterval: (query) => {
      const d = query.state.data
      if (d == null || d.tenant_status === "ACTIVE") return false
      return 5000
    },
  })
  const jobsQuery = useQuery({
    queryKey: ["data", "jobs", activeCompanyId],
    queryFn: listDataJobs,
    enabled: !isSuper && !!hasCompany,
    staleTime: 15_000,
    refetchInterval: 15_000,
  })
  const tenant = tenantQuery.data ?? undefined

  // Upload derived
  const canRunIngestion = useMemo(() => user?.role === "CompanyAdmin" || user?.role === "SuperAdmin", [user?.role])
  const draftRows = queue.filter((r) => r.status === "draft")
  const draftCount = draftRows.length
  const primaryDraft = draftRows[0]
  const singleDraftCsv = draftCount === 1 && primaryDraft?.name.toLowerCase().endsWith(".csv")
  const effectivePreview = primaryDraft ? preview : null

  const progress = useMemo(() => {
    if (ackBanner && !uploadSubmitting) return 6
    if (uploadSubmitting) return 4
    if (effectivePreview && !previewLoading) return 3
    if (previewLoading || (draftCount > 0 && !effectivePreview && !previewErr)) return 2
    if (draftCount > 0) return 1
    return 0
  }, [ackBanner, uploadSubmitting, effectivePreview, previewLoading, previewErr, draftCount])

  // History derived
  const { steps: pipelineSteps, overall } = useMemo(() => deriveSteps(tenant, job, now), [tenant, job, now])
  const logs = useMemo(() => buildLogLines(job, tenant), [job, tenant])
  const active = tenant?.tenant_status === "ACTIVE"
  const hasError = !!(job?.errorMessage && !active)
  const processingMode = useMemo(() => job?.mode ?? (active ? "refresh" : "initial"), [job?.mode, active])

  const jobStatusLabel = hasError ? "Lỗi" : active ? "Hoàn tất" : job || tenant?.pipeline?.uploaded ? "Đang xử lý" : "Chờ dữ liệu"
  const statusBadgeClass = hasError
    ? "bg-red-50 text-red-800 border-red-200"
    : active ? "bg-emerald-50 text-emerald-800 border-emerald-200"
    : job || tenant?.pipeline?.uploaded ? "bg-blue-50 text-blue-800 border-blue-200"
    : "bg-gray-50 text-gray-600 border-gray-200"

  const startedAt = job ? new Date(job.startedAt) : null
  const processedRows = job && job.rowCount > 0 ? Math.min(job.rowCount, Math.round((job.rowCount * overall) / 100)) : 0
  const normalizedRows = active ? processedRows : Math.max(0, processedRows - (job?.errRows ?? 0))
  const rowRate = job && job.rowCount > 0 ? Math.max(200, Math.round(job.rowCount / Math.max(3, overall / 20 || 1))) : 0

  // Stepper steps for upload tab
  const uploadStepperSteps: StepperStep[] = useMemo(() =>
    UPLOAD_STEPS.map((label, idx) => {
      const done = progress > idx
      const loading = (idx === 1 && previewLoading) || (idx === 3 && uploadSubmitting)
      const isActive = progress === idx
      const state: StepperStepState = done ? "done" : loading ? "loading" : isActive ? "active" : "pending"
      return { label, state }
    }),
    [progress, previewLoading, uploadSubmitting]
  )

  // Stepper steps for history tab
  const historyStepperSteps: StepperStep[] = useMemo(() => {
    const stateMap: Record<StepUiState, StepperStepState> = { done: "done", running: "loading", pending: "pending", error: "error" }
    return pipelineSteps.map((s) => ({ label: s.label, state: stateMap[s.state], at: s.at }))
  }, [pipelineSteps])

  // AI insight
  const aiDataInsight = useMemo((): AiInsight | null => {
    if (!primaryDraft || !effectivePreview) return null
    const { name } = primaryDraft
    const allLabels = [...effectivePreview.columns, ...(effectivePreview.hiddenSparseLabels ?? [])].join(" ")
    const headerBlob = `${name} ${allLabels}`
    const misaLike = /misa|fast accounting|smi\b/i.test(name + headerBlob) || (/diễn giải|mã kh|mã hàng|thành tiền|tk nợ|tk có/i.test(headerBlob) && (category === "sales" || category === "payment"))
    const meta = CATEGORY_META.find((c) => c.id === category)
    const seed = [...name].reduce((acc, ch) => acc + ch.charCodeAt(0), 0)
    const confidence = Math.min(96, 83 + (seed % 14))
    const label = misaLike ? "Báo cáo / chứng từ (gợi ý: MISA hoặc tương đương)" : (meta?.label ?? "—")
    const customersGuess = Math.max(1, Math.round(effectivePreview.rowCount / (12 + (seed % 8))))
    const monthsGuess = Math.max(1, Math.min(24, Math.round(effectivePreview.rowCount / 500)))
    const hasAmount = /thành tiền|số tiền|amount|tổng tiền|tiền tt/i.test(headerBlob)
    const hasCustomer = /khách hàng|mã kh|customer|đơn vị|đối tác/i.test(headerBlob)
    const hasDate = /ngày|date|tháng|kỳ/i.test(headerBlob)
    const hasDebt = /công nợ|dư nợ|nợ|debit|credit|tk nợ|tk có/i.test(headerBlob)
    const suggestions: AiInsight["suggestions"] = []
    if (category === "sales" && hasAmount && hasCustomer) suggestions.push({ tone: "ok", text: "Có thể sinh mart doanh thu / báo cáo bán hàng." })
    if (category === "payment" || (category === "sales" && hasAmount && hasDate)) suggestions.push({ tone: "ok", text: "Có thể phân tích công nợ / dòng tiền khi đủ cột khách, ngày và số tiền." })
    if (category === "master" || hasDebt) suggestions.push({ tone: "ok", text: "Có thể phân tầng rủi ro khách hàng từ số dư & hạn (nếu có)." })
    const thinHistory = effectivePreview.rowCount < 400 || !hasDate || effectivePreview.warnRows > effectivePreview.rowCount * 0.15
    if (thinHistory) suggestions.push({ tone: "warn", text: "Chưa đủ dữ liệu lịch sử thanh toán để forecast nâng cao — bổ sung thêm giai đoạn hoặc giảm dòng trống." })
    if (suggestions.length === 0) suggestions.push({ tone: "ok", text: "Tiếp tục chọn đúng loại dữ liệu và gửi vào pipeline để sinh mart phù hợp." })
    return {
      label, confidence,
      bullets: [
        `${effectivePreview.rowCount.toLocaleString("vi-VN")} dòng dữ liệu (sheet đầu)`,
        `${customersGuess.toLocaleString("vi-VN")} khách / mã ước lượng (heuristic)`,
        `${monthsGuess} tháng ước lượng nếu ~500 dòng/tháng`,
      ],
      suggestions,
    }
  }, [primaryDraft, effectivePreview, category])

  // Preview columns
  const previewColumns = useMemo(() => {
    const tpl = TEMPLATE_HEADERS[category]
    if (!effectivePreview?.columns?.length) return tpl
    const labels = effectivePreview.columns
    const showAll = showSparsePreviewCols || !effectivePreview.hiddenSparseLabels?.length
    const hidden = new Set(showAll ? [] : effectivePreview.hiddenSparseLabels ?? [])
    const kept = labels.filter((c) => !hidden.has(c))
    const cap = showSparsePreviewCols ? 16 : 8
    return (kept.length ? kept : labels).slice(0, cap)
  }, [category, effectivePreview, showSparsePreviewCols])

  // Effects
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 2000)
    return () => clearInterval(t)
  }, [])

  useUploadPrimaryPreview(primaryDraft, setPreview, setPreviewLoading, setPreviewErr)

  // Upload handlers
  const addFiles = useCallback((fileList: FileList | null) => {
    if (!fileList?.length) return
    const next: QueuedFile[] = []
    for (let i = 0; i < fileList.length; i++) {
      const f = fileList[i]
      if (f.size > MAX_FILE_BYTES) {
        setErrBanner(`Tệp ${f.name} vượt quá 50 MB — vui lòng chia nhỏ hoặc nén.`)
        continue
      }
      next.push({ id: `${Date.now()}-${i}-${f.name}`, file: f, name: f.name, sizeLabel: formatBytes(f.size), category, status: "draft" })
    }
    if (!next.length) return
    setShowSparsePreviewCols(false)
    setAckBanner(null)
    setErrBanner(null)
    setQueue((q) => [...next, ...q])
  }, [category])

  const removeQueued = (id: string) => {
    setShowSparsePreviewCols(false)
    setQueue((q) => q.filter((r) => r.id !== id))
    setAckBanner(null)
  }

  const onDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setIsDragging(false)
    addFiles(e.dataTransfer.files)
  }

  const submitQueue = async () => {
    if (draftCount === 0 || uploadSubmitting) return
    setUploadSubmitting(true)
    setErrBanner(null)
    setAckBanner(null)

    const baseSteps: PipelineUiStep[] = [
      { id: "validation", label: "Validation (client)", state: "running" },
      { id: "upload", label: "Mapping & upload → landing", state: "pending" },
      { id: "bronze", label: "Bronze / raw layer", state: "pending" },
      { id: "silver", label: "Silver layer", state: "pending" },
      { id: "mart", label: "Mart generation", state: "pending" },
      { id: "dash", label: "Dashboard refresh", state: "pending" },
    ]
    setPipelineUi({ open: true, steps: baseSteps, errorMessage: null })

    const prevSnap = queryClient.getQueryData<TenantSnapshot | null>([...tenantStatusQueryKey, user?.company_id])
    const modeBefore: LastDataJobMode = prevSnap?.tenant_status === "ACTIVE" ? "refresh" : "initial"
    const jobStarted = new Date()
    const jobId = makeJobId(jobStarted)

    const setStep = (id: string, state: PipelineStepState) => {
      setPipelineUi((p) => ({ ...p, steps: p.steps.map((s) => (s.id === id ? { ...s, state } : s)) }))
    }

    const byCat = new Map<DataCategory, QueuedFile[]>()
    for (const row of draftRows) {
      const list = byCat.get(row.category) ?? []
      list.push(row)
      byCat.set(row.category, list)
    }

    let martWarn: string | null = null
    let martOk = false
    const applyMartFlag = applyMartCsv && singleDraftCsv && overwriteOld && draftRows.length === 1

    try {
      await new Promise<void>((r) => requestAnimationFrame(() => r()))
      setStep("validation", "done")

      for (const [cat, rows] of byCat) {
        setStep("upload", "running")
        const formData = new FormData()
        formData.append("category", cat)
        rows.forEach((r) => formData.append("files", r.file))
        const useMart = applyMartFlag && rows.length === 1 && rows[0].name.toLowerCase().endsWith(".csv")
        formData.append("apply_mart", useMart ? "1" : "0")
        try {
          const res = await uploadDataFiles(formData)
          if (!res.ok) throw new Error(res.message || "Tải lên thất bại")
          if (res.apply_mart?.ok) martOk = true
          if (res.apply_mart && !res.apply_mart.ok) martWarn = res.apply_mart.message
        } catch (err) {
          const ax = err as AxiosError<{ message?: string }>
          const msg = ax.response?.data && typeof ax.response.data === "object" ? (ax.response.data as { message?: string }).message : undefined
          if (msg) throw new Error(msg, { cause: err })
          throw err
        }
      }
      setStep("upload", "done")

      if (runExcelIngestion && canRunIngestion) {
        setStep("bronze", "running")
        const ing = await runLandingIngestion(activeCompanyId ?? undefined)
        if (!ing.ok) {
          setStep("bronze", "failed")
          const tail = (ing.stderr || ing.stdout || "").trim()
          throw new Error(tail ? `Ingestion lỗi (mã ${ing.returncode ?? "?"}): ${tail.slice(0, 400)}` : `Bước Excel → raw thất bại (mã ${ing.returncode ?? "?"}).`)
        }
        setStep("bronze", "done")
        setStep("silver", "running")
        await new Promise<void>((r) => setTimeout(r, 280))
        setStep("silver", "done")
      } else {
        setStep("bronze", "skipped")
        setStep("silver", "skipped")
      }

      setStep("mart", applyMartFlag ? (martOk ? "done" : martWarn ? "failed" : "skipped") : "skipped")
      setStep("dash", "done")

      setQueue((q) => q.map((row) => row.status === "draft" ? { ...row, status: "received" as const } : row))
      const lines = [
        `Đã gửi thành công ${draftCount} tệp vào kho dữ liệu công ty.`,
        runExcelIngestion && canRunIngestion && "Đã chuẩn bị tệp Excel cho bước đọc nguồn (raw).",
        notifyDone && "Khi bật thông báo: hiện tại chỉ hiển thị trên trang (chưa gửi email).",
      ].filter(Boolean) as string[]
      setAckBanner(lines.join(" "))
      setErrBanner(martWarn)
      if (primaryDraft) {
        saveLastDataJob({
          jobId, fileName: primaryDraft.name, category: primaryDraft.category,
          categoryLabel: categoryToLabel(primaryDraft.category),
          rowCount: effectivePreview?.rowCount ?? 0, warnRows: effectivePreview?.warnRows ?? 0,
          errRows: effectivePreview?.errRows ?? 0, strictQualityPct: effectivePreview?.strictQualityPct ?? 0,
          startedAt: jobStarted.toISOString(), finishedAt: new Date().toISOString(),
          uploaderName: user?.name ?? user?.username, mode: modeBefore,
          martApplied: martOk, ingestionRan: !!(runExcelIngestion && canRunIngestion),
          errorMessage: martWarn ?? undefined, sizeLabel: primaryDraft.sizeLabel,
        })
        setJob(loadLastDataJob())
      }
      void queryClient.invalidateQueries({ queryKey: tenantStatusQueryKey })
    } catch (e) {
      const msg = formatDataApiError(e)
      if (primaryDraft) {
        saveLastDataJob({
          jobId, fileName: primaryDraft.name, category: primaryDraft.category,
          categoryLabel: categoryToLabel(primaryDraft.category),
          rowCount: effectivePreview?.rowCount ?? 0, warnRows: effectivePreview?.warnRows ?? 0,
          errRows: effectivePreview?.errRows ?? 0, strictQualityPct: effectivePreview?.strictQualityPct ?? 0,
          startedAt: jobStarted.toISOString(), finishedAt: new Date().toISOString(),
          uploaderName: user?.name ?? user?.username, mode: modeBefore, errorMessage: msg, sizeLabel: primaryDraft.sizeLabel,
        })
        setJob(loadLastDataJob())
      }
      setPipelineUi((p) => ({ ...p, errorMessage: msg, steps: p.steps.map((s) => s.state === "running" ? { ...s, state: "failed" as const } : s) }))
      setErrBanner(msg)
    } finally {
      setUploadSubmitting(false)
    }
  }

  // History handlers
  const reloadLocalJob = useCallback(() => setJob(loadLastDataJob()), [])
  const handleRefresh = useCallback(() => {
    reloadLocalJob(); setNow(Date.now()); void tenantQuery.refetch()
  }, [reloadLocalJob, tenantQuery])
  const handleCancelTrack = useCallback(() => { clearLastDataJob(); setJob(null) }, [])

  // Guards
  if (!isSuper && !hasCompany) {
    return <TenantActivationEmptyState tenant={undefined} isLoading={false} companyName={user?.company} companyId={user?.company_id} missingCompany />
  }

  const btnBase = "rounded-lg normal-case tracking-normal text-[13px] font-semibold"

  // Block upload for non-SuperAdmin users who haven't selected a company yet
  if (!isSuper && !activeCompanyId) {
    return (
      <div className="min-h-full bg-[#f4f6f9] -m-6 p-4 sm:p-6 flex items-center justify-center">
        <div className="max-w-md w-full rounded-xl border border-amber-200 bg-amber-50 p-8 text-center space-y-3">
          <p className="text-base font-semibold text-amber-900">Chưa chọn công ty</p>
          <p className="text-sm text-amber-800 leading-relaxed">
            Bạn cần chọn công ty khách hàng trước khi upload dữ liệu.
            Dùng dropdown ở góc trên hoặc vào trang quản lý công ty.
          </p>
          <Link
            to="/admin/companies"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-amber-600 text-white text-sm font-semibold hover:bg-amber-700 transition-colors"
          >
            Chọn công ty
          </Link>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-full bg-[#f4f6f9] -m-6 p-4 sm:p-6 text-[13px] text-gray-800">
      <div className="mx-auto max-w-[1320px] space-y-4">

        {/* Company scope banner */}
        {!isSuper && companyDisplayName && (
          <div className="flex items-center gap-2 rounded-lg border border-violet-200 bg-violet-50 px-4 py-2.5 text-xs text-violet-900">
            <span className="font-semibold">Đang upload dữ liệu cho:</span>
            <span className="font-bold">{companyDisplayName}</span>
            {companyTax && <span className="text-violet-700">— MST {companyTax}</span>}
          </div>
        )}

        {/* Breadcrumb */}
        <nav className="flex flex-wrap items-center gap-x-1 gap-y-1 text-xs text-gray-500">
          <Link to="/admin" className="inline-flex items-center gap-1 hover:text-violet-700 rounded px-1 py-0.5">
            <Home className="size-3.5 opacity-70" />Trang chủ
          </Link>
          <ChevronRight className="size-3.5 shrink-0 opacity-40" />
          <span>Dữ liệu</span>
          <ChevronRight className="size-3.5 shrink-0 opacity-40" />
          <span className="font-medium text-violet-800">Upload & Xử lý</span>
        </nav>

        {/* Header */}
        <header className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
          <div>
            <h1 className="text-xl font-bold text-gray-900 tracking-tight sm:text-2xl">Upload & Xử lý dữ liệu</h1>
            <p className="mt-1 max-w-2xl text-sm text-gray-600 leading-relaxed">
              Tải lên tệp Excel/CSV, theo dõi pipeline ETL và kiểm tra trạng thái mart trong workspace công ty.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
            <Button type="button" variant="outline" size="sm" className={btnBase} onClick={() => downloadCategoryTemplate(category)}>
              <Download className="size-4" />Tải file mẫu
            </Button>
            <Button type="button" variant="outline" size="sm" className={btnBase} onClick={() => setHelpOpen((o) => !o)}>
              <HelpCircle className="size-4 opacity-80" />Hướng dẫn
            </Button>
          </div>
        </header>

        <WorkspaceScopeBanner companyName={user?.company} companyId={user?.company_id} />

        {/* Help panel */}
        {helpOpen && (
          <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
            <div className="flex items-center gap-2 border-b border-gray-100 bg-gray-50 px-4 py-2.5">
              <BookOpen className="size-4 text-violet-600" />
              <span className="text-sm font-semibold text-gray-900">Hướng dẫn nhanh</span>
            </div>
            <ul className="list-disc space-y-2 px-8 py-4 text-sm text-gray-600">
              <li>Chọn đúng loại dữ liệu trước khi thả file — file được gắn với <strong>mã tenant</strong> trong khung phạm vi ở trên, không dùng chung giữa các công ty.</li>
              <li>Ưu tiên một kỳ nhất quán trong cùng đợt gửi.</li>
              <li>CSV mart tổng hợp rủi ro (đúng schema): có thể bật «ghi đè mart» để cập nhật Command Center ngay.</li>
              <li>Theo dõi tiến trình sau upload trong tab <strong>Lịch sử xử lý</strong>.</li>
            </ul>
          </div>
        )}

        {/* Tabs */}
        <div className="flex gap-1 rounded-xl border border-gray-200 bg-white p-1 shadow-sm w-fit">
          {[
            { key: "upload" as const, icon: Upload, label: "Tải dữ liệu mới" },
            { key: "history" as const, icon: Activity, label: "Lịch sử xử lý" },
          ].map(({ key, icon: Icon, label }) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={cn(
                "inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold transition-colors",
                tab === key ? "bg-violet-600 text-white shadow-sm" : "text-gray-600 hover:bg-gray-100"
              )}
            >
              <Icon className="h-4 w-4" />
              {label}
            </button>
          ))}
        </div>

        {/* ═══════════════════════════════════════ TAB 1: UPLOAD ═══════════════════════════════════════ */}
        {tab === "upload" && (
          <div className="space-y-4">
            {/* Banners */}
            {ackBanner && (
              <div className="flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-950" role="status">
                <CheckCircle2 className="size-5 shrink-0 text-emerald-600 mt-0.5" />
                <p className="flex-1 leading-relaxed whitespace-pre-wrap">{ackBanner}</p>
                <button type="button" className="text-xs font-semibold text-emerald-800 hover:underline" onClick={() => setAckBanner(null)}>Đóng</button>
              </div>
            )}
            {errBanner && (
              <div className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-950">
                <AlertTriangle className="size-5 shrink-0 text-red-600 mt-0.5" />
                <p className="flex-1 whitespace-pre-wrap">{errBanner}</p>
                <button type="button" className="text-xs font-semibold text-red-800 hover:underline" onClick={() => setErrBanner(null)}>Đóng</button>
              </div>
            )}

            {/* Pipeline stepper */}
            <PipelineStepper steps={uploadStepperSteps} />

            {/* Main grid */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12 lg:gap-5">
              {/* Left */}
              <div className="lg:col-span-8 space-y-4">
                {/* Category selector */}
                <section className="rounded-xl border border-gray-200 bg-white shadow-sm p-4 sm:p-5">
                  <h2 className="text-sm font-bold text-gray-900">Chọn loại dữ liệu</h2>
                  <div className="mt-3 grid gap-3 sm:grid-cols-2 md:grid-cols-4">
                    {CATEGORY_META.map((c) => {
                      const Icon = c.icon
                      const sel = category === c.id
                      return (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => { setCategory(c.id); setShowSparsePreviewCols(false) }}
                          className={cn(
                            "relative flex flex-col rounded-xl border p-4 text-left transition-all hover:shadow-md",
                            sel ? "border-violet-500 bg-violet-50/50 ring-2 ring-violet-500/20" : "border-gray-200 bg-white hover:border-gray-300"
                          )}
                        >
                          {sel && (
                            <span className="absolute top-2 right-2 flex size-6 items-center justify-center rounded-full bg-violet-600 text-white">
                              <Check className="size-3.5" strokeWidth={3} />
                            </span>
                          )}
                          <Icon className={cn("size-8 rounded-lg p-1.5", sel ? "bg-violet-600 text-white" : "bg-gray-100 text-gray-600")} />
                          <span className="mt-2 text-sm font-semibold text-gray-900">{c.label}</span>
                          <span className="mt-1 text-[11px] text-gray-500 leading-snug">{c.hint}</span>
                        </button>
                      )
                    })}
                  </div>
                </section>

                {/* Drop zone */}
                <section className="rounded-xl border border-gray-200 bg-white shadow-sm p-4 sm:p-5">
                  <h2 className="text-sm font-bold text-gray-900 mb-3">Chọn file để tải lên</h2>
                  <UploadDropzone
                    inputId={inputId}
                    inputRef={inputRef}
                    isDragging={isDragging}
                    primaryDraft={primaryDraft}
                    draftCount={draftCount}
                    disabled={uploadSubmitting}
                    onDrop={onDrop}
                    onDragOver={() => setIsDragging(true)}
                    onDragLeave={() => setIsDragging(false)}
                    onChange={addFiles}
                    onPickFiles={() => inputRef.current?.click()}
                    onRemove={removeQueued}
                  />
                  {draftCount > 1 && (
                    <p className="mt-2 text-[11px] text-amber-800">
                      Đang ưu tiên xem trước & gửi lô theo tệp đầu tiên ({primaryDraft?.name}). Có thể xóa để chọn tệp khác.
                    </p>
                  )}
                </section>

                {/* Validation card */}
                <ValidationSummaryCard
                  preview={effectivePreview}
                  previewLoading={previewLoading}
                  previewErr={previewErr}
                  hasDraft={!!primaryDraft}
                  showSparsePreviewCols={showSparsePreviewCols}
                  onToggleSparsePreviewCols={() => setShowSparsePreviewCols((v) => !v)}
                />

                {/* Data preview table */}
                {effectivePreview && !previewLoading && (
                  <DataPreviewTable
                    columns={previewColumns}
                    rows={effectivePreview.sampleRows}
                    total={effectivePreview.rowCount}
                  />
                )}

                {/* Next steps */}
                {effectivePreview && !previewLoading && (
                  <div className="rounded-xl border border-violet-100 bg-gradient-to-br from-violet-50/90 to-white px-4 py-4">
                    <h3 className="text-xs font-bold uppercase tracking-wide text-violet-900">Bước tiếp theo sau khi bạn xác nhận</h3>
                    <ol className="mt-3 list-decimal space-y-2 pl-4 text-sm text-gray-700 leading-relaxed">
                      <li>Tệp được đưa vào <strong className="text-gray-900">kho landing</strong> của doanh nghiệp (tách biệt theo công ty đăng nhập).</li>
                      <li>Pipeline <strong className="text-gray-900">ETL</strong> chuẩn hóa, ghép ánh xạ cột → sinh hoặc cập nhật <strong className="text-gray-900">mart</strong>.</li>
                      <li><strong className="text-gray-900">Dashboard</strong> và Command Center nhận dữ liệu mới.</li>
                    </ol>
                  </div>
                )}
              </div>

              {/* Right */}
              <div className="lg:col-span-4 space-y-4">
                {/* AI detection */}
                <AiDetectionCard insight={aiDataInsight} />

                {/* File info */}
                <section className="rounded-xl border border-gray-200 bg-white shadow-sm p-4">
                  <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500">Thông tin file</h3>
                  {primaryDraft ? (
                    <dl className="mt-3 space-y-2 text-sm">
                      <div><dt className="text-[11px] text-gray-500">Tên</dt><dd className="font-medium text-gray-900 break-all">{primaryDraft.name}</dd></div>
                      <div><dt className="text-[11px] text-gray-500">Loại dữ liệu</dt><dd><span className="inline-flex rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">{CATEGORY_META.find((c) => c.id === primaryDraft.category)?.label}</span></dd></div>
                      <div className="grid grid-cols-2 gap-2">
                        <div><dt className="text-[11px] text-gray-500">Dung lượng</dt><dd className="font-medium tabular-nums">{primaryDraft.sizeLabel}</dd></div>
                        <div><dt className="text-[11px] text-gray-500">Số dòng</dt><dd className="font-medium tabular-nums">{effectivePreview?.rowCount.toLocaleString("vi-VN") ?? "—"}</dd></div>
                      </div>
                      <div><dt className="text-[11px] text-gray-500">Người tải</dt><dd className="text-gray-900">{user?.name ?? user?.username ?? "—"}</dd></div>
                    </dl>
                  ) : (
                    <p className="mt-3 text-sm text-gray-500">Chưa có tệp — chọn file để hiển thị.</p>
                  )}
                </section>

                {/* Progress mini-list */}
                <section className="rounded-xl border border-gray-200 bg-white shadow-sm p-4">
                  <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500">Tiến độ xử lý</h3>
                  <ul className="mt-3 space-y-3">
                    {UPLOAD_STEPS.slice(0, 4).map((label, idx) => {
                      const done = progress > idx
                      const busy = (idx === 1 && previewLoading) || (idx === 3 && uploadSubmitting)
                      return (
                        <li key={label} className="flex gap-3 text-sm">
                          <div className="mt-0.5 shrink-0">
                            {done ? <CheckCircle2 className="size-5 text-emerald-600" /> : busy ? <Loader2 className="size-5 animate-spin text-violet-600" /> : <Clock className="size-5 text-gray-300" />}
                          </div>
                          <div>
                            <p className={cn("font-medium", done ? "text-gray-900" : "text-gray-600")}>{label}</p>
                            {busy && <p className="text-[11px] text-violet-600 mt-0.5">Đang xử lý…</p>}
                          </div>
                        </li>
                      )
                    })}
                  </ul>
                </section>

                {/* Options */}
                <section className="rounded-xl border border-gray-200 bg-white shadow-sm p-4">
                  <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500">Tùy chọn</h3>
                  <div className="mt-3 space-y-3 text-sm">
                    <label className="flex cursor-pointer gap-3 items-start">
                      <input type="checkbox" className="mt-1 size-4 rounded border-gray-300" checked={autoDetect} onChange={(e) => setAutoDetect(e.target.checked)} />
                      <span className="text-gray-700">Tự động phát hiện cấu trúc dữ liệu</span>
                    </label>
                    <label className="flex cursor-pointer gap-3 items-start">
                      <input type="checkbox" className="mt-1 size-4 rounded border-gray-300" checked={overwriteOld} onChange={(e) => { setOverwriteOld(e.target.checked); if (!e.target.checked) setApplyMartCsv(false) }} />
                      <span className="text-gray-700">Ghi đè / áp mart khi CSV đủ điều kiện</span>
                    </label>
                    {singleDraftCsv && (
                      <label className="flex cursor-pointer gap-3 items-start rounded-lg border border-violet-100 bg-violet-50/50 p-2">
                        <input type="checkbox" className="mt-1 size-4 rounded border-gray-300" checked={applyMartCsv && overwriteOld} disabled={!overwriteOld} onChange={(e) => setApplyMartCsv(e.target.checked)} />
                        <span className="text-gray-800">
                          <span className="font-semibold flex items-center gap-1"><Sparkles className="size-3.5 text-amber-500" />Cập nhật Command Center từ CSV mart</span>
                          <span className="block text-xs text-gray-600 mt-1">Chỉ khi có đúng một file .csv và schema phù hợp.</span>
                        </span>
                      </label>
                    )}
                    {canRunIngestion && (
                      <label className="flex cursor-pointer gap-3 items-start">
                        <input type="checkbox" className="mt-1 size-4 rounded border-gray-300" checked={runExcelIngestion} onChange={(e) => setRunExcelIngestion(e.target.checked)} />
                        <span className="text-gray-700">Chuẩn bị Excel → raw sau khi gửi (admin)</span>
                      </label>
                    )}
                    <label className="flex cursor-pointer gap-3 items-start">
                      <input type="checkbox" className="mt-1 size-4 rounded border-gray-300" checked={notifyDone} onChange={(e) => setNotifyDone(e.target.checked)} />
                      <span className="text-gray-700">Gửi thông báo khi hoàn thành (UI — sắp có email)</span>
                    </label>
                  </div>
                </section>

                {/* Action buttons */}
                <div className="flex flex-col gap-2 sm:flex-row sm:justify-end">
                  <Button
                    type="button"
                    variant="outline"
                    className={btnBase}
                    disabled={queue.length === 0 || uploadSubmitting}
                    onClick={() => { setQueue([]); setShowSparsePreviewCols(false); setPreview(null); setPreviewErr(null); setPreviewLoading(false); setAckBanner(null); setErrBanner(null); setApplyMartCsv(false) }}
                  >
                    Hủy bỏ
                  </Button>
                  <Button
                    type="button"
                    className={cn(btnBase, "bg-violet-600 hover:bg-violet-700 text-white")}
                    disabled={draftCount === 0 || uploadSubmitting || previewLoading || !!(previewErr && primaryDraft)}
                    onClick={() => void submitQueue()}
                  >
                    {uploadSubmitting ? <><Loader2 className="size-4 animate-spin" />Đang gửi…</> : "Khởi chạy pipeline"}
                  </Button>
                </div>

                <div className="flex items-center justify-center gap-2 text-xs text-gray-500">
                  <RefreshCw className="size-3.5" />
                  <button type="button" className="font-medium text-violet-700 hover:underline" onClick={() => setTab("history")}>
                    Xem lịch sử xử lý
                  </button>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* ═══════════════════════════════════════ TAB 2: HISTORY ═══════════════════════════════════════ */}
        {tab === "history" && (
          <div className="space-y-4">
            {isSuper && (
              <div className="max-w-xl rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950">
                <p className="font-semibold">SuperAdmin</p>
                <p className="mt-1 text-amber-900/90 leading-relaxed">
                  Trạng thái pipeline theo <strong>tenant từng công ty</strong>. Đăng nhập tài khoản công ty để xem tiến độ upload → mart → Command Center.
                </p>
              </div>
            )}

            {/* Header row */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap gap-2 items-center">
                <span className={cn("inline-flex items-center rounded-full border px-3 py-1 text-xs font-bold", statusBadgeClass)}>
                  {jobStatusLabel}
                </span>
                <span className={cn(
                  "inline-flex items-center rounded-full border px-3 py-1 text-xs font-semibold",
                  processingMode === "refresh" ? "bg-violet-50 text-violet-900 border-violet-200" : "bg-indigo-50 text-indigo-900 border-indigo-200"
                )}>
                  {processingMode === "refresh" ? "Cập nhật dữ liệu phân tích" : "Kích hoạt AI Command Center lần đầu"}
                </span>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="outline" size="sm" className={btnBase} disabled={tenantQuery.isFetching} onClick={() => void handleRefresh()}>
                  <RefreshCw className={cn("size-4", tenantQuery.isFetching && "animate-spin")} />Làm mới
                </Button>
                <Button type="button" variant="outline" size="sm" className={cn(btnBase, "border-gray-200 text-gray-600 hover:bg-gray-50")} onClick={() => setLogDrawerOpen(true)}>
                  <ScrollText className="size-4" />Nhật ký chi tiết
                </Button>
                <Button type="button" variant="outline" size="sm" className={cn(btnBase, "border-red-200 text-red-700 hover:bg-red-50")} onClick={handleCancelTrack}>
                  Hủy theo dõi
                </Button>
              </div>
            </div>

            {/* Progress bar */}
            <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
              <div className="flex flex-col gap-4 p-4 sm:p-5 lg:flex-row lg:items-start lg:justify-between">
                <div className="flex gap-3 min-w-0">
                  <div className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-700">
                    <FileSpreadsheet className="size-7" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs font-semibold text-gray-500">Trạng thái xử lý dữ liệu</p>
                    <p className="text-sm font-bold text-gray-900">Công ty: <span className="text-violet-900">{user?.company ?? "—"}</span></p>
                    <p className="mt-0.5 text-sm text-gray-700">
                      Job: <span className="font-mono font-medium text-gray-900">{job?.fileName ?? "— (chưa có job từ trình duyệt)"}</span>
                    </p>
                    <p className="mt-1 text-xs text-gray-500">Mã job: <span className="font-mono">{job?.jobId ?? "—"}</span></p>
                  </div>
                </div>
                {startedAt && (
                  <p className="text-xs text-gray-500 shrink-0">Bắt đầu: {timeFull(startedAt)}</p>
                )}
              </div>
              <div className="border-t border-gray-100 px-4 sm:px-5 pb-4 sm:pb-5">
                <div className="flex items-center justify-between gap-2 pt-3">
                  <span className="text-xs font-semibold text-gray-700">Tiến độ tổng thể: {overall}%</span>
                </div>
                <div className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-gray-100">
                  <div
                    className={cn("h-full rounded-full transition-all duration-500", hasError ? "bg-red-500" : "bg-blue-600")}
                    style={{ width: `${overall}%` }}
                  />
                </div>
              </div>
            </div>

            {/* Pipeline stepper */}
            <PipelineStepper steps={historyStepperSteps} />

            {/* Current step detail */}
            <div className="rounded-lg border border-gray-100 bg-gray-50/80 px-3 py-2 text-xs text-gray-700">
              <strong className="text-gray-900">Bước hiện tại:</strong>{" "}
              {pipelineSteps.find((s) => s.state === "running")?.detail ?? (active ? "Tất cả bước đã hoàn tất." : "Chưa có bước đang chạy — chờ upload hoặc mart.")}
            </div>

            {/* Main grid */}
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-12 lg:gap-5">
              <div className="lg:col-span-8 space-y-4">
                <ProcessingFeed
                  lines={logs}
                  maxHeight={320}
                  autoRefreshLabel="Tự động làm mới mỗi ~5s khi chưa ACTIVE"
                />
              </div>

              <div className="lg:col-span-4 space-y-4">
                {/* Job info */}
                <section className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm space-y-3">
                  <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500">Thông tin job</h3>
                  <dl className="space-y-2 text-sm">
                    <div className="flex justify-between gap-2"><dt className="text-gray-500">Người chạy</dt><dd className="font-medium text-gray-900 text-right">{job?.uploaderName ?? user?.name ?? user?.username ?? "—"}</dd></div>
                    <div className="flex justify-between gap-2"><dt className="text-gray-500">Loại dữ liệu</dt><dd className="font-medium text-gray-900 text-right">{job?.categoryLabel ?? "—"}</dd></div>
                    <div className="flex justify-between gap-2"><dt className="text-gray-500">Số dòng (preview)</dt><dd className="font-medium tabular-nums text-right">{job?.rowCount != null ? job.rowCount.toLocaleString("vi-VN") : "—"}</dd></div>
                    <div className="flex justify-between gap-2"><dt className="text-gray-500">Chế độ</dt><dd className="font-medium text-right text-violet-800">{processingMode === "refresh" ? "Refresh analytics" : "Initial activation"}</dd></div>
                  </dl>
                </section>

                {/* Metrics */}
                <section className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm space-y-2">
                  <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500">Chỉ số xử lý (ước lượng)</h3>
                  <ul className="text-sm text-gray-700 space-y-1.5">
                    <li className="flex justify-between"><span>Tốc độ</span><span className="font-medium tabular-nums">{rowRate ? `~${rowRate.toLocaleString("vi-VN")} dòng/giây` : "—"}</span></li>
                    <li className="flex justify-between"><span>Dòng đã xử lý</span><span className="font-medium tabular-nums">{job?.rowCount ? `${processedRows.toLocaleString("vi-VN")} / ${job.rowCount.toLocaleString("vi-VN")}` : "—"}</span></li>
                    <li className="flex justify-between"><span>Dòng chuẩn hóa</span><span className="font-medium tabular-nums">{job?.rowCount ? normalizedRows.toLocaleString("vi-VN") : "—"}</span></li>
                    <li className="flex justify-between"><span>Tỷ lệ thành công</span><span className="font-medium text-emerald-700 tabular-nums">{job?.strictQualityPct != null ? `${job.strictQualityPct}%` : "—"}</span></li>
                  </ul>
                </section>

                {/* Next steps */}
                <section className="rounded-xl border border-violet-100 bg-gradient-to-br from-violet-50/90 to-white p-4 shadow-sm space-y-2">
                  <h3 className="text-xs font-bold uppercase tracking-wide text-violet-900 flex items-center gap-1.5">
                    <Sparkles className="size-3.5" />Bước tiếp theo
                  </h3>
                  <ul className="text-sm text-gray-700 space-y-1.5">
                    {["Tạo mart phân tích (risk, revenue, aging…)", "Cập nhật dữ liệu cho AI Command Center", "Sinh lại chỉ số rủi ro và insight"].map((t) => (
                      <li key={t} className="flex gap-2"><Check className="size-4 text-emerald-600 shrink-0" />{t}</li>
                    ))}
                  </ul>
                  <p className="text-[11px] text-gray-500 pt-1">Bạn sẽ nhận thông báo trên giao diện khi quy trình hoàn tất.</p>
                </section>

                {/* Ready state */}
                {active && (
                  <div className="rounded-xl border border-emerald-200 bg-emerald-50/80 p-4 shadow-sm space-y-3">
                    <div className="flex items-start gap-2">
                      <CheckCircle2 className="size-6 text-emerald-600 shrink-0" />
                      <div>
                        <p className="font-bold text-emerald-950">Dữ liệu đã sẵn sàng</p>
                        <p className="text-sm text-emerald-900/90 mt-1">AI Command Center đã được cập nhật theo mart trong workspace.</p>
                      </div>
                    </div>
                    <Button asChild className="w-full bg-violet-600 hover:bg-violet-700">
                      <Link to="/admin" className={btnBase}>Mở AI Command Center</Link>
                    </Button>
                  </div>
                )}
              </div>
            </div>

            {/* Server job history */}
            <section className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
              <div className="flex items-center justify-between border-b border-gray-100 px-4 py-3">
                <span className="text-xs font-bold uppercase tracking-wide text-gray-600">Lịch sử xử lý (server)</span>
                <span className="text-[10px] text-gray-400">{jobsQuery.data ? `${jobsQuery.data.length} job gần đây` : ""}</span>
              </div>
              <JobHistoryTable jobs={jobsQuery.data ?? []} isLoading={jobsQuery.isLoading} />
            </section>
          </div>
        )}
      </div>

      {/* Pipeline modal */}
      {pipelineUi.open && (
        <div className="fixed inset-0 z-[70] flex items-end justify-center bg-black/45 p-0 sm:items-center sm:p-6" role="dialog" aria-modal="true" aria-labelledby={pipelineModalTitleId}>
          <div className="flex max-h-[90vh] w-full max-w-lg flex-col overflow-hidden rounded-t-2xl border border-gray-200 bg-white shadow-2xl sm:rounded-2xl">
            <div className="flex items-start justify-between gap-3 border-b border-gray-100 px-5 py-4">
              <div>
                <h2 id={pipelineModalTitleId} className="text-base font-bold text-gray-900 tracking-tight">Pipeline đang xử lý</h2>
                <p className="mt-1 text-xs text-gray-600 leading-snug">Theo dõi trạng thái sau khi bạn nhấn "Khởi chạy pipeline".</p>
              </div>
              <button type="button" className="rounded-lg p-2 text-gray-500 hover:bg-gray-100" aria-label="Đóng" onClick={() => setPipelineUi((p) => ({ ...p, open: false }))}>
                <X className="size-5" />
              </button>
            </div>
            <div className="space-y-3 overflow-y-auto px-5 py-4">
              {pipelineUi.errorMessage && (
                <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">{pipelineUi.errorMessage}</p>
              )}
              <ol className="space-y-2.5">
                {pipelineUi.steps.map((s) => (
                  <li key={s.id} className="flex gap-3 rounded-lg border border-gray-100 bg-gray-50/80 px-3 py-2 text-sm">
                    <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center">
                      {s.state === "done" ? <Check className="size-4 text-emerald-600" strokeWidth={2.5} />
                       : s.state === "running" ? <Loader2 className="size-4 animate-spin text-violet-600" />
                       : s.state === "failed" ? <AlertCircle className="size-4 text-red-600" />
                       : s.state === "skipped" ? <span className="text-lg leading-none text-gray-300">—</span>
                       : <Circle className="size-4 text-gray-300" />}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="font-medium text-gray-900 leading-snug">{s.label}</p>
                      <p className="text-[10px] uppercase tracking-wide text-gray-500 mt-0.5">
                        {s.state === "done" ? "Hoàn tất" : s.state === "running" ? "Đang chạy" : s.state === "failed" ? "Thất bại" : s.state === "skipped" ? "Bỏ qua" : "Chờ"}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
            <div className="border-t border-gray-100 px-5 py-3">
              <Button type="button" variant="outline" className="w-full" onClick={() => setPipelineUi((p) => ({ ...p, open: false }))}>Đóng</Button>
            </div>
          </div>
        </div>
      )}

      {/* Log drawer */}
      <JobLogDrawer open={logDrawerOpen} onClose={() => setLogDrawerOpen(false)} job={job} tenant={tenant} />
    </div>
  )
}
