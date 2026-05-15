import { Link, Navigate } from "react-router-dom"
import { useEffect, useState } from "react"
import {
  Activity,
  Brain,
  Database,
  Gauge,
  HardDrive,
  Loader2,
  Mail,
  RefreshCw,
  Server,
  ShieldAlert,
  Timer,
  Zap,
} from "lucide-react"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import { usePlatformControlPanel, useSmtpProbe } from "@/hooks/useSuperAdmin"
import { cn } from "@/lib/utils"
import "./SuperAdminPlatformSettingsPage.css"

function formatControlPanelError(err: unknown): string {
  const msg = err instanceof Error ? err.message : String(err ?? "")
  if (
    /502|503|504/i.test(msg) ||
    msg.toLowerCase().includes("network error") ||
    msg.toLowerCase().includes("econnrefused")
  ) {
    return "Không kết nối được backend API (502 thường do Vite proxy không gọi được Flask). Chạy API trên 127.0.0.1:5000 (ví dụ: python app/api/auth_api.py từ thư mục dự án). Nếu API dùng cổng khác, đặt VITE_PROXY_TARGET trong fiam-frontend/.env rồi khởi động lại npm run dev."
  }
  return msg || "Lỗi tải control panel"
}

function formatBytes(n: number) {
  if (!n || n < 0) return "0 B"
  const u = ["B", "KB", "MB", "GB", "TB"]
  let i = 0
  let v = n
  while (v >= 1024 && i < u.length - 1) {
    v /= 1024
    i++
  }
  return `${v.toFixed(i > 1 ? 1 : 0)} ${u[i]}`
}

function statusToUi(st: string | undefined) {
  const s = (st || "warn").toLowerCase()
  if (s === "ok") return { dot: "pcs-dot--ok", label: "Hoạt động tốt" as const }
  if (s === "error") return { dot: "pcs-dot--bad", label: "Lỗi" as const }
  if (s === "demo") return { dot: "pcs-dot--demo", label: "Demo / hạn chế" as const }
  return { dot: "pcs-dot--warn", label: "Cần cấu hình" as const }
}

export default function SuperAdminPlatformSettingsPage() {
  const role = useAuthStore((s) => s.user?.role)
  const { data: cp, isPending, isError, error, refetch, isFetching, dataUpdatedAt } = usePlatformControlPanel()
  const smtpProbe = useSmtpProbe()

  const [smtpHost, setSmtpHost] = useState("")
  const [smtpPort, setSmtpPort] = useState("587")
  const [smtpTls, setSmtpTls] = useState("starttls")
  const [smtpUser, setSmtpUser] = useState("")
  const [smtpSender, setSmtpSender] = useState("")
  const [probeMsg, setProbeMsg] = useState<{ ok: boolean; text: string } | null>(null)

  useEffect(() => {
    if (!cp?.smtp) return
    setSmtpHost(cp.smtp.host || "")
    setSmtpPort(cp.smtp.port || "587")
    setSmtpTls(cp.smtp.tls ? "starttls" : "none")
    setSmtpUser(cp.smtp.username_set ? "••••••••" : "")
    setSmtpSender(cp.smtp.sender || "")
  }, [cp])

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  const sysOk =
    cp &&
    cp.api.state === "ok" &&
    cp.smtp.state !== "error" &&
    cp.ai.state !== "error"

  return (
    <ErpWorkbenchShell
      className="pcs-shell"
      breadcrumbs={[{ label: "SuperAdmin" }, { label: "Cấu hình nền tảng" }]}
      title="Cấu hình nền tảng"
      subtitle="Điều khiển vận hành platform: health, SMTP, AI, retention, backup và danger zone. Giá trị đọc từ server/.env; lưu qua API ghi cấu hình sẽ bổ sung sau."
      actions={
        <div className="pcs-actions">
          <span className={cn("pcs-pill", sysOk ? "pcs-pill--ok" : "pcs-pill--warn")}>
            <Activity className="size-3.5 shrink-0" />
            {sysOk ? "All systems operational" : "Kiểm tra cảnh báo"}
          </span>
          <Button type="button" variant="outline" size="sm" className="text-xs pcs-btn-o" asChild>
            <Link to="/platform/overview">Tổng quan</Link>
          </Button>
          <Button type="button" variant="outline" size="sm" className="text-xs gap-1" disabled={isPending} onClick={() => void refetch()}>
            {isFetching ? <Loader2 className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />}
            Làm mới
          </Button>
        </div>
      }
    >
      <div className="pcs-page">
        {isError ? (
          <div className="pcs-banner pcs-banner--err">{formatControlPanelError(error)}</div>
        ) : null}

        <p className="pcs-meta">
          <span className={cn("pcs-live", isFetching && "pcs-live--on")}>
            <span className="pcs-live-dot" />
            LIVE
          </span>
          Snapshot: {dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleString("vi-VN") : "—"}
        </p>

        {isPending && !cp ? (
          <div className="pcs-loading">
            <Loader2 className="size-8 animate-spin text-indigo-500" />
          </div>
        ) : cp ? (
          <>
            <section className="pcs-health">
              <h2 className="pcs-h2">Trạng thái hệ thống</h2>
              <div className="pcs-health-grid">
                <div className="pcs-hc">
                  <div className="pcs-hc-top">
                    <Mail className="pcs-hc-ic text-emerald-600" />
                    <span className={cn("pcs-dot", statusToUi(cp.smtp.state).dot)} />
                  </div>
                  <div className="pcs-hc-title">SMTP</div>
                  <div className="pcs-hc-st">{statusToUi(cp.smtp.state).label}</div>
                  <div className="pcs-hc-sub">{cp.smtp.detail}</div>
                </div>
                <div className="pcs-hc">
                  <div className="pcs-hc-top">
                    <Brain className="pcs-hc-ic text-violet-600" />
                    <span className={cn("pcs-dot", statusToUi(cp.ai.state).dot)} />
                  </div>
                  <div className="pcs-hc-title">AI</div>
                  <div className="pcs-hc-st">{cp.ai.provider}</div>
                  <div className="pcs-hc-sub">{cp.ai.model}</div>
                </div>
                <div className="pcs-hc">
                  <div className="pcs-hc-top">
                    <HardDrive className="pcs-hc-ic text-sky-600" />
                    <span className="pcs-dot pcs-dot--ok" />
                  </div>
                  <div className="pcs-hc-title">Lưu trữ</div>
                  <div className="pcs-hc-st">
                    {cp.storage.disk_used_pct != null ? `${cp.storage.disk_used_pct}% ổ đĩa` : formatBytes(cp.storage.data_bytes)}
                  </div>
                  <div className="pcs-hc-sub">
                    Dữ liệu tenant: {formatBytes(cp.storage.data_bytes)}
                    {cp.storage.disk_free_gb != null ? ` · còn ~${cp.storage.disk_free_gb} GB` : ""}
                  </div>
                </div>
                <div className="pcs-hc">
                  <div className="pcs-hc-top">
                    <Database className="pcs-hc-ic text-emerald-600" />
                    <span className={cn("pcs-dot", cp.api.db_ok ? "pcs-dot--ok" : "pcs-dot--bad")} />
                  </div>
                  <div className="pcs-hc-title">Database</div>
                  <div className="pcs-hc-st">{cp.api.db_ok ? "Kết nối OK" : "Lỗi kết nối"}</div>
                  <div className="pcs-hc-sub">
                    {cp.api.db_label} · ping ~{cp.api.db_ping_ms ?? "—"} ms
                  </div>
                </div>
                <div className="pcs-hc">
                  <div className="pcs-hc-top">
                    <Zap className="pcs-hc-ic text-amber-600" />
                    <span className="pcs-dot pcs-dot--ok" />
                  </div>
                  <div className="pcs-hc-title">Pipeline</div>
                  <div className="pcs-hc-st">{cp.pipeline.running_jobs} đang chạy</div>
                  <div className="pcs-hc-sub">{cp.pipeline.tracked_jobs} job theo dõi (snapshot)</div>
                </div>
              </div>
            </section>

            <div className="pcs-grid">
              <div className="pcs-card">
                <div className="pcs-card-h">
                  <Mail className="size-4 text-slate-600" />
                  <span>Cấu hình SMTP</span>
                </div>
                <p className="pcs-card-note">
                  Form phản ánh giá trị hiện tại trên server. Chỉnh <code className="pcs-code">app/.env</code> rồi khởi động lại
                  API, hoặc đợi API lưu cấu hình.
                </p>
                <div className="pcs-form-stack">
                  <div className="pcs-field">
                    <Label>SMTP Host</Label>
                    <Input value={smtpHost} onChange={(e) => setSmtpHost(e.target.value)} readOnly className="pcs-input-readonly" />
                  </div>
                  <div className="pcs-inline2">
                    <div className="pcs-field">
                      <Label>Port</Label>
                      <Input value={smtpPort} readOnly className="pcs-input-readonly" />
                    </div>
                    <div className="pcs-field">
                      <Label>Bảo mật</Label>
                      <select className="pcs-select" value={smtpTls} disabled aria-label="TLS">
                        <option value="starttls">STARTTLS</option>
                        <option value="none">None</option>
                      </select>
                    </div>
                  </div>
                  <div className="pcs-field">
                    <Label>Username (đã set?)</Label>
                    <Input value={smtpUser} readOnly placeholder="Chưa cấu hình" className="pcs-input-readonly" />
                  </div>
                  <div className="pcs-field">
                    <Label>Sender / default from</Label>
                    <Input value={smtpSender} readOnly className="pcs-input-readonly" />
                  </div>
                  <div className="pcs-field">
                    <Label>Mật khẩu</Label>
                    <Input type="password" value={cp.smtp.password_set ? "••••••••••" : ""} readOnly className="pcs-input-readonly" />
                  </div>
                </div>
                <div className="pcs-row">
                  <span className={cn("pcs-badge", `pcs-badge--${cp.smtp.state}`)}>
                    {cp.smtp.state === "ok" ? "Kết nối cấu hình hợp lệ" : "Cần bổ sung user/pass hoặc host"}
                  </span>
                </div>
                {probeMsg ? (
                  <p className={cn("pcs-probe", probeMsg.ok ? "pcs-probe--ok" : "pcs-probe--fail")}>{probeMsg.text}</p>
                ) : null}
                <div className="pcs-actions-row">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    className="text-xs"
                    disabled={smtpProbe.isPending || !cp.smtp.host}
                    onClick={() => {
                      setProbeMsg(null)
                      smtpProbe.mutate(undefined, {
                        onSuccess: (r) => {
                          setProbeMsg({
                            ok: !!r.ok,
                            text: r.message || (r.ok ? "OK" : "Thất bại"),
                          })
                        },
                        onError: (e: unknown) => {
                          if (e && typeof e === "object" && "response" in e) {
                            const d = (e as { response?: { data?: { message?: string } } }).response?.data
                            if (d?.message) {
                              setProbeMsg({ ok: false, text: d.message })
                              return
                            }
                          }
                          setProbeMsg({
                            ok: false,
                            text: e instanceof Error ? e.message : "Lỗi kết nối",
                          })
                        },
                      })
                    }}
                  >
                    {smtpProbe.isPending ? <Loader2 className="size-3.5 animate-spin mr-1" /> : null}
                    Kiểm tra kết nối SMTP
                  </Button>
                  <Button type="button" size="sm" className="pcs-btn-primary text-xs" disabled title="Cần API ghi cấu hình">
                    Lưu thay đổi
                  </Button>
                </div>
              </div>

              <div className="pcs-card">
                <div className="pcs-card-h">
                  <Gauge className="size-4 text-slate-600" />
                  <span>Giới hạn upload</span>
                </div>
                <div className="pcs-form-stack">
                  <div className="pcs-field">
                    <Label>Max mỗi request (MB)</Label>
                    <Input readOnly className="pcs-input-readonly" value={String(cp.upload.max_mb)} />
                  </div>
                  <div className="pcs-field">
                    <Label>Định dạng cho phép</Label>
                    <div className="pcs-tags">
                      {cp.upload.allowed_ext.map((x) => (
                        <span key={x} className="pcs-tag">
                          {x}
                        </span>
                      ))}
                    </div>
                  </div>
                  <label className="pcs-toggle">
                    <input type="checkbox" checked={cp.flags.virus_scan_upload} readOnly disabled />
                    <span>Quét virus khi upload (FIAM_VIRUS_SCAN_UPLOAD)</span>
                  </label>
                </div>
                <Button type="button" size="sm" className="pcs-btn-primary text-xs mt-2" disabled title="Cần API ghi cấu hình">
                  Lưu thay đổi
                </Button>
              </div>

              <div className="pcs-card">
                <div className="pcs-card-h">
                  <Brain className="size-4 text-violet-600" />
                  <span>AI control</span>
                </div>
                <div className="pcs-form-stack">
                  <div className="pcs-inline2">
                    <div className="pcs-field">
                      <Label>Provider</Label>
                      <Input readOnly className="pcs-input-readonly" value={cp.ai.provider} />
                    </div>
                    <div className="pcs-field">
                      <Label>Model</Label>
                      <Input readOnly className="pcs-input-readonly" value={cp.ai.model} />
                    </div>
                  </div>
                  <div className="pcs-field">
                    <Label>API key</Label>
                    <Input readOnly className="pcs-input-readonly" value={cp.ai.api_key_configured ? "••••••••••••" : "(chưa cấu hình)"} />
                  </div>
                  <div className="pcs-field">
                    <Label>Chế độ (FIAM_AI_MODE)</Label>
                    <Input readOnly className="pcs-input-readonly" value={cp.ai.mode} />
                  </div>
                  <div>
                    <div className="pcs-bar-label">
                      <span>Sử dụng gợi ý hôm nay (audit AI job)</span>
                      <span>{cp.ai.usage_pct_hint}%</span>
                    </div>
                    <div className="pcs-bar">
                      <div className="pcs-bar-fill" style={{ width: `${cp.ai.usage_pct_hint}%` }} />
                    </div>
                  </div>
                  <div>
                    <div className="pcs-bar-label">
                      <span>Hạn mức tháng (ước lượng)</span>
                      <span>{cp.ai.monthly_quota_pct_hint}%</span>
                    </div>
                    <div className="pcs-bar pcs-bar--violet">
                      <div className="pcs-bar-fill" style={{ width: `${cp.ai.monthly_quota_pct_hint}%` }} />
                    </div>
                  </div>
                  <div className="pcs-stat-muted">Copilot / AI calls hôm nay (audit): {cp.ai.usage_jobs_today}</div>
                </div>
                <div className="pcs-actions-row">
                  <Button type="button" size="sm" variant="outline" className="text-xs" disabled title="Gọi provider thật — cần triển khai">
                    Kiểm tra kết nối AI
                  </Button>
                  <Button type="button" size="sm" className="pcs-btn-primary text-xs" disabled title="Cần API ghi cấu hình">
                    Lưu thay đổi
                  </Button>
                </div>
              </div>

              <div className="pcs-card">
                <div className="pcs-card-h">
                  <Timer className="size-4 text-slate-600" />
                  <span>Retention &amp; log</span>
                </div>
                <div className="pcs-form-stack">
                  <div className="pcs-field">
                    <Label>Audit log (ngày) — FIAM_AUDIT_RETENTION_DAYS</Label>
                    <Input readOnly value={String(cp.retention.audit_days)} className="pcs-input-readonly" />
                  </div>
                  <div className="pcs-field">
                    <Label>Job / pipeline log (ngày)</Label>
                    <Input readOnly value={String(cp.retention.job_log_days)} className="pcs-input-readonly" />
                  </div>
                  <div className="pcs-field">
                    <Label>Dọn mart cũ (ngày)</Label>
                    <Input readOnly value={String(cp.retention.mart_cleanup_days)} className="pcs-input-readonly" />
                  </div>
                  <p className="pcs-hint">
                    Job dọn dữ liệu thực tế cần worker/cron. Hiện chỉ hiển thị mục tiêu từ biến môi trường.
                  </p>
                </div>
                <Button type="button" size="sm" className="pcs-btn-primary text-xs" disabled title="Cần API ghi env hoặc bảng settings">
                  Lưu thay đổi
                </Button>
              </div>

              <div className="pcs-card">
                <div className="pcs-card-h">
                  <Database className="size-4 text-sky-600" />
                  <span>Backup &amp; recovery</span>
                </div>
                <div className="pcs-form-stack">
                  <label className="pcs-toggle">
                    <input type="checkbox" checked={cp.backup.auto} readOnly disabled />
                    <span>Tự động sao lưu (FIAM_BACKUP_AUTO)</span>
                  </label>
                  <div className="pcs-field">
                    <Label>Lịch gợi ý</Label>
                    <Input readOnly className="pcs-input-readonly" value={cp.backup.cron_hint} />
                  </div>
                  <div className="pcs-field">
                    <Label>Ghi chú backup gần nhất</Label>
                    <Input readOnly className="pcs-input-readonly" value={cp.backup.last_note || "—"} />
                  </div>
                </div>
                <div className="pcs-actions-row">
                  <Button type="button" size="sm" variant="destructive" className="text-xs" disabled title="Cần worker backup">
                    Tạo backup ngay
                  </Button>
                  <Button type="button" size="sm" variant="outline" className="text-xs" asChild>
                    <Link to="/platform/config/backup">Quản lý / hướng dẫn</Link>
                  </Button>
                </div>
              </div>

              <div className="pcs-card pcs-card--danger">
                <div className="pcs-card-h">
                  <ShieldAlert className="size-4 text-red-600" />
                  <span>Danger zone</span>
                </div>
                <p className="pcs-card-note text-red-900/80">Thao tác có thể ảnh hưởng toàn tenant — cần API + xác nhận.</p>
                <div className="pcs-danger-list">
                  <div className="pcs-danger-row">
                    <span>Rebuild tất cả marts</span>
                    <Button type="button" size="sm" variant="destructive" className="text-xs" disabled>
                      REBUILD
                    </Button>
                  </div>
                  <div className="pcs-danger-row">
                    <span>Clear cache ứng dụng</span>
                    <Button type="button" size="sm" variant="destructive" className="text-xs" disabled>
                      CLEAR
                    </Button>
                  </div>
                  <div className="pcs-danger-row">
                    <span>Purge log cũ (theo retention)</span>
                    <Button type="button" size="sm" variant="destructive" className="text-xs" disabled>
                      PURGE
                    </Button>
                  </div>
                  <label className="pcs-toggle">
                    <input type="checkbox" checked={cp.flags.maintenance_mode} readOnly disabled />
                    <span>Maintenance mode (FIAM_MAINTENANCE_MODE)</span>
                  </label>
                  <label className="pcs-toggle">
                    <input type="checkbox" checked={cp.flags.disable_signup} readOnly disabled />
                    <span>Tắt đăng ký / tạo tenant công khai (FIAM_DISABLE_SIGNUP)</span>
                  </label>
                </div>
              </div>
            </div>

            <footer className="pcs-footer">
              <Server className="size-4 text-slate-500 shrink-0" />
              <div className="pcs-footer-inner">
                <span>App v{cp.runtime.app_version}</span>
                <span>·</span>
                <span>{cp.runtime.environment}</span>
                <span>·</span>
                <span>Python {cp.runtime.python_version}</span>
                <span>·</span>
                <span>{cp.runtime.timezone}</span>
                <span>·</span>
                <span className="pcs-footer-live">
                  <span className="pcs-foot-dot" />
                  API snapshot
                </span>
              </div>
              <Link className="pcs-footer-link" to="/platform/config/system">
                Vận hành &amp; cấu hình →
              </Link>
            </footer>
          </>
        ) : null}
      </div>
    </ErpWorkbenchShell>
  )
}
