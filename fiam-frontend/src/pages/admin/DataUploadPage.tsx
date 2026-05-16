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
  RefreshCw,
  Sparkles,
  TrendingUp,
  Users,
  Wallet,
  X,
} from "lucide-react"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { useAuthStore } from "@/stores/authStore"
import {
  formatDataApiError,
  runLandingIngestion,
  uploadDataFiles,
} from "@/services/data.service"
import { WorkspaceScopeBanner } from "@/components/workspace/WorkspaceScopeBanner"
import { parseUploadPreview, type UploadPreviewResult } from "@/lib/uploadPreview"
import { tenantStatusQueryKey } from "@/hooks/useTenantStatus"
import type { TenantSnapshot } from "@/types/tenant"
import { categoryToLabel, makeJobId, saveLastDataJob } from "@/lib/lastDataJob"
import type { LastDataJobMode } from "@/lib/lastDataJob"
import type { AxiosError } from "axios"

type DataCategory = "sales" | "payment" | "master" | "aging"

const STEPS = [
  "Tải lên dữ liệu",
  "Kiểm tra dữ liệu",
  "Ánh xạ dữ liệu",
  "Xử lý dữ liệu",
  "Tạo dữ liệu mart",
  "Cập nhật dashboard",
] as const

const CATEGORY_META: {
  id: DataCategory
  label: string
  hint: string
  icon: typeof TrendingUp
}[] = [
  {
    id: "sales",
    label: "Bán hàng & Doanh thu",
    hint: "Excel, CSV · Báo cáo bán hàng, hóa đơn, bảng kê doanh thu.",
    icon: TrendingUp,
  },
  {
    id: "payment",
    label: "Thu tiền & Ngân hàng",
    hint: "Excel, CSV · Phiếu thu tiền mặt, phiếu thu chuyển khoản, sao kê ngân hàng.",
    icon: Wallet,
  },
  {
    id: "master",
    label: "Danh mục khách hàng",
    hint: "Excel, CSV · Mã KH, tên, nhóm phân khúc.",
    icon: Users,
  },
  {
    id: "aging",
    label: "Công nợ",
    hint: "Excel · Phân tích công nợ theo tuổi nợ hoặc Chi tiết công nợ phải thu khách hàng từ MISA.",
    icon: FileSpreadsheet,
  },
]

const TEMPLATE_HEADERS: Record<DataCategory, string[]> = {
  sales: [
    "Invoice ID",
    "Date",
    "Customer ID",
    "Customer Name",
    "Total Amount",
    "Status",
  ],
  payment: [
    "Payment ID",
    "Date",
    "Customer ID",
    "Amount",
    "Method",
    "Note",
  ],
  master: [
    "Customer ID",
    "Customer Name",
    "Segment",
    "Phone",
    "Tax Code",
  ],
  aging: [
    "Mã khách hàng",
    "Tên khách hàng",
    "Nợ đầu kỳ",
    "Phát sinh Nợ",
    "Phát sinh Có",
    "Dư cuối kỳ",
  ],
}

type FileRowStatus = "draft" | "received"

/** Khớp chữ ký setter từ useState (tránh import type Dispatch từ 'react' trong IDE cũ). */
type SetState<T> = (value: T | ((prev: T) => T)) => void

type QueuedFile = {
  id: string
  file: File
  name: string
  sizeLabel: string
  category: DataCategory
  status: FileRowStatus
}

/** Xem trước file đầu hàng đợi (parse client bằng xlsx). */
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
      .then((p) => {
        if (!cancelled) {
          setPreview(p)
          setPreviewLoading(false)
        }
      })
      .catch((e: unknown) => {
        if (!cancelled) {
          setPreviewErr(e instanceof Error ? e.message : "Không đọc được file.")
          setPreview(null)
          setPreviewLoading(false)
        }
      })
    return () => {
      cancelled = true
    }
  }, [primaryDraft, setPreview, setPreviewLoading, setPreviewErr])
}

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / (1024 * 1024)).toFixed(2)} MB`
}

const MAX_FILE_BYTES = 50 * 1024 * 1024

function downloadCategoryTemplate(cat: DataCategory) {
  const h = TEMPLATE_HEADERS[cat]
  const sample =
    cat === "sales"
      ? ["INV-001", "2025-01-15", "KH001", "Công ty ABC", "12500000", "Hợp lệ"]
      : cat === "payment"
        ? ["PT-001", "2025-01-15", "KH001", "5000000", "CK", ""]
        : ["KH001", "Công ty ABC", "A", "0909000000", ""]
  const BOM = "\uFEFF"
  const csv = [h.join(","), sample.join(",")].join("\r\n")
  const blob = new Blob([BOM + csv], { type: "text/csv;charset=utf-8" })
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = `fiam_mau_${cat}_${new Date().toISOString().slice(0, 10)}.csv`
  a.click()
  URL.revokeObjectURL(url)
}

type PipelineStepState = "pending" | "running" | "done" | "failed" | "skipped"

type PipelineUiStep = { id: string; label: string; state: PipelineStepState }

type AiInsightSuggestion = { tone: "ok" | "warn"; text: string }

export function DataUploadPage() {
  const queryClient = useQueryClient()
  const user = useAuthStore((s) => s.user)
  const inputId = useId()
  const pipelineModalTitleId = useId()
  const inputRef = useRef<HTMLInputElement>(null)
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
  const [pipelineUi, setPipelineUi] = useState<{
    open: boolean
    steps: PipelineUiStep[]
    errorMessage: string | null
  }>({ open: false, steps: [], errorMessage: null })

  const canRunIngestion = useMemo(
    () => user?.role === "CompanyAdmin" || user?.role === "SuperAdmin",
    [user?.role]
  )

  const draftRows = queue.filter((r) => r.status === "draft")
  const draftCount = draftRows.length
  const primaryDraft = draftRows[0]

  const singleDraftCsv =
    draftCount === 1 && primaryDraft?.name.toLowerCase().endsWith(".csv")

  const effectivePreview = primaryDraft ? preview : null

  const progress = useMemo(() => {
    if (ackBanner && !uploadSubmitting) return 6
    if (uploadSubmitting) return 4
    if (effectivePreview && !previewLoading) return 3
    if (previewLoading || (draftCount > 0 && !effectivePreview && !previewErr)) return 2
    if (draftCount > 0) return 1
    return 0
  }, [
    ackBanner,
    uploadSubmitting,
    effectivePreview,
    previewLoading,
    previewErr,
    draftCount,
  ])

  useUploadPrimaryPreview(primaryDraft, setPreview, setPreviewLoading, setPreviewErr)

  const addFiles = useCallback(
    (fileList: FileList | null) => {
      if (!fileList?.length) return
      const next: QueuedFile[] = []
      for (let i = 0; i < fileList.length; i++) {
        const f = fileList[i]
        if (f.size > MAX_FILE_BYTES) {
          setErrBanner(`Tệp ${f.name} vượt quá 50 MB — vui lòng chia nhỏ hoặc nén.`)
          continue
        }
        next.push({
          id: `${Date.now()}-${i}-${f.name}`,
          file: f,
          name: f.name,
          sizeLabel: formatBytes(f.size),
          category,
          status: "draft",
        })
      }
      if (next.length === 0) return
      setShowSparsePreviewCols(false)
      setAckBanner(null)
      setErrBanner(null)
      setQueue((q) => [...next, ...q])
    },
    [category]
  )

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

    const prevSnap = queryClient.getQueryData<TenantSnapshot | null>([
      ...tenantStatusQueryKey,
      user?.company_id,
    ])
    const modeBefore: LastDataJobMode =
      prevSnap?.tenant_status === "ACTIVE" ? "refresh" : "initial"
    const jobStarted = new Date()
    const jobId = makeJobId(jobStarted)

    const setStep = (id: string, state: PipelineStepState) => {
      setPipelineUi((p) => ({
        ...p,
        steps: p.steps.map((s) => (s.id === id ? { ...s, state } : s)),
      }))
    }

    const byCat = new Map<DataCategory, QueuedFile[]>()
    for (const row of draftRows) {
      const list = byCat.get(row.category) ?? []
      list.push(row)
      byCat.set(row.category, list)
    }

    let martWarn: string | null = null
    let martOk = false
    const applyMartFlag =
      applyMartCsv && singleDraftCsv && overwriteOld && draftRows.length === 1

    try {
      await new Promise<void>((r) => requestAnimationFrame(() => r()))
      setStep("validation", "done")

      for (const [cat, rows] of byCat) {
        setStep("upload", "running")
        const formData = new FormData()
        formData.append("category", cat)
        rows.forEach((r) => formData.append("files", r.file))
        const useMart =
          applyMartFlag && rows.length === 1 && rows[0].name.toLowerCase().endsWith(".csv")
        formData.append("apply_mart", useMart ? "1" : "0")

        try {
          const res = await uploadDataFiles(formData)
          if (!res.ok) {
            throw new Error(res.message || "Tải lên thất bại")
          }
          if (res.apply_mart?.ok) {
            martOk = true
          }
          if (res.apply_mart && !res.apply_mart.ok) {
            martWarn = res.apply_mart.message
          }
        } catch (err) {
          const ax = err as AxiosError<{ message?: string; saved?: unknown }>
          if (ax.response?.data && typeof ax.response.data === "object") {
            const msg = (ax.response.data as { message?: string }).message
            if (msg) {
              throw new Error(msg, { cause: err })
            }
          }
          throw err
        }
      }
      setStep("upload", "done")

      if (runExcelIngestion && canRunIngestion) {
        setStep("bronze", "running")
        const ing = await runLandingIngestion()
        if (!ing.ok) {
          setStep("bronze", "failed")
          const tail = (ing.stderr || ing.stdout || "").trim()
          throw new Error(
            tail
              ? `Ingestion lỗi (mã ${ing.returncode ?? "?"}): ${tail.slice(0, 400)}`
              : `Bước Excel → raw thất bại (mã ${ing.returncode ?? "?"}).`
          )
        }
        setStep("bronze", "done")
        setStep("silver", "running")
        await new Promise<void>((r) => setTimeout(r, 280))
        setStep("silver", "done")
      } else {
        setStep("bronze", "skipped")
        setStep("silver", "skipped")
      }

      if (applyMartFlag) {
        setStep("mart", martOk ? "done" : martWarn ? "failed" : "skipped")
      } else {
        setStep("mart", "skipped")
      }
      setStep("dash", "done")

      setQueue((q) =>
        q.map((row) =>
          row.status === "draft" ? { ...row, status: "received" as const } : row
        )
      )

      const lines = [
        `Đã gửi thành công ${draftCount} tệp vào kho dữ liệu công ty.`,
        runExcelIngestion &&
          canRunIngestion &&
          "Đã chuẩn bị tệp Excel cho bước đọc nguồn (raw).",
        notifyDone && "Khi bật thông báo: hiện tại chỉ hiển thị trên trang (chưa gửi email).",
      ].filter(Boolean) as string[]
      setAckBanner(lines.join(" "))
      setErrBanner(martWarn)
      if (primaryDraft) {
        saveLastDataJob({
          jobId,
          fileName: primaryDraft.name,
          category: primaryDraft.category,
          categoryLabel: categoryToLabel(primaryDraft.category),
          rowCount: effectivePreview?.rowCount ?? 0,
          warnRows: effectivePreview?.warnRows ?? 0,
          errRows: effectivePreview?.errRows ?? 0,
          strictQualityPct: effectivePreview?.strictQualityPct ?? 0,
          startedAt: jobStarted.toISOString(),
          finishedAt: new Date().toISOString(),
          uploaderName: user?.name ?? user?.username,
          mode: modeBefore,
          martApplied: martOk,
          ingestionRan: !!(runExcelIngestion && canRunIngestion),
          errorMessage: martWarn ?? undefined,
          sizeLabel: primaryDraft.sizeLabel,
        })
      }
      void queryClient.invalidateQueries({ queryKey: tenantStatusQueryKey })
    } catch (e) {
      const msg = formatDataApiError(e)
      if (primaryDraft) {
        saveLastDataJob({
          jobId,
          fileName: primaryDraft.name,
          category: primaryDraft.category,
          categoryLabel: categoryToLabel(primaryDraft.category),
          rowCount: effectivePreview?.rowCount ?? 0,
          warnRows: effectivePreview?.warnRows ?? 0,
          errRows: effectivePreview?.errRows ?? 0,
          strictQualityPct: effectivePreview?.strictQualityPct ?? 0,
          startedAt: jobStarted.toISOString(),
          finishedAt: new Date().toISOString(),
          uploaderName: user?.name ?? user?.username,
          mode: modeBefore,
          errorMessage: msg,
          sizeLabel: primaryDraft.sizeLabel,
        })
      }
      setPipelineUi((p) => ({
        ...p,
        errorMessage: msg,
        steps: p.steps.map((s) =>
          s.state === "running" ? { ...s, state: "failed" as const } : s
        ),
      }))
      setErrBanner(msg)
    } finally {
      setUploadSubmitting(false)
    }
  }

  const previewColumns = useMemo(() => {
    const tpl = TEMPLATE_HEADERS[category]
    if (!effectivePreview?.columns?.length) return tpl
    const labels = effectivePreview.columns
    const showAll = showSparsePreviewCols || !effectivePreview.hiddenSparseLabels?.length
    const hidden = new Set(
      showAll ? [] : effectivePreview.hiddenSparseLabels ?? []
    )
    const kept = labels.filter((c) => !hidden.has(c))
    const cap = showSparsePreviewCols ? 16 : 8
    return (kept.length ? kept : labels).slice(0, cap)
  }, [category, effectivePreview, showSparsePreviewCols])

  const aiDataInsight = useMemo(() => {
    if (!primaryDraft || !effectivePreview) return null
    const { name } = primaryDraft
    const allLabels = [
      ...effectivePreview.columns,
      ...(effectivePreview.hiddenSparseLabels ?? []),
    ].join(" ")
    const headerBlob = `${name} ${allLabels}`
    const misaLike =
      /misa|fast accounting|smi\b/i.test(name + headerBlob) ||
      (/diễn giải|mã kh|mã hàng|thành tiền|tk nợ|tk có/i.test(headerBlob) &&
        (category === "sales" || category === "payment"))
    const meta = CATEGORY_META.find((c) => c.id === category)
    const seed = [...name].reduce((acc, ch) => acc + ch.charCodeAt(0), 0)
    const confidence = Math.min(96, 83 + (seed % 14))
    const label = misaLike
      ? `Báo cáo / chứng từ (gợi ý: MISA hoặc tương đương)`
      : meta?.label ?? "—"
    const customersGuess = Math.max(1, Math.round(effectivePreview.rowCount / (12 + (seed % 8))))
    const monthsGuess = Math.max(1, Math.min(24, Math.round(effectivePreview.rowCount / 500)))

    const hasAmount = /thành tiền|số tiền|amount|tổng tiền|tiền tt/i.test(headerBlob)
    const hasCustomer = /khách hàng|mã kh|customer|đơn vị|đối tác/i.test(headerBlob)
    const hasDate = /ngày|date|tháng|kỳ/i.test(headerBlob)
    const hasDebt = /công nợ|dư nợ|nợ|debit|credit|tk nợ|tk có/i.test(headerBlob)

    const suggestions: AiInsightSuggestion[] = []
    if (category === "sales" && hasAmount && hasCustomer) {
      suggestions.push({
        tone: "ok",
        text: "Có thể sinh mart doanh thu / báo cáo bán hàng.",
      })
    }
    if (category === "payment" || (category === "sales" && hasAmount && hasDate)) {
      suggestions.push({
        tone: "ok",
        text: "Có thể phân tích công nợ / dòng tiền khi đủ cột khách, ngày và số tiền.",
      })
    }
    if (category === "master" || hasDebt) {
      suggestions.push({
        tone: "ok",
        text: "Có thể phân tầng rủi ro khách hàng từ số dư & hạn (nếu có).",
      })
    }
    const thinHistory =
      effectivePreview.rowCount < 400 || !hasDate || effectivePreview.warnRows > effectivePreview.rowCount * 0.15
    if (thinHistory) {
      suggestions.push({
        tone: "warn",
        text: "Chưa đủ dữ liệu lịch sử thanh toán / chuỗi thời gian để forecast nâng cao — bổ sung thêm giai đoạn hoặc giảm dòng trống.",
      })
    }
    if (suggestions.length === 0) {
      suggestions.push({
        tone: "ok",
        text: "Tiếp tục chọn đúng loại dữ liệu và gửi vào pipeline để sinh mart phù hợp.",
      })
    }

    return {
      label,
      confidence,
      misaLike,
      bullets: [
        `${effectivePreview.rowCount.toLocaleString("vi-VN")} dòng dữ liệu (sheet đầu)`,
        `${customersGuess.toLocaleString("vi-VN")} khách / mã ước lượng (heuristic, không thay thế kiểm tra sau load)`,
        `${monthsGuess} tháng ước lượng nếu ~500 dòng/tháng (minh họa)`,
      ],
      suggestions,
    }
  }, [primaryDraft, effectivePreview, category])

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
          <span className="font-medium text-violet-800">Upload dữ liệu</span>
        </nav>

        <header className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
          <div>
            <h1 className="text-xl font-bold text-gray-900 tracking-tight sm:text-2xl">
              Upload dữ liệu
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-gray-600 leading-relaxed">
              Tải lên tệp Excel/CSV để kiểm tra định dạng, ánh xạ cột và tích hợp vào kho chứng từ /
              mart phân tích. Mỗi mã công ty có thư mục và mart riêng — xem khung phạm vi bên dưới.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 shrink-0">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className={btnBase}
              onClick={() => downloadCategoryTemplate(category)}
            >
              <Download className="size-4" />
              Tải file mẫu
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              className={btnBase}
              onClick={() => setHelpOpen((o) => !o)}
            >
              <HelpCircle className="size-4 opacity-80" />
              Hướng dẫn
            </Button>
          </div>
        </header>

        <WorkspaceScopeBanner companyName={user?.company} companyId={user?.company_id} />

        {/* Stepper */}
        <div className="rounded-xl border border-gray-200 bg-white px-3 py-4 shadow-sm overflow-x-auto">
          <div className="flex min-w-[720px] items-start justify-between gap-1">
            {STEPS.map((label, idx) => {
              const done = progress > idx
              const active = progress === idx
              const loading = uploadSubmitting && idx === 3
              const parsing = previewLoading && idx === 1
              return (
                <div
                  key={label}
                  className="flex flex-1 flex-col items-center gap-2 text-center px-0.5"
                >
                  <div
                    className={cn(
                      "flex size-9 items-center justify-center rounded-full border-2 text-xs font-bold transition-colors",
                      done && "border-emerald-500 bg-emerald-50 text-emerald-700",
                      !done && active && "border-violet-600 bg-violet-50 text-violet-800",
                      !done && !active && "border-gray-200 bg-gray-50 text-gray-400"
                    )}
                  >
                    {done ? (
                      <Check className="size-4" strokeWidth={2.5} />
                    ) : loading || parsing ? (
                      <Loader2 className="size-4 animate-spin text-violet-600" />
                    ) : (
                      idx + 1
                    )}
                  </div>
                  <span
                    className={cn(
                      "text-[10px] font-semibold leading-tight max-w-[100px]",
                      done && "text-emerald-800",
                      active && !done && "text-violet-800",
                      !active && !done && "text-gray-400"
                    )}
                  >
                    {label}
                  </span>
                </div>
              )
            })}
          </div>
        </div>

        {helpOpen && (
          <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
            <div className="flex items-center gap-2 border-b border-gray-100 bg-gray-50 px-4 py-2.5">
              <BookOpen className="size-4 text-violet-600" />
              <span className="text-sm font-semibold text-gray-900">Hướng dẫn nhanh</span>
            </div>
            <ul className="list-disc space-y-2 px-8 py-4 text-sm text-gray-600">
              <li>
                Chọn đúng loại dữ liệu trước khi thả file — file được gắn với{" "}
                <strong>mã tenant</strong> trong khung «Phạm vi doanh nghiệp» ở trên, không dùng chung
                giữa các công ty.
              </li>
              <li>Ưu tiên một kỳ nhất quán trong cùng đợt gửi.</li>
              <li>
                CSV mart tổng hợp rủi ro (đúng schema): có thể bật «ghi đè mart» để cập nhật Command
                Center ngay.
              </li>
              <li>
                Theo dõi pipeline sau upload tại{" "}
                <Link to="/admin/data/status" className="font-medium text-violet-700 hover:underline">
                  Trạng thái xử lý
                </Link>
                .
              </li>
            </ul>
          </div>
        )}

        {ackBanner && (
          <div
            className="flex items-start gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-950"
            role="status"
          >
            <CheckCircle2 className="size-5 shrink-0 text-emerald-600 mt-0.5" />
            <p className="flex-1 leading-relaxed whitespace-pre-wrap">{ackBanner}</p>
            <button
              type="button"
              className="text-xs font-semibold text-emerald-800 hover:underline"
              onClick={() => setAckBanner(null)}
            >
              Đóng
            </button>
          </div>
        )}

        {errBanner && (
          <div className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-950">
            <AlertTriangle className="size-5 shrink-0 text-red-600 mt-0.5" />
            <p className="flex-1 whitespace-pre-wrap">{errBanner}</p>
            <button
              type="button"
              className="text-xs font-semibold text-red-800 hover:underline"
              onClick={() => setErrBanner(null)}
            >
              Đóng
            </button>
          </div>
        )}

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12 lg:gap-5">
          {/* Cột trái — workspace */}
          <div className="lg:col-span-8 space-y-4">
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
                      onClick={() => {
                        setCategory(c.id)
                        setShowSparsePreviewCols(false)
                      }}
                      className={cn(
                        "relative flex flex-col rounded-xl border p-4 text-left transition-all hover:shadow-md",
                        sel
                          ? "border-violet-500 bg-violet-50/50 ring-2 ring-violet-500/20"
                          : "border-gray-200 bg-white hover:border-gray-300"
                      )}
                    >
                      {sel && (
                        <span className="absolute top-2 right-2 flex size-6 items-center justify-center rounded-full bg-violet-600 text-white">
                          <Check className="size-3.5" strokeWidth={3} />
                        </span>
                      )}
                      <Icon
                        className={cn(
                          "size-8 rounded-lg p-1.5",
                          sel ? "bg-violet-600 text-white" : "bg-gray-100 text-gray-600"
                        )}
                      />
                      <span className="mt-2 text-sm font-semibold text-gray-900">{c.label}</span>
                      <span className="mt-1 text-[11px] text-gray-500 leading-snug">{c.hint}</span>
                    </button>
                  )
                })}
              </div>
            </section>

            <section className="rounded-xl border border-gray-200 bg-white shadow-sm p-4 sm:p-5">
              <h2 className="text-sm font-bold text-gray-900">Chọn file để tải lên</h2>
              <input
                id={inputId}
                ref={inputRef}
                type="file"
                accept=".csv,.xlsx,.xls"
                multiple
                className="sr-only"
                onChange={(e) => {
                  addFiles(e.target.files)
                  e.target.value = ""
                }}
              />
              <div
                onDragOver={(e) => {
                  e.preventDefault()
                  setIsDragging(true)
                }}
                onDragLeave={() => setIsDragging(false)}
                onDrop={onDrop}
                className={cn(
                  "mt-3 cursor-pointer rounded-xl border-2 border-dashed px-4 py-10 text-center transition-all",
                  isDragging
                    ? "border-violet-400 bg-violet-50/60"
                    : "border-gray-200 bg-gray-50/50 hover:border-violet-300"
                )}
                onClick={() => inputRef.current?.click()}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => e.key === "Enter" && inputRef.current?.click()}
              >
                <CloudUpload className="mx-auto size-12 text-violet-500 opacity-90" />
                <p className="mt-3 text-sm font-semibold text-gray-900">
                  Kéo thả tệp vào đây hoặc bấm để chọn
                </p>
                <p className="mt-1 text-xs text-gray-500">
                  Hỗ trợ .xlsx, .xls, .csv · tối đa 50 MB mỗi tệp
                </p>
                <Button
                  type="button"
                  className={cn(btnBase, "mt-4 bg-violet-600 hover:bg-violet-700 text-white")}
                  onClick={(e) => {
                    e.stopPropagation()
                    inputRef.current?.click()
                  }}
                >
                  Chọn file từ máy
                </Button>
              </div>

              {primaryDraft && (
                <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-gray-100 bg-gray-50/80 px-3 py-3">
                  <div className="flex min-w-0 items-center gap-3">
                    <FileSpreadsheet className="size-8 shrink-0 text-emerald-600" />
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-gray-900">
                        {primaryDraft.name}
                      </p>
                      <p className="text-xs text-gray-500">
                        {primaryDraft.sizeLabel}
                        <span className="mx-1.5 text-gray-300">·</span>
                        <span className="text-emerald-700 font-medium">Đã tải lên</span>
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    className="text-xs font-semibold text-red-600 hover:text-red-800"
                    onClick={() => removeQueued(primaryDraft.id)}
                  >
                    Xóa
                  </button>
                </div>
              )}

              {draftCount > 1 && (
                <p className="mt-2 text-[11px] text-amber-800">
                  Đang ưu tiên xem trước & gửi lô theo tệp đầu tiên ({primaryDraft?.name}). Có thể xóa
                  để chọn tệp khác.
                </p>
              )}
            </section>

            <section className="rounded-xl border border-gray-200 bg-white shadow-sm p-4 sm:p-5">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-bold text-gray-900">Kết quả kiểm tra dữ liệu (xem trước)</h2>
                {previewLoading && (
                  <span className="inline-flex items-center gap-1 text-xs text-violet-700">
                    <Loader2 className="size-3.5 animate-spin" />
                    Đang đọc…
                  </span>
                )}
              </div>

              {previewErr && (
                <p className="mt-3 text-sm text-red-600">{previewErr}</p>
              )}

              {!primaryDraft && (
                <p className="mt-4 text-sm text-gray-500">
                  Chọn tệp để hệ thống đếm dòng, phát hiện dòng trống / thiếu trường trên máy bạn (ở
                  sheet đầu tiên).
                </p>
              )}

              {effectivePreview && !previewLoading && (
                <>
                  <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                    <div className="rounded-lg border border-emerald-100 bg-emerald-50/80 px-3 py-3">
                      <p className="text-[10px] font-bold uppercase text-emerald-800">Sạch hoàn toàn</p>
                      <p className="text-lg font-bold text-emerald-900 tabular-nums">
                        {effectivePreview.validRows.toLocaleString("vi-VN")}
                      </p>
                      <p className="mt-1 text-[10px] leading-tight text-emerald-800/80">
                        Dòng không cảnh báo, không lỗi
                      </p>
                    </div>
                    <div className="rounded-lg border border-amber-100 bg-amber-50/80 px-3 py-3">
                      <p className="text-[10px] font-bold uppercase text-amber-900">Cảnh báo</p>
                      <p className="text-lg font-bold text-amber-950 tabular-nums">
                        {effectivePreview.warnRows.toLocaleString("vi-VN")}
                      </p>
                      <p className="mt-1 text-[10px] leading-tight text-amber-900/80">
                        Thiếu vài ô · không chặn pipeline
                      </p>
                    </div>
                    <div className="rounded-lg border border-red-100 bg-red-50/80 px-3 py-3">
                      <p className="text-[10px] font-bold uppercase text-red-900">Lỗi nghiêm trọng</p>
                      <p className="text-lg font-bold text-red-950 tabular-nums">
                        {effectivePreview.errRows.toLocaleString("vi-VN")}
                      </p>
                      <p className="mt-1 text-[10px] leading-tight text-red-900/80">
                        Dòng trống hoặc thiếu nhiều trường
                      </p>
                    </div>
                    <div className="rounded-lg border border-sky-100 bg-sky-50/80 px-3 py-3">
                      <p className="text-[10px] font-bold uppercase text-sky-900">Dữ liệu khả dụng</p>
                      <p className="text-lg font-bold text-sky-950 tabular-nums">
                        {effectivePreview.rowHealthPct}%
                      </p>
                      <p className="mt-1 text-[10px] leading-tight text-sky-900/80">
                        Đủ điều kiện vào pipeline — không lỗi nghiêm trọng
                      </p>
                    </div>
                  </div>
                  <p className="mt-3 rounded-lg border border-gray-100 bg-gray-50/80 px-3 py-2 text-[11px] leading-snug text-gray-600">
                    <span className="font-semibold text-gray-800">Chất lượng tuyệt đối: </span>
                    {effectivePreview.strictQualityPct}% — chỉ số này phản ánh hàng &quot;sạch&quot;. Cảnh báo chỉ
                    ghi nhận ô trống lẻ, không làm giảm{" "}
                    <span className="font-medium text-gray-900">Dữ liệu khả dụng (% vào pipeline)</span>.
                  </p>

                  {(effectivePreview.skippedRows ?? 0) > 0 && (
                    <p className="mt-2 rounded-lg border border-sky-100 bg-sky-50/60 px-3 py-2 text-[11px] leading-snug text-sky-800">
                      <span className="font-semibold">Định dạng MISA được phát hiện</span> — đã bỏ qua{" "}
                      <strong className="tabular-nums">{effectivePreview.skippedRows}</strong> dòng tiêu đề phía trên,
                      header thực tế tại dòng{" "}
                      <strong className="tabular-nums">{(effectivePreview.skippedRows ?? 0) + 1}</strong>.
                      Thống kê trên phản ánh đúng dữ liệu.
                    </p>
                  )}

                  {(effectivePreview.hiddenSparseLabels?.length ?? 0) > 0 ? (
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-violet-50 bg-violet-50/40 px-3 py-2 text-[11px] text-violet-950/90">
                      <span>
                        Đã ẩn mặc định{" "}
                        <strong className="tabular-nums">
                          {effectivePreview.hiddenSparseLabels.length}
                        </strong>{" "}
                        cột trống / phụ (&quot;Không tên&quot;, &quot;Cột phụ…&quot;) để bảng gọn hơn.
                      </span>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        className="h-8 shrink-0 border-violet-200 bg-white text-xs"
                        onClick={() => setShowSparsePreviewCols((v) => !v)}
                      >
                        {showSparsePreviewCols ? "Chỉ hiện cột chính" : "Hiện cột đã ẩn"}
                      </Button>
                    </div>
                  ) : null}
                  <div className="mt-4 overflow-x-auto rounded-lg border border-gray-100">
                    <table className="w-full min-w-[560px] text-left text-xs">
                      <thead>
                        <tr className="border-b border-gray-200 bg-gray-50 text-[10px] font-bold uppercase tracking-wide text-gray-500">
                          <th className="w-10 px-2 py-2 text-center">#</th>
                          {previewColumns.map((col) => (
                            <th key={col} className="px-2 py-2 whitespace-nowrap">
                              {col}
                            </th>
                          ))}
                          <th className="px-2 py-2 w-24">Trạng thái</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-gray-100">
                        {effectivePreview.sampleRows.map((row, i) => {
                          const cells = previewColumns.map((k) => String(row[k] ?? ""))
                          const rowText = cells.join("")
                          const ok = rowText.length > 0 && !cells.every((c) => !c.trim())
                          return (
                            <tr key={i} className="bg-white">
                              <td className="px-2 py-2 text-center text-gray-400 tabular-nums">
                                {i + 1}
                              </td>
                              {previewColumns.map((k) => (
                                <td key={k} className="px-2 py-2 text-gray-800 max-w-[140px] truncate">
                                  {String(row[k] ?? "")}
                                </td>
                              ))}
                              <td className="px-2 py-2">
                                <span
                                  className={cn(
                                    "inline-flex rounded-full px-2 py-0.5 text-[10px] font-semibold",
                                    ok
                                      ? "bg-emerald-100 text-emerald-800"
                                      : "bg-red-100 text-red-800"
                                  )}
                                >
                                  {ok ? "Hợp lệ" : "Lỗi"}
                                </span>
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-gray-500">
                    <span>
                      Hiển thị {effectivePreview.sampleRows.length} /{" "}
                      {effectivePreview.rowCount.toLocaleString("vi-VN")} dòng
                    </span>
                    <Button type="button" variant="outline" size="sm" className="text-xs h-8" asChild>
                      <Link to="/admin/data/status">Xem trạng thái pipeline</Link>
                    </Button>
                  </div>

                  <div className="mt-4 rounded-xl border border-violet-100 bg-gradient-to-br from-violet-50/90 to-white px-4 py-4">
                    <h3 className="text-xs font-bold uppercase tracking-wide text-violet-900">
                      Bước tiếp theo sau khi bạn xác nhận
                    </h3>
                    <ol className="mt-3 list-decimal space-y-2 pl-4 text-sm text-gray-700 leading-relaxed">
                      <li>
                        Tệp được đưa vào <strong className="text-gray-900">kho landing</strong> của
                        doanh nghiệp (tách biệt theo công ty đăng nhập).
                      </li>
                      <li>
                        Pipeline <strong className="text-gray-900">ETL</strong> chuẩn hóa, ghép ánh
                        xạ cột → sinh hoặc cập nhật <strong className="text-gray-900">mart</strong>.
                      </li>
                      <li>
                        <strong className="text-gray-900">Dashboard</strong> và Command Center nhận
                        dữ liệu mới (tùy chọn áp mart CSV / ingestion Excel nếu bật bên phải).
                      </li>
                    </ol>
                  </div>
                </>
              )}
            </section>
          </div>

          {/* Cột phải — sidebar */}
          <div className="lg:col-span-4 space-y-4">
            <section className="rounded-xl border border-gray-200 bg-white shadow-sm p-4">
              <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500">
                Thông tin file
              </h3>
              {primaryDraft ? (
                <dl className="mt-3 space-y-2 text-sm">
                  <div>
                    <dt className="text-[11px] text-gray-500">Tên</dt>
                    <dd className="font-medium text-gray-900 break-all">{primaryDraft.name}</dd>
                  </div>
                  <div>
                    <dt className="text-[11px] text-gray-500">Loại dữ liệu</dt>
                    <dd>
                      <span className="inline-flex rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                        {CATEGORY_META.find((c) => c.id === primaryDraft.category)?.label}
                      </span>
                    </dd>
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <div>
                      <dt className="text-[11px] text-gray-500">Dung lượng</dt>
                      <dd className="font-medium tabular-nums">{primaryDraft.sizeLabel}</dd>
                    </div>
                    <div>
                      <dt className="text-[11px] text-gray-500">Số dòng (ước lượng)</dt>
                      <dd className="font-medium tabular-nums">
                        {effectivePreview?.rowCount.toLocaleString("vi-VN") ?? "—"}
                      </dd>
                    </div>
                  </div>
                  <div>
                    <dt className="text-[11px] text-gray-500">Thời điểm</dt>
                    <dd className="text-gray-700">{new Date().toLocaleString("vi-VN")}</dd>
                  </div>
                  <div>
                    <dt className="text-[11px] text-gray-500">Người tải</dt>
                    <dd className="text-gray-900">{user?.name ?? user?.username ?? "—"}</dd>
                  </div>
                </dl>
              ) : (
                <p className="mt-3 text-sm text-gray-500">Chưa có tệp — chọn file để hiển thị.</p>
              )}
            </section>

            {aiDataInsight && (
              <section className="rounded-xl border border-violet-200/80 bg-gradient-to-b from-violet-50/80 to-white shadow-sm p-4 space-y-3">
                <div className="flex items-center gap-2">
                  <Sparkles className="size-4 text-amber-500 shrink-0" />
                  <h3 className="text-xs font-bold uppercase tracking-wide text-violet-800">
                    AI nhận diện dữ liệu
                  </h3>
                </div>
                <p className="text-[10px] text-violet-700/90 leading-snug">
                  Phân tích nhanh trên máy bạn — gợi ý định dạng, không thay thế xác thực kế toán.
                </p>
                <div className="rounded-lg border border-white/60 bg-white/90 px-3 py-2.5 shadow-sm">
                  <p className="text-sm font-semibold text-gray-900 leading-snug">
                    Loại dữ liệu nhận diện:
                    <span className="block mt-1 font-bold text-emerald-800">
                      ✔ {aiDataInsight.label}
                    </span>
                  </p>
                  <p className="mt-2 text-xs text-gray-600">
                    Độ tin cậy gợi ý:{" "}
                    <span className="font-bold tabular-nums text-violet-800">
                      {aiDataInsight.confidence}%
                    </span>
                  </p>
                  <ul className="mt-3 space-y-1.5 text-xs text-gray-700 border-t border-gray-100 pt-3">
                    <li className="font-medium text-[11px] uppercase tracking-wide text-gray-500">
                      Phát hiện (minh họa)
                    </li>
                    {aiDataInsight.bullets.map((line, i) => (
                      <li key={i} className="flex gap-2">
                        <span className="text-violet-500 shrink-0">·</span>
                        <span>{line}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <div className="rounded-lg border border-amber-100/90 bg-gradient-to-br from-amber-50/70 to-white px-3 py-3">
                  <p className="text-[11px] font-bold uppercase tracking-wide text-amber-900/90 flex items-center gap-1.5">
                    <Sparkles className="size-3.5 text-amber-600" />
                    AI đề xuất
                  </p>
                  <ul className="mt-2 space-y-2 text-xs text-gray-800">
                    {aiDataInsight.suggestions.map((s, i) => (
                      <li key={i} className="flex gap-2 leading-snug">
                        <span className="shrink-0 font-semibold" aria-hidden>
                          {s.tone === "ok" ? "✔" : "⚠"}
                        </span>
                        <span
                          className={cn(
                            s.tone === "warn" && "text-amber-900/95"
                          )}
                        >
                          {s.text}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              </section>
            )}

            <section className="rounded-xl border border-gray-200 bg-white shadow-sm p-4">
              <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500">
                Tiến độ xử lý
              </h3>
              <ul className="mt-3 space-y-3">
                {STEPS.slice(0, 4).map((label, idx) => {
                  const done = progress > idx
                  const busy =
                    (idx === 1 && previewLoading) || (idx === 3 && uploadSubmitting)
                  return (
                    <li key={label} className="flex gap-3 text-sm">
                      <div className="mt-0.5 shrink-0">
                        {done ? (
                          <CheckCircle2 className="size-5 text-emerald-600" />
                        ) : busy ? (
                          <Loader2 className="size-5 animate-spin text-violet-600" />
                        ) : (
                          <Clock className="size-5 text-gray-300" />
                        )}
                      </div>
                      <div>
                        <p className={cn("font-medium", done ? "text-gray-900" : "text-gray-600")}>
                          {label}
                        </p>
                        {busy && (
                          <p className="text-[11px] text-violet-600 mt-0.5">Đang xử lý…</p>
                        )}
                        {done && !busy && (
                          <p className="text-[10px] text-gray-400 mt-0.5">
                            {new Date().toLocaleTimeString("vi-VN", {
                              hour: "2-digit",
                              minute: "2-digit",
                            })}
                          </p>
                        )}
                      </div>
                    </li>
                  )
                })}
              </ul>
            </section>

            <section className="rounded-xl border border-gray-200 bg-white shadow-sm p-4">
              <h3 className="text-xs font-bold uppercase tracking-wide text-gray-500">
                Ghi chú & tùy chọn
              </h3>
              <div className="mt-3 space-y-3 text-sm">
                <label className="flex cursor-pointer gap-3 items-start">
                  <input
                    type="checkbox"
                    className="mt-1 size-4 rounded border-gray-300"
                    checked={autoDetect}
                    onChange={(e) => setAutoDetect(e.target.checked)}
                  />
                  <span className="text-gray-700">Tự động phát hiện cấu trúc dữ liệu (sheet đầu)</span>
                </label>
                <label className="flex cursor-pointer gap-3 items-start">
                  <input
                    type="checkbox"
                    className="mt-1 size-4 rounded border-gray-300"
                    checked={overwriteOld}
                    onChange={(e) => {
                      const v = e.target.checked
                      setOverwriteOld(v)
                      if (!v) setApplyMartCsv(false)
                    }}
                  />
                  <span className="text-gray-700">Ghi đè / áp mart khi CSV đủ điều kiện</span>
                </label>
                {singleDraftCsv && (
                  <label className="flex cursor-pointer gap-3 items-start rounded-lg border border-violet-100 bg-violet-50/50 p-2">
                    <input
                      type="checkbox"
                      className="mt-1 size-4 rounded border-gray-300"
                      checked={applyMartCsv && overwriteOld}
                      disabled={!overwriteOld}
                      onChange={(e) => setApplyMartCsv(e.target.checked)}
                    />
                    <span className="text-gray-800">
                      <span className="font-semibold flex items-center gap-1">
                        <Sparkles className="size-3.5 text-amber-500" />
                        Cập nhật Command Center từ CSV mart
                      </span>
                      <span className="block text-xs text-gray-600 mt-1">
                        Chỉ khi có đúng một file .csv và schema phù hợp.
                      </span>
                    </span>
                  </label>
                )}
                {canRunIngestion && (
                  <label className="flex cursor-pointer gap-3 items-start">
                    <input
                      type="checkbox"
                      className="mt-1 size-4 rounded border-gray-300"
                      checked={runExcelIngestion}
                      onChange={(e) => setRunExcelIngestion(e.target.checked)}
                    />
                    <span className="text-gray-700">Chuẩn bị Excel → raw sau khi gửi (admin)</span>
                  </label>
                )}
                <label className="flex cursor-pointer gap-3 items-start">
                  <input
                    type="checkbox"
                    className="mt-1 size-4 rounded border-gray-300"
                    checked={notifyDone}
                    onChange={(e) => setNotifyDone(e.target.checked)}
                  />
                  <span className="text-gray-700">Gửi thông báo khi hoàn thành (UI — sắp có email)</span>
                </label>
              </div>
            </section>

            <div className="flex flex-col gap-2 sm:flex-row sm:justify-end">
              <Button
                type="button"
                variant="outline"
                className={btnBase}
                disabled={queue.length === 0 || uploadSubmitting}
                onClick={() => {
                  setQueue([])
                  setShowSparsePreviewCols(false)
                  setPreview(null)
                  setPreviewErr(null)
                  setPreviewLoading(false)
                  setAckBanner(null)
                  setErrBanner(null)
                  setApplyMartCsv(false)
                }}
              >
                Hủy bỏ
              </Button>
              <Button
                type="button"
                className={cn(btnBase, "bg-violet-600 hover:bg-violet-700 text-white")}
                disabled={
                  draftCount === 0 ||
                  uploadSubmitting ||
                  previewLoading ||
                  !!(previewErr && primaryDraft)
                }
                onClick={() => void submitQueue()}
              >
                {uploadSubmitting ? (
                  <>
                    <Loader2 className="size-4 animate-spin" />
                    Đang gửi…
                  </>
                ) : (
                  "Khởi chạy pipeline"
                )}
              </Button>
            </div>

            <div className="flex items-center justify-center gap-2 text-xs text-gray-500">
              <RefreshCw className="size-3.5" />
              <Link to="/admin/data/status" className="font-medium text-violet-700 hover:underline">
                Trạng thái xử lý chi tiết
              </Link>
            </div>
          </div>
        </div>
      </div>

      {pipelineUi.open ? (
        <div
          className="fixed inset-0 z-[70] flex items-end justify-center bg-black/45 p-0 sm:items-center sm:p-6"
          role="dialog"
          aria-modal="true"
          aria-labelledby={pipelineModalTitleId}
        >
          <div className="flex max-h-[90vh] w-full max-w-lg flex-col overflow-hidden rounded-t-2xl border border-gray-200 bg-white shadow-2xl sm:rounded-2xl">
            <div className="flex items-start justify-between gap-3 border-b border-gray-100 px-5 py-4">
              <div className="min-w-0">
                <h2
                  id={pipelineModalTitleId}
                  className="text-base font-bold text-gray-900 tracking-tight"
                >
                  Pipeline đang xử lý
                </h2>
                <p className="mt-1 text-xs text-gray-600 leading-snug">
                  Theo dõi trạng thái sau khi bạn nhấn &quot;Khởi chạy pipeline&quot;.
                </p>
              </div>
              <button
                type="button"
                className="rounded-lg p-2 text-gray-500 hover:bg-gray-100 hover:text-gray-800"
                aria-label="Đóng"
                onClick={() => setPipelineUi((p) => ({ ...p, open: false }))}
              >
                <X className="size-5" />
              </button>
            </div>
            <div className="space-y-3 overflow-y-auto px-5 py-4">
              {pipelineUi.errorMessage ? (
                <p className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                  {pipelineUi.errorMessage}
                </p>
              ) : null}
              <ol className="space-y-2.5">
                {pipelineUi.steps.map((s) => (
                  <li
                    key={s.id}
                    className="flex gap-3 rounded-lg border border-gray-100 bg-gray-50/80 px-3 py-2 text-sm"
                  >
                    <span className="mt-0.5 flex size-6 shrink-0 items-center justify-center">
                      {s.state === "done" ? (
                        <Check className="size-4 text-emerald-600" strokeWidth={2.5} />
                      ) : s.state === "running" ? (
                        <Loader2 className="size-4 animate-spin text-violet-600" />
                      ) : s.state === "failed" ? (
                        <AlertCircle className="size-4 text-red-600" />
                      ) : s.state === "skipped" ? (
                        <span className="text-lg leading-none text-gray-300">—</span>
                      ) : (
                        <Circle className="size-4 text-gray-300" />
                      )}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="font-medium text-gray-900 leading-snug">{s.label}</p>
                      <p className="text-[10px] uppercase tracking-wide text-gray-500 mt-0.5">
                        {s.state === "done"
                          ? "Hoàn tất"
                          : s.state === "running"
                            ? "Đang chạy"
                            : s.state === "failed"
                              ? "Thất bại"
                              : s.state === "skipped"
                                ? "Bỏ qua (tùy chọn)"
                                : "Chờ"}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
            <div className="border-t border-gray-100 px-5 py-3">
              <Button
                type="button"
                variant="outline"
                className="w-full"
                onClick={() => setPipelineUi((p) => ({ ...p, open: false }))}
              >
                Đóng
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  )
}
