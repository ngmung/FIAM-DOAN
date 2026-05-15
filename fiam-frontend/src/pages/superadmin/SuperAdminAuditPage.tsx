import { Link, Navigate } from "react-router-dom"
import { useMemo, useState, useCallback, useEffect } from "react"
import {
  Loader2,
  RefreshCw,
  Activity,
  Shield,
  FileDown,
  Filter,
  X,
  LogIn,
  Database,
  KeyRound,
  AlertTriangle,
  GitBranch,
  Cog,
  ChevronRight,
} from "lucide-react"
import {
  ResponsiveContainer,
  LineChart,
  Line,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from "recharts"
import { ErpWorkbenchShell, ErpContentCard } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useAuthStore } from "@/stores/authStore"
import { getPostLoginPath } from "@/lib/postLoginRedirect"
import { useSystemAuditLog } from "@/hooks/useSuperAdmin"
import { cn } from "@/lib/utils"
import type { AuditEventCategory, AuditSeverity, SystemAuditRow } from "@/services/systemAdmin.service"
import "./SuperAdminAuditPage.css"

const CATEGORY_ORDER: AuditEventCategory[] = [
  "auth",
  "data",
  "permission",
  "security",
  "pipeline",
  "system",
]

const CATEGORY_META: Record<
  AuditEventCategory,
  { label: string; short: string; color: string; Icon: typeof LogIn }
> = {
  auth: { label: "Auth / Đăng nhập", short: "AUTH", color: "#059669", Icon: LogIn },
  data: { label: "Dữ liệu", short: "DATA", color: "#ca8a04", Icon: Database },
  permission: { label: "Quyền hạn", short: "PERM", color: "#ea580c", Icon: KeyRound },
  security: { label: "Security", short: "SEC", color: "#dc2626", Icon: Shield },
  pipeline: { label: "Pipeline / AI job", short: "PIPE", color: "#2563eb", Icon: GitBranch },
  system: { label: "Hệ thống", short: "SYS", color: "#64748b", Icon: Cog },
}

function parseTs(iso: string | null | undefined): number {
  if (!iso) return NaN
  const t = new Date(iso).getTime()
  return Number.isNaN(t) ? NaN : t
}

function startOfTodayMs() {
  const d = new Date()
  d.setHours(0, 0, 0, 0)
  return d.getTime()
}

function withinRange(iso: string | null | undefined, preset: "24h" | "7d" | "30d" | "all"): boolean {
  if (preset === "all") return true
  const t = parseTs(iso)
  if (Number.isNaN(t)) return true
  const now = Date.now()
  const h =
    preset === "24h" ? 24 : preset === "7d" ? 24 * 7 : 24 * 30
  return now - t <= h * 3600 * 1000
}

function normalizeCategory(c: string | undefined): AuditEventCategory {
  const k = (c || "system").toLowerCase()
  if (CATEGORY_ORDER.includes(k as AuditEventCategory)) return k as AuditEventCategory
  return "system"
}

function SeverityBadge({ s }: { s: AuditSeverity | string | undefined }) {
  const v = (s || "info").toLowerCase()
  const cls =
    v === "critical"
      ? "aud-sev aud-sev--crit"
      : v === "warning"
        ? "aud-sev aud-sev--warn"
        : "aud-sev aud-sev--info"
  const label = v === "critical" ? "CRITICAL" : v === "warning" ? "WARNING" : "INFO"
  return <span className={cls}>{label}</span>
}

function ResultBadge({ r }: { r: string | undefined }) {
  const ok = (r || "success").toLowerCase() !== "failure"
  return (
    <span className={ok ? "aud-res aud-res--ok" : "aud-res aud-res--fail"}>
      {ok ? "Thành công" : "Thất bại"}
    </span>
  )
}

function CategoryCell({ c }: { c: AuditEventCategory }) {
  const m = CATEGORY_META[c]
  const Icon = m.Icon
  return (
    <span className="aud-cat" style={{ borderLeftColor: m.color }}>
      <Icon className="aud-cat-icon" style={{ color: m.color }} />
      <span className="aud-cat-txt">{m.short}</span>
    </span>
  )
}

function formatDetailSnippet(detail: string | null | undefined, max = 120): string {
  if (!detail) return "—"
  const t = detail.trim()
  if (t.length <= max) return t
  return `${t.slice(0, max)}…`
}

function tryPrettyJson(detail: string | null | undefined): string {
  if (!detail) return ""
  const s = detail.trim()
  if (!s.startsWith("{") && !s.startsWith("[")) return detail
  try {
    return JSON.stringify(JSON.parse(s), null, 2)
  } catch {
    return detail
  }
}

type SecurityAlert = {
  id: string
  title: string
  subtitle: string
  severity: "warning" | "critical"
}

function buildSecurityAlerts(rows: SystemAuditRow[]): SecurityAlert[] {
  const out: SecurityAlert[] = []
  const byIp = new Map<string, SystemAuditRow[]>()
  for (const r of rows) {
    if (normalizeCategory(r.event_category) !== "auth") continue
    if ((r.result || "").toLowerCase() !== "failure") continue
    const ip = (r.ip || "").trim()
    if (!ip) continue
    const list = byIp.get(ip) || []
    list.push(r)
    byIp.set(ip, list)
  }
  for (const [ip, list] of byIp) {
    if (list.length >= 3) {
      const latest = list.reduce((a, b) => (parseTs(a.created_at) > parseTs(b.created_at) ? a : b))
      out.push({
        id: `fail-ip-${ip}`,
        title: `${list.length} lần đăng nhập thất bại cùng IP`,
        subtitle: `IP ${ip} · mới nhất ${latest.created_at?.replace("T", " ").slice(0, 19) ?? ""}`,
        severity: list.length >= 5 ? "critical" : "warning",
      })
    }
  }

  const permRecent = rows.filter(
    (r) =>
      withinRange(r.created_at, "24h") &&
      (normalizeCategory(r.event_category) === "permission" ||
        normalizeCategory(r.event_category) === "security")
  )
  if (permRecent.length >= 4) {
    out.push({
      id: "perm-spike",
      title: "Nhiều thay đổi quyền / tenant (24h)",
      subtitle: `${permRecent.length} sự kiện permission/security`,
      severity: "warning",
    })
  }

  const pipeByTenant = new Map<string, number>()
  for (const r of rows) {
    if (normalizeCategory(r.event_category) !== "pipeline") continue
    const tid = (r.tenant_id || "").trim()
    if (!tid) continue
    pipeByTenant.set(tid, (pipeByTenant.get(tid) || 0) + 1)
  }
  for (const [tid, n] of pipeByTenant) {
    if (n >= 6) {
      const name = rows.find((x) => x.tenant_id === tid)?.tenant_name
      out.push({
        id: `pipe-${tid}`,
        title: "Pipeline / job dày đặc trên một tenant",
        subtitle: `${name || tid}: ${n} sự kiện trong tập đang xem`,
        severity: "warning",
      })
    }
  }

  const risky = rows.filter(
    (r) =>
      normalizeCategory(r.event_category) === "security" &&
      /\b(delete|remove|lock|ban|purge)\b/i.test(r.action || "")
  )
  for (const r of risky.slice(0, 3)) {
    out.push({
      id: `risk-${r.id}`,
      title: "Sự kiện bảo mật / rủi ro cao",
      subtitle: `${r.action ?? "—"} · ${r.tenant_name || r.tenant_id || "—"}`,
      severity: "critical",
    })
  }

  const seen = new Set<string>()
  return out.filter((a) => {
    if (seen.has(a.id)) return false
    seen.add(a.id)
    return true
  }).slice(0, 8)
}

function downloadAuditCsv(rows: SystemAuditRow[]) {
  const headers = [
    "id",
    "created_at",
    "username",
    "action",
    "category",
    "severity",
    "result",
    "tenant_id",
    "tenant_name",
    "ip",
    "detail",
  ]
  const esc = (v: string) => `"${v.replace(/"/g, '""')}"`
  const lines = [
    headers.join(","),
    ...rows.map((r) =>
      [
        r.id,
        r.created_at ?? "",
        r.username ?? "",
        r.action ?? "",
        r.event_category ?? "",
        r.severity ?? "",
        r.result ?? "",
        r.tenant_id ?? "",
        r.tenant_name ?? "",
        r.ip ?? "",
        r.detail ?? "",
      ]
        .map((x) => esc(String(x)))
        .join(",")
    ),
  ]
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8" })
  const url = URL.createObjectURL(blob)
  const a = document.createElement("a")
  a.href = url
  a.download = `fiam-audit-${new Date().toISOString().slice(0, 10)}.csv`
  a.click()
  URL.revokeObjectURL(url)
}

export default function SuperAdminAuditPage() {
  const role = useAuthStore((s) => s.user?.role)
  const { data, isPending, isError, error, refetch, isFetching, dataUpdatedAt } = useSystemAuditLog()
  const [q, setQ] = useState("")
  const [range, setRange] = useState<"24h" | "7d" | "30d" | "all">("7d")
  const [catFilter, setCatFilter] = useState<string>("all")
  const [sevFilter, setSevFilter] = useState<string>("all")
  const [tenantFilter, setTenantFilter] = useState<string>("all")
  const [selected, setSelected] = useState<SystemAuditRow | null>(null)
  const [showJson, setShowJson] = useState(false)

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSelected(null)
    }
    window.addEventListener("keydown", h)
    return () => window.removeEventListener("keydown", h)
  }, [])

  if (role !== "SuperAdmin") {
    return <Navigate to={getPostLoginPath(role)} replace />
  }

  const rawRows = data?.data ?? []
  const hint = data?.hint

  const filtered = useMemo(() => {
    const qq = q.trim().toLowerCase()
    return rawRows.filter((r) => {
      if (!withinRange(r.created_at, range)) return false
      const cat = normalizeCategory(r.event_category)
      if (catFilter !== "all" && cat !== catFilter) return false
      const sev = (r.severity || "info").toLowerCase()
      if (sevFilter !== "all" && sev !== sevFilter) return false
      if (tenantFilter !== "all") {
        const tid = (r.tenant_id || "").trim()
        if (tid !== tenantFilter) return false
      }
      if (!qq) return true
      const blob = [
        r.username,
        r.action,
        r.detail,
        r.tenant_id,
        r.tenant_name,
        r.ip,
        r.event_category,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
      return blob.includes(qq)
    })
  }, [rawRows, q, range, catFilter, sevFilter, tenantFilter])

  const tenantOptions = useMemo(() => {
    const m = new Map<string, string>()
    for (const r of rawRows) {
      const id = (r.tenant_id || "").trim()
      if (!id) continue
      const name = (r.tenant_name || "").trim()
      if (!m.has(id)) m.set(id, name || id)
    }
    return [...m.entries()].sort((a, b) => a[1].localeCompare(b[1], "vi"))
  }, [rawRows])

  const kpis = useMemo(() => {
    const total = filtered.length
    const authOk = filtered.filter(
      (r) => normalizeCategory(r.event_category) === "auth" && (r.result || "").toLowerCase() !== "failure"
    ).length
    const authFail = filtered.filter(
      (r) => normalizeCategory(r.event_category) === "auth" && (r.result || "").toLowerCase() === "failure"
    ).length
    const critical = filtered.filter((r) => (r.severity || "").toLowerCase() === "critical").length
    const perm = filtered.filter((r) => normalizeCategory(r.event_category) === "permission").length

    const t0 = startOfTodayMs()
    const todayCount = filtered.filter((r) => {
      const x = parseTs(r.created_at)
      return !Number.isNaN(x) && x >= t0
    }).length

    const failIps = new Set<string>()
    for (const r of filtered) {
      if (normalizeCategory(r.event_category) === "auth" && (r.result || "").toLowerCase() === "failure" && r.ip) {
        failIps.add(r.ip)
      }
    }

    return {
      total,
      todayCount,
      authOk,
      authFail,
      critical,
      perm,
      suspiciousIpCount: failIps.size,
    }
  }, [filtered])

  const alerts = useMemo(() => buildSecurityAlerts(filtered), [filtered])

  const activitySeries = useMemo(() => {
    const now = new Date()
    if (range === "24h") {
      const buckets: { label: string; total: number; critical: number }[] = []
      for (let h = 0; h < 24; h += 4) {
        const label = `${String(h).padStart(2, "0")}:00`
        const startH = new Date(now)
        startH.setHours(h, 0, 0, 0)
        const endH = new Date(startH)
        endH.setHours(h + 4, 0, 0, 0)
        let total = 0
        let critical = 0
        for (const r of filtered) {
          const t = parseTs(r.created_at)
          if (Number.isNaN(t) || t < startH.getTime() || t >= endH.getTime()) continue
          total++
          if ((r.severity || "").toLowerCase() === "critical") critical++
        }
        buckets.push({ label, total, critical })
      }
      return buckets
    }

    const nDays = range === "7d" ? 7 : range === "30d" ? 30 : range === "all" ? 14 : 7
    const labels: { key: string; label: string }[] = []
    for (let i = nDays - 1; i >= 0; i--) {
      const d = new Date(now)
      d.setDate(d.getDate() - i)
      const key = d.toISOString().slice(0, 10)
      const label = `${d.getDate()}/${d.getMonth() + 1}`
      labels.push({ key, label })
    }

    return labels.map(({ key, label }) => {
      let total = 0
      let critical = 0
      for (const r of filtered) {
        const ca = r.created_at || ""
        if (!ca.startsWith(key)) continue
        total++
        if ((r.severity || "").toLowerCase() === "critical") critical++
      }
      return { label, total, critical }
    })
  }, [filtered, range])

  const pieData = useMemo(() => {
    const counts: Record<string, number> = {}
    for (const k of CATEGORY_ORDER) counts[k] = 0
    for (const r of filtered) {
      const c = normalizeCategory(r.event_category)
      counts[c] = (counts[c] || 0) + 1
    }
    return CATEGORY_ORDER.filter((k) => counts[k] > 0).map((k) => ({
      name: CATEGORY_META[k].label,
      value: counts[k],
      key: k,
    }))
  }, [filtered])

  const topIps = useMemo(() => {
    const m = new Map<string, number>()
    for (const r of filtered) {
      const ip = (r.ip || "").trim()
      if (!ip) continue
      m.set(ip, (m.get(ip) || 0) + 1)
    }
    return [...m.entries()].sort((a, b) => b[1] - a[1]).slice(0, 6)
  }, [filtered])

  const liveFeed = useMemo(() => filtered.slice(0, 12), [filtered])

  const timelinePreview = useMemo(() => filtered.slice(0, 14), [filtered])

  const opsOk = kpis.critical === 0

  const onExport = useCallback(() => {
    downloadAuditCsv(filtered)
  }, [filtered])

  return (
    <ErpWorkbenchShell
      className="aud-shell"
      breadcrumbs={[{ label: "SuperAdmin" }, { label: "Nhật ký hệ thống" }]}
      title="Nhật ký hệ thống"
      subtitle="Security Operations view: phân loại sự kiện, mức độ rủi ro, cảnh báo gộp nhóm và chi tiết audit. IP/User-Agent cần middleware ghi JSON vào cột detail."
      actions={
        <div className="aud-actions">
          <span className={cn("aud-sys-pill", opsOk ? "aud-sys-pill--ok" : "aud-sys-pill--bad")}>
            <Activity className="size-3.5 shrink-0" />
            {opsOk ? "All systems operational" : "Có tín hiệu cần xem"}
          </span>
          <Button type="button" variant="outline" size="sm" className="text-xs aud-btn-outline" asChild>
            <Link to="/platform/overview">Tổng quan</Link>
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="text-xs gap-1"
            disabled={isPending}
            onClick={() => void refetch()}
          >
            {isFetching ? <Loader2 className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />}
            Làm mới
          </Button>
          <Button
            type="button"
            size="sm"
            className="aud-btn-export text-xs gap-1"
            disabled={filtered.length === 0}
            onClick={onExport}
          >
            <FileDown className="size-3.5" />
            Xuất CSV
          </Button>
        </div>
      }
    >
      <div className="aud-page">
        {hint ? (
          <ErpContentCard className="aud-hint-card mb-3">
            <p className="text-sm text-amber-950">{hint}</p>
          </ErpContentCard>
        ) : null}

        {isError ? (
          <ErpContentCard className="aud-err-card mb-3">
            <p className="text-sm text-red-900">{error instanceof Error ? error.message : "Lỗi"}</p>
          </ErpContentCard>
        ) : null}

        <p className="aud-refetch-note">
          <span className={cn("aud-live", isFetching && "aud-live--on")}>
            <span className="aud-live-dot" />
            LIVE
          </span>
          Cập nhật: {dataUpdatedAt ? new Date(dataUpdatedAt).toLocaleString("vi-VN") : "—"} · Tối đa 450 dòng gần nhất
        </p>

        <section className="aud-kpis">
          <div className="aud-kpi">
            <div className="aud-kpi-l">Tổng sự kiện (lọc)</div>
            <div className="aud-kpi-v">{kpis.total}</div>
            <div className="aud-kpi-s">Hôm nay (UTC+ locale): {kpis.todayCount}</div>
          </div>
          <div className="aud-kpi">
            <div className="aud-kpi-l">Đăng nhập OK</div>
            <div className="aud-kpi-v aud-kpi-v--green">{kpis.authOk}</div>
            <div className="aud-kpi-s">Nhóm Auth · kết quả thành công</div>
          </div>
          <div className="aud-kpi">
            <div className="aud-kpi-l">Đăng nhập thất bại</div>
            <div className="aud-kpi-v aud-kpi-v--amber">{kpis.authFail}</div>
            <div className="aud-kpi-s">
              {kpis.suspiciousIpCount > 0 ? `${kpis.suspiciousIpCount} IP có fail` : "Theo sự kiện đã phân loại"}
            </div>
          </div>
          <div className="aud-kpi">
            <div className="aud-kpi-l">Critical</div>
            <div className="aud-kpi-v aud-kpi-v--red">{kpis.critical}</div>
            <div className="aud-kpi-s">Severity CRITICAL trong tập lọc</div>
          </div>
          <div className="aud-kpi">
            <div className="aud-kpi-l">Thay đổi quyền</div>
            <div className="aud-kpi-v">{kpis.perm}</div>
            <div className="aud-kpi-s">Vai trò / tenant / duyệt</div>
          </div>
        </section>

        <section className="aud-live-block">
          <div className="aud-live-head">
            <h3 className="aud-h3">Luồng sự kiện (live feed)</h3>
            <span className="aud-chip">
              <Filter className="size-3" /> Theo bộ lọc hiện tại
            </span>
          </div>
          <div className="aud-live-grid">
            {liveFeed.length === 0 ? (
              <p className="aud-muted">Không có sự kiện trong phạm vi lọc.</p>
            ) : (
              liveFeed.map((r) => {
                const cat = normalizeCategory(r.event_category)
                const col = CATEGORY_META[cat].color
                return (
                  <button
                    key={`live-${r.id}`}
                    type="button"
                    className="aud-live-card"
                    onClick={() => {
                      setSelected(r)
                      setShowJson(false)
                    }}
                  >
                    <span className="aud-live-dotline" style={{ background: col }} />
                    <div className="aud-live-card-body">
                      <div className="aud-live-line1">
                        <span className="aud-live-cat" style={{ color: col }}>
                          {CATEGORY_META[cat].short}
                        </span>
                        <span className="aud-live-action">{(r.action || "—").toUpperCase()}</span>
                      </div>
                      <div className="aud-live-line2">
                        {r.username ?? "—"} · {r.tenant_name || r.tenant_id || "—"}
                      </div>
                      <div className="aud-live-time">
                        {r.created_at?.replace("T", " ").slice(0, 19) ?? "—"}
                      </div>
                    </div>
                    <ChevronRight className="aud-live-go size-4 text-slate-300" />
                  </button>
                )
              })
            )}
          </div>
        </section>

        {alerts.length > 0 ? (
          <section className="aud-alerts">
            <div className="aud-alerts-head">
              <AlertTriangle className="size-4 text-amber-600" />
              <h3 className="aud-h3">Cảnh báo an toàn (heuristic)</h3>
            </div>
            <div className="aud-alert-row">
              {alerts.map((a) => (
                <div
                  key={a.id}
                  className={cn("aud-alert-card", a.severity === "critical" ? "aud-alert-card--crit" : "")}
                >
                  <div className="aud-alert-title">{a.title}</div>
                  <div className="aud-alert-sub">{a.subtitle}</div>
                </div>
              ))}
            </div>
          </section>
        ) : null}

        <div className="aud-controls">
          <Input
            className="aud-search"
            placeholder="Tìm user, action, tenant, IP, chi tiết…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <select className="aud-select" value={range} onChange={(e) => setRange(e.target.value as typeof range)}>
            <option value="24h">24 giờ qua</option>
            <option value="7d">7 ngày qua</option>
            <option value="30d">30 ngày qua</option>
            <option value="all">Tất cả (tối đa API)</option>
          </select>
          <select className="aud-select" value={catFilter} onChange={(e) => setCatFilter(e.target.value)}>
            <option value="all">Loại: Tất cả</option>
            {CATEGORY_ORDER.map((k) => (
              <option key={k} value={k}>
                {CATEGORY_META[k].label}
              </option>
            ))}
          </select>
          <select className="aud-select" value={sevFilter} onChange={(e) => setSevFilter(e.target.value)}>
            <option value="all">Severity: Tất cả</option>
            <option value="info">INFO</option>
            <option value="warning">WARNING</option>
            <option value="critical">CRITICAL</option>
          </select>
          <select className="aud-select" value={tenantFilter} onChange={(e) => setTenantFilter(e.target.value)}>
            <option value="all">Tenant: Tất cả</option>
            {tenantOptions.map(([id, name]) => (
              <option key={id} value={id}>
                {name} ({id})
              </option>
            ))}
          </select>
        </div>

        <div className="aud-main-grid">
          <ErpContentCard className="aud-card aud-card--table" title="Danh sách sự kiện">
            <div className="aud-table-wrap">
              <table className="aud-table">
                <thead>
                  <tr>
                    <th className="aud-th-icon" />
                    <th>Thời gian</th>
                    <th>Người dùng</th>
                    <th>Tenant</th>
                    <th>Loại</th>
                    <th>Hành động</th>
                    <th>IP</th>
                    <th>Severity</th>
                    <th>Kết quả</th>
                  </tr>
                </thead>
                <tbody>
                  {isPending && rawRows.length === 0 ? (
                    <tr>
                      <td colSpan={9} className="aud-empty">
                        <Loader2 className="inline size-5 animate-spin mr-2 align-middle" /> Đang tải…
                      </td>
                    </tr>
                  ) : filtered.length === 0 ? (
                    <tr>
                      <td colSpan={9} className="aud-empty">
                        Không có bản ghi khớp bộ lọc.
                      </td>
                    </tr>
                  ) : (
                    filtered.map((r) => {
                      const cat = normalizeCategory(r.event_category)
                      const active = selected?.id === r.id
                      return (
                        <tr
                          key={r.id}
                          className={cn("aud-tr", active && "aud-tr--active")}
                          onClick={() => {
                            setSelected(r)
                            setShowJson(false)
                          }}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") {
                              setSelected(r)
                              setShowJson(false)
                            }
                          }}
                          role="button"
                          tabIndex={0}
                        >
                          <td>
                            <span className="aud-icon-dot" style={{ background: CATEGORY_META[cat].color }} />
                          </td>
                          <td className="aud-mono aud-nowrap">{r.created_at?.replace("T", " ").slice(0, 19) ?? "—"}</td>
                          <td className="aud-mono text-xs">{r.username ?? "—"}</td>
                          <td className="text-xs">
                            <div className="aud-tenant-name">{r.tenant_name || "—"}</div>
                            <div className="aud-tenant-id">{r.tenant_id || ""}</div>
                          </td>
                          <td>
                            <CategoryCell c={cat} />
                          </td>
                          <td className="aud-action">{r.action ?? "—"}</td>
                          <td className="aud-mono text-xs text-slate-500">{r.ip || "—"}</td>
                          <td>
                            <SeverityBadge s={r.severity} />
                          </td>
                          <td>
                            <ResultBadge r={r.result} />
                          </td>
                        </tr>
                      )
                    })
                  )}
                </tbody>
              </table>
            </div>
          </ErpContentCard>

          <aside className="aud-side">
            <ErpContentCard className="aud-card" title="Hoạt động theo thời gian">
              <div className="aud-chart-h">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={activitySeries} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                    <XAxis dataKey="label" tick={{ fontSize: 9 }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 9 }} width={22} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 10 }} />
                    <Line type="monotone" dataKey="total" name="Tổng" stroke="#6366f1" strokeWidth={2} dot={false} />
                    <Line
                      type="monotone"
                      dataKey="critical"
                      name="Critical"
                      stroke="#dc2626"
                      strokeWidth={2}
                      dot={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </ErpContentCard>

            <ErpContentCard className="aud-card" title="Top IP (trong lọc)">
              {topIps.length === 0 ? (
                <p className="aud-muted text-xs">Chưa có IP — bổ sung trong JSON detail.</p>
              ) : (
                <ul className="aud-ip-list">
                  {topIps.map(([ip, n]) => (
                    <li key={ip}>
                      <code>{ip}</code>
                      <span>{n}</span>
                    </li>
                  ))}
                </ul>
              )}
            </ErpContentCard>

            <ErpContentCard className="aud-card" title="Phân loại sự kiện">
              <div className="aud-pie-h">
                {pieData.length === 0 ? (
                  <p className="aud-muted text-xs">Không đủ dữ liệu.</p>
                ) : (
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={pieData as { name: string; value: number }[]}
                        dataKey="value"
                        nameKey="name"
                        cx="50%"
                        cy="50%"
                        innerRadius={44}
                        outerRadius={62}
                        paddingAngle={2}
                      >
                        {pieData.map((entry) => (
                          <Cell key={entry.key} fill={CATEGORY_META[entry.key as AuditEventCategory].color} />
                        ))}
                      </Pie>
                      <Tooltip />
                      <Legend wrapperStyle={{ fontSize: 10 }} />
                    </PieChart>
                  </ResponsiveContainer>
                )}
              </div>
            </ErpContentCard>
          </aside>
        </div>

        <ErpContentCard className="aud-card aud-timeline-card" title="Timeline chi tiết (mẫu)">
          <p className="aud-timeline-hint">Chuỗi thời gian từ tập đang lọc — bấm dòng để mở chi tiết bên phải.</p>
          <ol className="aud-timeline">
            {timelinePreview.length === 0 ? (
              <li className="aud-muted">Không có sự kiện.</li>
            ) : (
              timelinePreview.map((r) => {
                const t = r.created_at?.slice(11, 16) ?? "—"
                return (
                  <li key={`tl-${r.id}`}>
                    <span className="aud-tl-time">{t}</span>
                    <span className="aud-tl-action">{(r.action || "—").toUpperCase()}</span>
                    <span className="aud-tl-meta">
                      {r.username} · {r.tenant_name || r.tenant_id || "—"}
                    </span>
                  </li>
                )
              })
            )}
          </ol>
        </ErpContentCard>
      </div>

      {selected ? (
        <>
          <button
            type="button"
            className="aud-backdrop"
            aria-label="Đóng chi tiết"
            onClick={() => setSelected(null)}
          />
          <aside className="aud-drawer">
            <div className="aud-drawer-head">
              <div>
                <SeverityBadge s={selected.severity} />
                <h4 className="aud-drawer-title">{(selected.action || "Sự kiện").toUpperCase()}</h4>
                <p className="aud-drawer-sub">
                  #{selected.id} · {selected.created_at?.replace("T", " ") ?? "—"}
                </p>
              </div>
              <Button type="button" variant="ghost" size="sm" className="aud-close" onClick={() => setSelected(null)}>
                <X className="size-4" />
              </Button>
            </div>
            <dl className="aud-dl">
              <dt>User</dt>
              <dd>{selected.username ?? "—"}</dd>
              <dt>Role (từ JSON)</dt>
              <dd>{selected.role_hint || "—"}</dd>
              <dt>Tenant</dt>
              <dd>
                {selected.tenant_name || "—"}{" "}
                {selected.tenant_id ? (
                  <span className="aud-mono text-slate-500">({selected.tenant_id})</span>
                ) : null}
              </dd>
              <dt>IP</dt>
              <dd className="aud-mono">{selected.ip || "—"}</dd>
              <dt>User-Agent</dt>
              <dd className="aud-ua">{selected.user_agent || "—"}</dd>
              <dt>Loại / Severity / Kết quả</dt>
              <dd>
                <CategoryCell c={normalizeCategory(selected.event_category)} />{" "}
                <SeverityBadge s={selected.severity} /> <ResultBadge r={selected.result} />
              </dd>
              <dt>Chi tiết</dt>
              <dd className="aud-detail-snippet">{formatDetailSnippet(selected.detail, 400)}</dd>
            </dl>
            <div className="aud-drawer-actions">
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="text-xs"
                onClick={() => setShowJson((v) => !v)}
              >
                {showJson ? "Ẩn JSON" : "Xem JSON payload"}
              </Button>
              <Button type="button" size="sm" className="aud-btn-export text-xs" asChild>
                <Link to="/platform/pipeline">Pipeline</Link>
              </Button>
            </div>
            {showJson ? (
              <pre className="aud-json">{tryPrettyJson(selected.detail) || "—"}</pre>
            ) : null}
          </aside>
        </>
      ) : null}
    </ErpWorkbenchShell>
  )
}
