import { Link, Navigate } from "react-router-dom"
import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from "react"
import {
  Activity,
  ArrowDownToLine,
  ArrowUpToLine,
  Clock,
  Cloud,
  Database,
  HardDrive,
  Loader2,
  Mail,
  RefreshCw,
  RotateCcw,
  Save,
  Server,
  Shield,
  Wrench,
} from "lucide-react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { ErpWorkbenchShell, ErpContentCard } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import {
  usePlatformControlPanel,
  useSmtpProbe,
  useSystemAuditLog,
  useSystemPublicConfig,
} from "@/hooks/useSuperAdmin"
import { systemAdminService } from "@/services/systemAdmin.service"
import { cn } from "@/lib/utils"
import "./SuperAdminSystemConfigPage.css"

const DRAFT_KEY = "fiam-superadmin-config-ui-draft-v1"

type HealthTone = "ok" | "warn" | "bad"

function formatBytes(n: number): string {
  if (!Number.isFinite(n) || n < 0) return "—"
  if (n === 0) return "0 B"
  const units = ["B", "KB", "MB", "GB", "TB"]
  let v = n
  let i = 0
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024
    i++
  }
  const rounded = i === 0 ? Math.round(v) : Math.round(v * 10) / 10
  return `${rounded} ${units[i]}`
}

function healthLabel(tone: HealthTone): { text: string; className: string } {
  if (tone === "ok") return { text: "Hoạt động", className: "bg-emerald-100 text-emerald-800" }
  if (tone === "warn") return { text: "Cảnh báo", className: "bg-amber-100 text-amber-900" }
  return { text: "Gián đoạn", className: "bg-red-100 text-red-800" }
}

function HealthStatus({ tone }: { tone: HealthTone }) {
  const L = healthLabel(tone)
  return (
    <span className={cn("scfg-pill", L.className)}>
      {tone === "ok" ? "🟢 " : tone === "warn" ? "🟡 " : "🔴 "}
      {L.text}
    </span>
  )
}

function SourceHint({ envKey }: { envKey: string }) {
  return (
    <span className="scfg-core-meta" title={`Tham chiếu kỹ thuật: ${envKey}`}>
      Nguồn: {envKey}
    </span>
  )
}

function MaskedLine({ configured, label }: { configured: boolean; label: string }) {
  return (
    <div className="scfg-secret-row">
      <div>
        <div className="text-[11px] font-bold text-slate-200">{label}</div>
        <div className="scfg-mask mt-1">{configured ? "••••••••••••••" : "— chưa cấu hình —"}</div>
      </div>
      <span
        className={cn(
          "text-[10px] font-extrabold uppercase",
          configured ? "text-emerald-400" : "text-amber-300"
        )}
      >
        {configured ? "Đã set" : "Trống"}
      </span>
    </div>
  )
}

type DraftShape = { uploadMaxMb: number; savedAt: string }

export default function SuperAdminSystemConfigPage() {
  const role = useAuthStore((s) => s.user?.role)
  const qc = useQueryClient()
  const fileInputRef = useRef<HTMLInputElement>(null)

  const pubQ = useSystemPublicConfig()
  const panelQ = usePlatformControlPanel()
  const auditQ = useSystemAuditLog()
  const smtpProbe = useSmtpProbe()

  const [uploadDraftMb, setUploadDraftMb] = useState<number | null>(null)
  const [draftNote, setDraftNote] = useState("")

  const panel = panelQ.data
  const pub = pubQ.data

  const serverUploadMb = panel?.upload.max_mb ?? pub?.max_upload_mb ?? null

  useEffect(() => {
    if (serverUploadMb == null) return
    setUploadDraftMb((prev) => {
      if (prev != null) return prev
      try {
        const raw = localStorage.getItem(DRAFT_KEY)
        if (raw) {
          const d = JSON.parse(raw) as DraftShape
          if (d && typeof d.uploadMaxMb === "number") return d.uploadMaxMb
        }
      } catch {
        /* ignore */
      }
      return serverUploadMb
    })
  }, [serverUploadMb])

  const uploadDirty =
    uploadDraftMb != null && serverUploadMb != null && uploadDraftMb !== serverUploadMb

  const persistLocalDraft = useCallback(() => {
    if (uploadDraftMb == null) return
    const body: DraftShape = { uploadMaxMb: uploadDraftMb, savedAt: new Date().toISOString() }
    localStorage.setItem(DRAFT_KEY, JSON.stringify(body))
    window.alert("Đã lưu nháp cục bộ (trình duyệt). Cập nhật server vẫn cần MAX_UPLOAD_MB / Flask và khởi động lại API.")
  }, [uploadDraftMb])

  const rollbackLocalDraft = useCallback(() => {
    if (serverUploadMb != null) setUploadDraftMb(serverUploadMb)
    localStorage.removeItem(DRAFT_KEY)
    setDraftNote("")
  }, [serverUploadMb])

  const platformOps = useMutation({
    mutationFn: async (action: string) => {
      const res = await systemAdminService.platformOps(action)
      if (!res.ok) throw new Error(res.message || "Từ chối thao tác")
      return res
    },
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: ["system", "audit"] })
      void qc.invalidateQueries({ queryKey: ["system", "control-panel"] })
      window.alert(data.message || "OK")
    },
    onError: (e: unknown) =>
      window.alert(e instanceof Error ? e.message : "Thao tác thất bại."),
  })

  const configAudit = useMemo(() => {
    const rows = auditQ.data?.data ?? []
    return rows.filter((r) => {
      const a = (r.action || "").toLowerCase()
      const d = (r.detail || "").toLowerCase()
      if (a === "platform_ops") return true
      if (a.includes("config") || d.includes("config") || d.includes("cấu hình")) return true
      if (d.includes("maintenance") || d.includes("upload") || d.includes("env")) return true
      return (r.event_category || "") === "system" && (d.includes("fiam_") || d.includes("smtp"))
    })
  }, [auditQ.data?.data])

  const apiTone: HealthTone = panel?.api.db_ok ? "ok" : "bad"
  const smtpToneVal: HealthTone = panel?.smtp.state === "ok" ? "ok" : "warn"
  const aiToneVal: HealthTone = panel?.ai.state === "ok" ? "ok" : panel?.ai.state === "warn" ? "warn" : "warn"

  const exportSnapshot = () => {
    const snap = {
      exportedAt: new Date().toISOString(),
      note: draftNote || undefined,
      publicConfig: pub ?? null,
      controlPanel: panel ?? null,
      localDraft:
        uploadDraftMb != null
          ? { uploadMaxMb: uploadDraftMb, differsFromServer: uploadDirty }
          : undefined,
    }
    const blob = new Blob([JSON.stringify(snap, null, 2)], { type: "application/json" })
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = `fiam-platform-snapshot-${new Date().toISOString().slice(0, 10)}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  const onImportFile = (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    e.target.value = ""
    if (!f) return
    const reader = new FileReader()
    reader.onload = () => {
      try {
        const text = String(reader.result || "")
        const o = JSON.parse(text) as { controlPanel?: { upload?: { max_mb?: number } } }
        const impMb = o.controlPanel?.upload?.max_mb
        window.alert(
          typeof impMb === "number"
            ? `Snapshot hợp lệ. Giới hạn upload trong file: ${impMb} MB (chỉ tham chiếu — không ghi server).`
            : "Đã đọc file snapshot (không có upload.max_mb để so sánh)."
        )
      } catch {
        window.alert("File không phải JSON snapshot hợp lệ.")
      }
    }
    reader.readAsText(f)
  }

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  const loading = pubQ.isPending || panelQ.isPending
  const errMsg =
    pubQ.isError || panelQ.isError
      ? [pubQ.error, panelQ.error]
          .filter(Boolean)
          .map((e) => (e instanceof Error ? e.message : "Lỗi"))
          .join(" · ")
      : null

  return (
    <ErpWorkbenchShell
      className="scfg-shell"
      breadcrumbs={[{ label: "SuperAdmin" }, { label: "Vận hành nền tảng" }]}
      title="Vận hành nền tảng FIAM"
      subtitle="Trung tâm điều khiển: sức khỏe dịch vụ, cấu hình nghiệp vụ (đã dịch từ biến môi trường), bí mật dạng mask, bảo trì và nhật ký. Dữ liệu đọc từ /api/system/control-panel + public-config."
      actions={
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" className="text-xs gap-1" asChild>
            <Link to="/platform/config/backup">Sao lưu — hướng dẫn</Link>
          </Button>
          <Button type="button" variant="outline" size="sm" className="text-xs gap-1" asChild>
            <Link to="/platform/audit">Audit toàn hệ thống</Link>
          </Button>
          <Button
            type="button"
            size="sm"
            className="text-xs gap-1"
            disabled={loading}
            onClick={() => {
              void pubQ.refetch()
              void panelQ.refetch()
              void auditQ.refetch()
            }}
          >
            {loading ? <Loader2 className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />}
            Làm mới
          </Button>
        </div>
      }
    >
      <div className="scfg-page">
        {errMsg ? (
          <ErpContentCard className="max-w-2xl border-red-200 bg-red-50/80 mb-4">
            <p className="text-sm text-red-900 p-3">{errMsg}</p>
        </ErpContentCard>
      ) : null}

        {loading ? (
          <div className="flex items-center gap-2 text-sm text-slate-600 py-8">
            <Loader2 className="size-5 animate-spin" />
            Đang tải snapshot nền tảng…
          </div>
        ) : null}

        {!loading && panel && pub ? (
          <>
            {/* SECTION 1 — Platform health */}
            <div className="scfg-section">
              <div className="scfg-section-head">
                <span className="flex items-center gap-2">
                  <Activity className="size-3.5 text-violet-600" />
                  Sức khỏe nền tảng
                </span>
                <span className="text-[10px] font-mono font-normal normal-case text-slate-500">
                  {panel.generated_at}
                </span>
              </div>
              <div className="scfg-health-grid">
                <div className="scfg-health-card">
                  <div className="scfg-health-card-top">
                    <span className="text-xs font-bold text-slate-800 flex items-center gap-2">
                      <Server className="size-3.5 text-slate-500" />
                      API &amp; cơ sở dữ liệu
                    </span>
                    <HealthStatus tone={apiTone} />
                  </div>
                  <p className="scfg-muted">
                    {panel.api.db_label}. Độ trễ ping DB ~{" "}
                    <strong>{panel.api.db_ping_ms != null ? `${panel.api.db_ping_ms} ms` : "—"}</strong>
                  </p>
                </div>
                <div className="scfg-health-card">
                  <div className="scfg-health-card-top">
                    <span className="text-xs font-bold text-slate-800 flex items-center gap-2">
                      <Mail className="size-3.5 text-slate-500" />
                      Email (SMTP)
                    </span>
                    <HealthStatus tone={smtpToneVal} />
                  </div>
                  <p className="scfg-muted">{panel.smtp.detail}</p>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="mt-2 h-7 text-[11px]"
                    disabled={smtpProbe.isPending}
                    onClick={() => smtpProbe.mutate()}
                  >
                    {smtpProbe.isPending ? (
                      <Loader2 className="size-3 animate-spin" />
                    ) : (
                      "Kiểm tra kết nối SMTP"
                    )}
                  </Button>
                </div>
                <div className="scfg-health-card">
                  <div className="scfg-health-card-top">
                    <span className="text-xs font-bold text-slate-800 flex items-center gap-2">
                      <Cloud className="size-3.5 text-slate-500" />
                      AI &amp; mô hình
                    </span>
                    <HealthStatus tone={aiToneVal} />
                  </div>
                  <p className="scfg-muted">
                    Nhà cung cấp: <strong>{panel.ai.provider}</strong> · Model:{" "}
                    <strong>{panel.ai.model}</strong>
                    <br />
                    Mode: {panel.ai.mode} · Gợi ý sử dụng: {panel.ai.usage_pct_hint}%
                  </p>
                </div>
              </div>
            </div>

            {/* SECTION 2 — Core settings (grouped) */}
            <div className="scfg-section">
              <div className="scfg-section-head">
                <span className="flex items-center gap-2">
                  <Shield className="size-3.5 text-violet-600" />
                  Cấu hình cốt lõi
                </span>
                {uploadDirty ? (
                  <span className="text-[10px] font-bold text-amber-800 bg-amber-50 px-2 py-0.5 rounded-full normal-case">
                    Nháp cục bộ khác server
                  </span>
          ) : null}
        </div>

              <p className="scfg-group-label">Lưu trữ &amp; upload</p>
              <div className="scfg-card-grid">
                <div className="scfg-core-card">
                  <h3>Giới hạn dung lượng upload</h3>
                  <p className="scfg-core-val">{serverUploadMb != null ? `${serverUploadMb} MB` : "—"}</p>
                  <SourceHint envKey="MAX_UPLOAD_MB / MAX_CONTENT_LENGTH" />
                  <label className="block mt-2 text-[11px] text-slate-600">
                    Nháp điều chỉnh (chưa ghi server)
                    <input
                      type="number"
                      min={1}
                      className="scfg-input"
                      value={uploadDraftMb ?? ""}
                      onChange={(e) => setUploadDraftMb(Number(e.target.value) || 0)}
                    />
                  </label>
                  <div className="flex flex-wrap gap-1 mt-2">
                    <Button type="button" size="sm" variant="outline" className="h-7 text-[11px] gap-1" onClick={persistLocalDraft}>
                      <Save className="size-3" />
                      Lưu nháp
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      className="h-7 text-[11px] gap-1"
                      onClick={rollbackLocalDraft}
                    >
                      <RotateCcw className="size-3" />
                      Rollback nháp
                    </Button>
                  </div>
                </div>
                <div className="scfg-core-card">
                  <h3>Dung lượng dữ liệu tenant</h3>
                  <p className="scfg-core-val">{formatBytes(panel.storage.data_bytes)}</p>
                  <p className="scfg-core-meta">
                    Đĩa: {panel.storage.disk_used_pct != null ? `${panel.storage.disk_used_pct}% đã dùng` : "—"}
                    {panel.storage.disk_free_gb != null ? ` · còn ~${panel.storage.disk_free_gb} GB` : ""}
                  </p>
                  <SourceHint envKey="data/companies" />
                </div>
                <div className="scfg-core-card">
                  <h3>Định dạng file cho phép</h3>
                  <p className="scfg-core-val text-sm font-semibold leading-snug">
                    {panel.upload.allowed_ext.slice(0, 6).join(", ")}
                    {panel.upload.allowed_ext.length > 6 ? "…" : ""}
                  </p>
                  <SourceHint envKey="FIAM_UPLOAD_ALLOW_EXT" />
                </div>
              </div>

              <p className="scfg-group-label">Dịch vụ AI &amp; analytics</p>
              <div className="scfg-card-grid">
                <div className="scfg-core-card">
                  <h3>Nhà cung cấp AI</h3>
                  <p className="scfg-core-val">{panel.ai.provider}</p>
                  <SourceHint envKey="FIAM_AI_PROVIDER" />
                </div>
                <div className="scfg-core-card">
                  <h3>Dịch vụ AI Analytics (Streamlit)</h3>
                  <p className="scfg-core-val text-sm break-all font-semibold">{pub.STREAMLIT_URL}</p>
                  <SourceHint envKey="STREAMLIT_URL" />
                  <p className="scfg-core-meta mt-1">
                    Trạng thái endpoint chưa probe từ trình duyệt — xem sức khỏe AI phía trên.
                  </p>
                </div>
              </div>

              <p className="scfg-group-label">Cơ sở dữ liệu &amp; tenant</p>
              <div className="scfg-card-grid">
                <div className="scfg-core-card">
                  <h3>Cụm / database cluster</h3>
                  <p className="scfg-core-val font-mono text-base">{pub.db_name}</p>
                  <SourceHint envKey="DB_NAME" />
                </div>
                <div className="scfg-core-card">
                  <h3>Tenant mặc định sau đăng nhập</h3>
                  <p className="scfg-core-val font-mono text-base">{pub.FIAM_DEFAULT_COMPANY_ID}</p>
                  <SourceHint envKey="FIAM_DEFAULT_COMPANY_ID" />
                </div>
                <div className="scfg-core-card">
                  <h3>Mart demo khi chưa có dữ liệu</h3>
                  <p className="scfg-core-val">{pub.FIAM_USE_DEMO_MART_WHEN_EMPTY === "1" ? "Bật" : "Tắt"}</p>
                  <SourceHint envKey="FIAM_USE_DEMO_MART_WHEN_EMPTY" />
                </div>
              </div>

              <p className="scfg-group-label">Phiên bản runtime</p>
              <div className="scfg-card-grid">
                <div className="scfg-core-card">
                  <h3>Môi trường</h3>
                  <p className="scfg-core-val">{panel.runtime.environment}</p>
                  <p className="scfg-core-meta">FIAM {panel.runtime.app_version} · Python {panel.runtime.python_version}</p>
                </div>
                <div className="scfg-core-card">
                  <h3>Múi giờ</h3>
                  <p className="scfg-core-val text-sm">{panel.runtime.timezone}</p>
                </div>
                <div className="scfg-core-card">
                  <h3>Timeout phiên đăng nhập (ước tính)</h3>
                  <p className="scfg-core-val">Xem SECRET_KEY / cấu hình JWT</p>
                  <p className="scfg-core-meta">
                    Chưa expose số phút qua API — thêm biến FIAM_SESSION_TIMEOUT_MIN nếu cần hiển thị chính xác.
                  </p>
                </div>
              </div>
            </div>

            {/* SECTION 3 — Services */}
            <div className="scfg-section">
              <div className="scfg-section-head flex items-center gap-2">
                <Server className="size-3.5 text-violet-600" />
                Dịch vụ
              </div>
              <div className="scfg-svc-grid">
                <div className="scfg-svc-row">
                  <div>
                    <div className="text-xs font-bold text-slate-900">Flask API</div>
                    <div className="text-[11px] text-slate-500 mt-0.5">HTTP backend chính</div>
                  </div>
                  <div className="text-right">
                    <HealthStatus tone="ok" />
                    <div className="text-[10px] text-slate-400 mt-1 font-mono">Luôn ON khi bạn xem trang này</div>
                  </div>
                </div>
                <div className="scfg-svc-row">
                  <div>
                    <div className="text-xs font-bold text-slate-900 flex items-center gap-1">
                      <Database className="size-3.5" /> Database
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5">{panel.api.db_label}</div>
                  </div>
                  <HealthStatus tone={apiTone} />
                </div>
                <div className="scfg-svc-row">
                  <div>
                    <div className="text-xs font-bold text-slate-900">Streamlit analytics</div>
                    <div className="text-[11px] text-slate-500 mt-0.5 break-all">{pub.STREAMLIT_URL}</div>
                  </div>
                  <HealthStatus tone="warn" />
                </div>
                <div className="scfg-svc-row">
                  <div>
                    <div className="text-xs font-bold text-slate-900 flex items-center gap-1">
                      <HardDrive className="size-3.5" /> Hàng đợi / pipeline
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5">
                      {panel.pipeline.running_jobs} đang chạy · {panel.pipeline.tracked_jobs} job theo dõi
                    </div>
                  </div>
                  <HealthStatus tone={panel.pipeline.running_jobs > 0 ? "warn" : "ok"} />
                </div>
                <div className="scfg-svc-row">
                  <div>
                    <div className="text-xs font-bold text-slate-900">Apache Spark</div>
                    <div className="text-[11px] text-slate-500 mt-0.5">Không có trong snapshot hiện tại</div>
                  </div>
                  <span className="text-[10px] font-bold text-slate-400 uppercase">N/A</span>
                </div>
              </div>
            </div>

            {/* Metrics strip */}
            <div className="scfg-section">
              <div className="scfg-section-head flex items-center gap-2">
                <Activity className="size-3.5 text-violet-600" />
                Số liệu hệ thống (từ snapshot)
              </div>
              <div className="scfg-card-grid">
                <div className="scfg-core-card flex gap-3 items-start">
                  <HardDrive className="size-5 text-slate-400 shrink-0 mt-0.5" />
                  <div>
                    <h3>Đĩa &amp; dữ liệu</h3>
                    <p className="scfg-core-val text-sm">{formatBytes(panel.storage.data_bytes)} dữ liệu tenant</p>
                    <p className="scfg-core-meta">
                      {panel.storage.disk_used_pct != null ? `Đĩa ${panel.storage.disk_used_pct}%` : ""}
                    </p>
                  </div>
                </div>
                <div className="scfg-core-card flex gap-3 items-start">
                  <Clock className="size-5 text-slate-400 shrink-0 mt-0.5" />
                  <div>
                    <h3>Worker / hàng đợi</h3>
                    <p className="scfg-core-val text-sm">
                      {panel.pipeline.running_jobs} active · {panel.pipeline.tracked_jobs} tracked
                    </p>
                    <p className="scfg-core-meta">Đồng bộ pipeline từ bảng job giả lập</p>
                  </div>
                </div>
                <div className="scfg-core-card flex gap-3 items-start">
                  <Cloud className="size-5 text-slate-400 shrink-0 mt-0.5" />
                  <div>
                    <h3>AI jobs hôm nay</h3>
                    <p className="scfg-core-val text-sm">{panel.ai.usage_jobs_today}</p>
                    <p className="scfg-core-meta">Quota gợi ý: {panel.ai.monthly_quota_pct_hint}%</p>
                  </div>
                </div>
                <div className="scfg-core-card">
                  <h3>Bộ nhớ RAM</h3>
                  <p className="scfg-core-val text-sm">—</p>
                  <p className="scfg-core-meta">Cần agent/host metrics (psutil / Prometheus) để hiển thị.</p>
                </div>
              </div>
            </div>

            {/* SECTION 4 — Secrets */}
            <div className="scfg-section">
              <div className="scfg-section-head flex items-center gap-2">
                <Shield className="size-3.5 text-violet-600" />
                Bí mật &amp; kết nối nhạy cảm
              </div>
              <div className="scfg-secret-grid">
                <MaskedLine configured={panel.ai.api_key_configured} label="OpenAI / AI API key" />
                <MaskedLine configured={panel.smtp.password_set} label="Mật khẩu SMTP" />
                <MaskedLine configured={Boolean(panel.security?.jwt_secret_configured)} label="JWT / Session secret" />
                <div className="scfg-secret-row border border-slate-700 bg-slate-900">
                  <div>
                    <div className="text-[11px] font-bold text-slate-200">SMTP endpoint (không mật khẩu)</div>
                    <div className="text-[11px] text-slate-400 mt-1 font-mono break-all">
                      {panel.smtp.host || "—"}:{panel.smtp.port} {panel.smtp.tls ? "TLS" : ""}
                    </div>
                  </div>
                  <span className="text-[10px] text-slate-500">
                    User: {panel.smtp.username_set ? "Đã set" : "Chưa"}
                  </span>
                </div>
              </div>
            </div>

            {/* Flags */}
            <div className="scfg-section">
              <div className="scfg-section-head">Chính sách &amp; cờ hệ thống</div>
              <div className="scfg-card-grid p-3">
                <div className="scfg-core-card">
                  <h3>Chế độ bảo trì</h3>
                  <p className="scfg-core-val">{panel.flags.maintenance_mode ? "Đang bật" : "Tắt"}</p>
                  <SourceHint envKey="FIAM_MAINTENANCE_MODE" />
                </div>
                <div className="scfg-core-card">
                  <h3>Tắt đăng ký công khai</h3>
                  <p className="scfg-core-val">{panel.flags.disable_signup ? "Có" : "Không"}</p>
                  <SourceHint envKey="FIAM_DISABLE_SIGNUP" />
                </div>
                <div className="scfg-core-card">
                  <h3>Quét virus upload</h3>
                  <p className="scfg-core-val">{panel.flags.virus_scan_upload ? "Bật" : "Tắt"}</p>
                  <SourceHint envKey="FIAM_VIRUS_SCAN_UPLOAD" />
                </div>
              </div>
            </div>

            {/* SECTION 5 — Maintenance */}
            <div className="scfg-section">
              <div className="scfg-section-head flex items-center gap-2">
                <Wrench className="size-3.5 text-violet-600" />
                Bảo trì &amp; vận hành
              </div>
              <p className="px-3 pt-2 text-[11px] text-slate-600">
                Các nút ghi nhận yêu cầu vào audit. Thực thi trên server cần orchestrator / truy cập máy chủ (xem thông báo
                trả về).
              </p>
              <div className="scfg-maint-grid">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="text-xs"
                  disabled={platformOps.isPending}
                  onClick={() => platformOps.mutate("restart_workers")}
                >
                  Khởi động lại worker
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="text-xs"
                  disabled={platformOps.isPending}
                  onClick={() => platformOps.mutate("rebuild_marts")}
                >
                  Rebuild mart
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="text-xs"
                  disabled={platformOps.isPending}
                  onClick={() => platformOps.mutate("clear_cache")}
                >
                  Xóa cache
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="text-xs"
                  disabled={platformOps.isPending}
                  onClick={() => platformOps.mutate("maintenance_enable")}
                >
                  Bật bảo trì (ghi nhận)
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="text-xs"
                  disabled={platformOps.isPending}
                  onClick={() => platformOps.mutate("maintenance_disable")}
                >
                  Tắt bảo trì (ghi nhận)
                </Button>
              </div>
            </div>

            {/* Backup / export */}
            <div className="scfg-section">
              <div className="scfg-section-head">Snapshot cấu hình (export / import)</div>
              <div className="p-3 space-y-2">
                <label className="text-[11px] text-slate-600 block">
                  Ghi chú đính kèm export (tuỳ chọn)
                  <input
                    className="scfg-input mt-1"
                    value={draftNote}
                    onChange={(e) => setDraftNote(e.target.value)}
                    placeholder="VD: trước khi nâng cấp Q2…"
                  />
                </label>
                <div className="flex flex-wrap gap-2">
                  <Button type="button" size="sm" className="text-xs gap-1" variant="secondary" onClick={exportSnapshot}>
                    <ArrowDownToLine className="size-3.5" />
                    Xuất snapshot JSON
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    className="text-xs gap-1"
                    variant="outline"
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <ArrowUpToLine className="size-3.5" />
                    Nhập snapshot (kiểm tra)
                  </Button>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="application/json,.json"
                    className="hidden"
                    onChange={onImportFile}
                  />
                </div>
                <p className="text-[10px] text-slate-500">
                  Sao lưu/ khôi phục thật: cấu hình nằm trong .env và DB — dùng{" "}
                  <Link to="/platform/config/backup" className="text-violet-600 font-semibold">
                    hướng dẫn backup
                  </Link>
                  .
                </p>
              </div>
            </div>

            {/* SECTION 6 — Config audit */}
            <div className="scfg-section">
              <div className="scfg-section-head">Nhật ký cấu hình / vận hành</div>
              <div className="scfg-audit">
                {auditQ.isPending ? (
                  <p className="text-xs text-slate-500">Đang tải audit…</p>
                ) : configAudit.length === 0 ? (
                  <p className="text-xs text-slate-500">Chưa có sự kiện cấu hình gần đây.</p>
                ) : (
                  configAudit.slice(0, 40).map((ev) => (
                    <div key={ev.id} className="scfg-audit-item">
                      <div className="font-semibold text-slate-900">{ev.username || "—"}</div>
                      <div className="text-violet-700 font-medium">{ev.action}</div>
                      <div className="text-slate-500 text-[10px]">{ev.created_at}</div>
                      {ev.detail ? <div className="text-slate-600 mt-0.5 break-words">{ev.detail}</div> : null}
                    </div>
                  ))
                )}
              </div>
            </div>
          </>
        ) : null}
      </div>
    </ErpWorkbenchShell>
  )
}
