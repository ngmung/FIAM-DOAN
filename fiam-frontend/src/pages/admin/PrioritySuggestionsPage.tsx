import { useMemo, useState } from "react"
import { Link } from "react-router-dom"
import {
  Bot,
  Building2,
  ClipboardList,
  History,
  LayoutDashboard,
  Loader2,
  Mail,
  Send,
  Sparkles,
  UserPlus,
} from "lucide-react"
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import {
  useAIInsight,
  useCreateCustomTask,
  useCreateRecoveryTasks,
} from "@/hooks/useDashboard"
import type { PrioritySuggestionsStudio, PriorityStudioAction } from "@/types/dashboard"
import { cn } from "@/lib/utils"
import { dashboardService } from "@/services/dashboard.service"

function formatTimeVi(iso: string) {
  try {
    const d = new Date(iso)
    if (Number.isNaN(d.getTime())) return "—"
    return d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })
  } catch {
    return "—"
  }
}

function themeCardCls(theme: PriorityStudioAction["theme"]) {
  switch (theme) {
    case "danger":
      return "border-rose-200/90 bg-gradient-to-b from-rose-50/80 to-white shadow-[0_2px_20px_-10px_rgba(225,29,72,.25)]"
    case "warning":
      return "border-amber-200/90 bg-gradient-to-b from-amber-50/70 to-white shadow-[0_2px_16px_-8px_rgba(245,158,11,.2)]"
    case "success":
      return "border-emerald-200/90 bg-gradient-to-b from-emerald-50/70 to-white shadow-[0_2px_16px_-8px_rgba(16,185,129,.18)]"
    default:
      return "border-sky-200/90 bg-gradient-to-b from-sky-50/60 to-white shadow-[0_2px_16px_-8px_rgba(14,165,233,.15)]"
  }
}

function themeBadge(theme: PriorityStudioAction["theme"]) {
  switch (theme) {
    case "danger":
      return "bg-rose-600 text-white"
    case "warning":
      return "bg-amber-500 text-white"
    case "success":
      return "bg-emerald-600 text-white"
    default:
      return "bg-sky-600 text-white"
  }
}

function priorityStripBadge(code: string) {
  const u = code.toUpperCase()
  if (u === "CAO") return "bg-rose-600 text-white border-rose-700"
  if (u === "TB") return "bg-amber-500 text-white border-amber-600"
  return "bg-emerald-600 text-white border-emerald-700"
}

const emptyStudio: PrioritySuggestionsStudio = {
  meta: {
    mart_filename: null,
    cycle_days: 30,
    engine_label: "AI Insight Engine",
    server_time_iso: "",
  },
  status_strip: {
    ai_confidence_pct: 0,
    priority_level: "THAP",
    expected_impact_bn: 0,
    expected_impact_label: "—",
  },
  insight_title: "",
  detection_bullets: [],
  assessment_bullets: [],
  assessment_accounts: [],
  forecast_14d: [],
  priority_actions: [],
  influence_factors: [],
  sidebar: {
    today_focus: [],
    impact_metrics: [],
    top_accounts: [],
    summary_checklist: [],
  },
  root_cause: "",
}

export default function PrioritySuggestionsPage() {
  const { data: insight, isLoading, isPending, isError } = useAIInsight()
  const createTask = useCreateCustomTask()
  const recovery = useCreateRecoveryTasks()
  const [toast, setToast] = useState<string | null>(null)

  const ps = insight?.priority_studio ?? emptyStudio

  const chartData = useMemo(
    () =>
      (ps.forecast_14d ?? []).map((p) => ({
        ...p,
        name: p.label,
      })),
    [ps.forecast_14d]
  )

  const headline = insight?.title || ps.insight_title || "Gợi ý ưu tiên"

  const dispatchAction = (key: string) => {
    setToast(null)
    void dashboardService.logAiAction("priority_action_click", key, {
      page: "priority_suggestions",
      headline,
    })
    if (key === "create_tasks") {
      recovery.mutate(3, {
        onSuccess: (d) => setToast(`Đã tạo ${d.count} việc thu hồi — mở Việc cần làm.`),
        onError: () => setToast("Không tạo batch được — kiểm tra mart / đăng nhập."),
      })
      return
    }
    if (key === "assign_accountant") {
      createTask.mutate(
        {
          title: `[Ưu tiên] Rà soát bán chịu — ${headline}`,
          priority: insight?.severity === "Cao" ? "Cao" : "Trung bình",
          reason: ps.root_cause || headline,
          icon: "file-text",
        },
        {
          onSuccess: () => setToast("Đã giao việc cho kế toán (workspace)."),
          onError: () => setToast("Không giao được việc."),
        }
      )
      return
    }
    if (key === "batch_email") {
      void dashboardService.logAiAction("priority_batch_email", headline, {
        suggestions_count: (insight?.suggestions ?? ps.sidebar.summary_checklist).length,
      })
      const sub = encodeURIComponent(`[FIAM] Nhắc nợ — ${headline}`)
      const body = encodeURIComponent(
        (insight?.suggestions ?? ps.sidebar.summary_checklist).join("\n• ")
      )
      window.location.href = `mailto:?subject=${sub}&body=${body}`
      setToast("Đã mở email — điền người nhận.")
      return
    }
    if (key === "view_risk") {
      window.location.href = "/admin/risk-customers"
    }
  }

  if (isLoading || isPending) {
    return (
      <ErpWorkbenchShell
        breadcrumbs={[{ label: "Hành động", to: "/admin/actions/tasks" }, { label: "Gợi ý thu hồi" }]}
        title="Gợi ý ưu tiên"
        subtitle="Đồng bộ mart công ty — AI Insight Engine."
        constrainPage="max-w-[min(100%,96rem)]"
      >
        <div className="flex items-center justify-center py-24 text-slate-500 gap-2">
          <Loader2 className="w-5 h-5 animate-spin text-violet-600" />
          <span className="text-sm">Đang tải phân tích…</span>
        </div>
      </ErpWorkbenchShell>
    )
  }

  if (isError || !insight) {
    return (
      <ErpWorkbenchShell
        breadcrumbs={[{ label: "Hành động", to: "/admin/actions/tasks" }, { label: "Gợi ý thu hồi" }]}
        title="Gợi ý ưu tiên"
        subtitle="Không tải được dữ liệu."
        constrainPage="max-w-[min(100%,96rem)]"
      >
        <p className="text-sm text-rose-600">Lỗi tải /dashboard/ai-insight — thử đăng nhập lại.</p>
      </ErpWorkbenchShell>
    )
  }

  const conf = Math.min(100, Math.max(0, ps.status_strip.ai_confidence_pct || insight.ai_metrics?.confidence_pct || 0))

  return (
    <ErpWorkbenchShell
      breadcrumbs={[{ label: "Hành động", to: "/admin/actions/tasks" }, { label: "Gợi ý thu hồi" }]}
      title="Gợi ý ưu tiên"
      subtitle="AI Copilot cho thu hồi — dữ liệu mart công ty bạn đang đăng nhập."
      subtitleFullWidth
      constrainPage="max-w-[min(100%,96rem)]"
      actions={
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="text-xs font-semibold"
            onClick={() => window.alert("Lịch sử gợi ý — sẽ nối API audit khi triển khai.")}
          >
            <History className="w-3.5 h-3.5 mr-1" />
            Lịch sử gợi ý
          </Button>
          <Button type="button" size="sm" className="text-xs font-semibold" asChild>
            <Link to="/admin">
              <LayoutDashboard className="w-3.5 h-3.5 mr-1" />
              AI Command Center
            </Link>
          </Button>
        </div>
      }
    >
      <div className="space-y-5 pb-24">
        {toast ? (
          <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-100 rounded-lg px-3 py-2">
            {toast}
          </p>
        ) : null}

        {/* Status strip */}
        <div className="rounded-xl border border-violet-200/80 bg-gradient-to-r from-violet-50/95 via-white to-sky-50/50 p-4 shadow-sm ring-1 ring-violet-100/60">
          <div className="flex flex-col xl:flex-row xl:items-center xl:justify-between gap-4">
            <div className="flex gap-3 min-w-0">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-violet-600 to-blue-600 text-white shadow-md">
                <Sparkles className="w-5 h-5" />
              </div>
              <div className="min-w-0">
                <p className="text-sm font-bold text-violet-950 leading-snug">
                  AI phân tích lúc {formatTimeVi(ps.meta.server_time_iso)} · {ps.meta.engine_label}
                </p>
                <p className="text-[11px] text-slate-600 mt-1 leading-relaxed">
                  Dữ liệu cập nhật từ mart
                  {ps.meta.mart_filename ? (
                    <span className="font-mono font-medium text-slate-800"> {ps.meta.mart_filename}</span>
                  ) : (
                    " (chưa có file)"
                  )}{" "}
                  · Chu kỳ {ps.meta.cycle_days} ngày
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-4 shrink-0">
              <div className="min-w-[140px]">
                <p className="text-[10px] font-bold uppercase text-slate-500 mb-1">AI Confidence</p>
                <div className="h-2 rounded-full bg-slate-200 overflow-hidden">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-emerald-500 to-teal-500 transition-all"
                    style={{ width: `${conf}%` }}
                  />
                </div>
                <p className="text-xs font-semibold text-slate-800 mt-1">{conf}%</p>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-[10px] font-bold uppercase text-slate-500">Ưu tiên</span>
                <Badge className={cn("text-[10px] font-bold border", priorityStripBadge(ps.status_strip.priority_level))}>
                  {ps.status_strip.priority_level === "CAO"
                    ? "CAO"
                    : ps.status_strip.priority_level === "TB"
                      ? "TRUNG BÌNH"
                      : "THẤP"}
                </Badge>
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase text-slate-500">Tác động ước tính</p>
                <p className="text-sm font-bold text-emerald-700 tabular-nums">
                  {ps.status_strip.expected_impact_label}
                </p>
              </div>
              {insight.ai_metrics ? (
                <div className="text-[10px] text-slate-600 leading-tight">
                  <div>Risk hot: {insight.ai_metrics.risk_hot_rate_pct}%</div>
                  <div>Overdue ratio: {insight.ai_metrics.overdue_ratio_pct}%</div>
                </div>
              ) : null}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Main column */}
          <div className="lg:col-span-8 xl:col-span-9 space-y-5 min-w-0">
            <div className="rounded-2xl border border-slate-200/90 bg-white p-5 sm:p-6 shadow-[0_4px_32px_-12px_rgba(15,23,42,.1)]">
              <h2 className="text-lg font-bold text-slate-900 tracking-tight mb-4">{headline}</h2>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
                <section>
                  <p className="text-[10px] font-bold uppercase text-rose-700 tracking-wide mb-2">
                    AI phát hiện
                  </p>
                  <ul className="space-y-2 text-sm text-slate-800">
                    {(ps.detection_bullets?.length ? ps.detection_bullets : insight.detection_bullets ?? []).map(
                      (line) => (
                        <li key={line} className="flex gap-2">
                          <span className="text-rose-500 font-bold shrink-0">•</span>
                          <span>{line}</span>
                        </li>
                      )
                    )}
                  </ul>
                </section>
                <section>
                  <p className="text-[10px] font-bold uppercase text-indigo-800 tracking-wide mb-2">
                    AI đánh giá
                  </p>
                  <ol className="space-y-2 text-sm text-slate-800 list-decimal pl-4">
                    {ps.assessment_accounts.map((a) => (
                      <li key={a.customer_id ?? a.name}>
                        <span className="font-semibold">{a.name}</span>{" "}
                        <span className="text-rose-700 font-medium tabular-nums">{a.display}</span>
                      </li>
                    ))}
                  </ol>
                  <ul className="mt-3 space-y-1.5 text-xs text-slate-600">
                    {(ps.assessment_bullets?.length ? ps.assessment_bullets : insight.assessment_bullets ?? []).map(
                      (line) => (
                        <li key={line}>→ {line}</li>
                      )
                    )}
                  </ul>
                  {insight.main_message_html ? (
                    <div
                      className="mt-3 text-xs text-slate-700 leading-relaxed border-l-2 border-violet-200 pl-2"
                      dangerouslySetInnerHTML={{ __html: insight.main_message_html }}
                    />
                  ) : insight.main_message ? (
                    <p className="mt-3 text-xs text-slate-700 border-l-2 border-violet-200 pl-2">{insight.main_message}</p>
                  ) : null}
                </section>
                <section className="min-h-[200px]">
                  <p className="text-[10px] font-bold uppercase text-slate-600 tracking-wide mb-2">
                    Dự báo 14 ngày (dư nợ)
                  </p>
                  {chartData.length > 0 ? (
                    <div className="h-[200px] w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <LineChart data={chartData} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
                          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                          <XAxis dataKey="name" tick={{ fontSize: 10 }} stroke="#94a3b8" />
                          <YAxis
                            tick={{ fontSize: 10 }}
                            stroke="#94a3b8"
                            tickFormatter={(v) => `${Number(v).toFixed(1)}`}
                          />
                          <Tooltip
                            formatter={(value) => [
                              `${typeof value === "number" ? value.toFixed(2) : "—"} tỷ`,
                              "",
                            ]}
                            labelFormatter={(l) => String(l)}
                          />
                          <Legend wrapperStyle={{ fontSize: 11 }} />
                          <Line
                            type="monotone"
                            dataKey="current_bn"
                            name="Hiện tại"
                            stroke="#e11d48"
                            strokeWidth={2}
                            dot={{ r: 3 }}
                          />
                          <Line
                            type="monotone"
                            dataKey="forecast_bn"
                            name="Kịch bản"
                            stroke="#f97316"
                            strokeWidth={2}
                            strokeDasharray="5 4"
                            dot={{ r: 2 }}
                          />
                        </LineChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <p className="text-xs text-slate-500">Chưa đủ mart để vẽ đường dự báo.</p>
                  )}
                </section>
              </div>
            </div>

            <div>
              <p className="text-[10px] font-bold uppercase text-slate-500 tracking-wide mb-2">
                Gợi ý hành động ưu tiên
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {ps.priority_actions.map((card) => (
                  <div
                    key={card.rank}
                    className={cn(
                      "rounded-2xl border p-4 flex flex-col min-h-[200px]",
                      themeCardCls(card.theme)
                    )}
                  >
                    <div className="flex items-start justify-between gap-2 mb-2">
                      <span className={cn("text-[10px] font-bold px-2 py-0.5 rounded-full", themeBadge(card.theme))}>
                        Ưu tiên {card.rank}
                      </span>
                    </div>
                    <h3 className="text-sm font-bold text-slate-900 leading-snug mb-2">{card.title}</h3>
                    <ul className="text-xs text-slate-700 space-y-1.5 flex-1 leading-relaxed">
                      {card.body_lines.map((ln) => (
                        <li key={ln}>{ln}</li>
                      ))}
                    </ul>
                    <div className="mt-3 pt-3 border-t border-white/60 flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-slate-800">{card.impact}</span>
                      <Button
                        type="button"
                        size="sm"
                        variant={card.theme === "danger" ? "default" : "secondary"}
                        className="text-[10px] font-bold h-8"
                        disabled={recovery.isPending || createTask.isPending}
                        onClick={() => dispatchAction(card.action_key)}
                      >
                        {card.action_label}
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <p className="text-[10px] font-bold uppercase text-slate-500 tracking-wide mb-2">
                Yếu tố ảnh hưởng chính
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-5 gap-3">
                {ps.influence_factors.map((f) => (
                  <div
                    key={f.key}
                    className="rounded-xl border border-slate-200/90 bg-white p-3 shadow-sm hover:shadow-md transition-shadow"
                  >
                    <p className="text-xs font-bold text-slate-900 leading-snug">{f.title}</p>
                    <p className="text-[10px] text-slate-500 mt-1 leading-snug">{f.subtitle}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Sidebar */}
          <div className="lg:col-span-4 xl:col-span-3 space-y-4 min-w-0">
            <div className="rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm">
              <p className="text-[10px] font-bold uppercase text-violet-800 tracking-wide mb-2">Tập trung hôm nay</p>
              <ul className="space-y-2 text-xs text-slate-800">
                {ps.sidebar.today_focus.map((line) => (
                  <li key={line} className="flex gap-2">
                    <span className="text-violet-500 font-bold">•</span>
                    <span>{line}</span>
                  </li>
                ))}
              </ul>
            </div>
            <div className="rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm">
              <p className="text-[10px] font-bold uppercase text-slate-700 tracking-wide mb-2">
                Ước tính tác động AI
              </p>
              <div className="space-y-3">
                {ps.sidebar.impact_metrics.map((m) => (
                  <div key={m.label} className="border-b border-slate-100 pb-2 last:border-0 last:pb-0">
                    <div className="flex justify-between gap-2 text-xs">
                      <span className="text-slate-600 shrink">{m.label}</span>
                      <span className="font-bold text-slate-900 text-right tabular-nums">{m.value}</span>
                    </div>
                    {m.hint ? (
                      <p className="text-[10px] text-emerald-700 font-semibold mt-0.5">{m.hint}</p>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>
            <div className="rounded-2xl border border-slate-200/90 bg-white p-4 shadow-sm">
              <p className="text-[10px] font-bold uppercase text-rose-800 tracking-wide mb-2">
                Top tài khoản rủi ro
              </p>
              <ul className="space-y-3">
                {ps.sidebar.top_accounts.map((a) => (
                  <li key={a.customer_id + a.name} className="flex items-start justify-between gap-2 text-xs">
                    <div className="min-w-0">
                      <p className="font-bold text-slate-900 truncate">{a.name}</p>
                      <p className="text-slate-500 tabular-nums">{a.outstanding_bn.toFixed(2)} tỷ</p>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className="font-bold text-rose-700">{a.risk_score}</span>
                      <span className="w-6 h-6 rounded-full bg-rose-100 text-rose-800 text-[10px] font-bold flex items-center justify-center border border-rose-200">
                        {a.group}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
            <div className="rounded-2xl border border-violet-200/80 bg-violet-50/40 p-4 shadow-sm">
              <p className="text-[10px] font-bold uppercase text-violet-900 tracking-wide mb-2">
                Tóm tắt khuyến nghị
              </p>
              <ul className="space-y-2">
                {ps.sidebar.summary_checklist.map((s) => (
                  <li key={s} className="flex gap-2 text-xs text-slate-800">
                    <span className="text-emerald-600 font-bold">✓</span>
                    <span>{s}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>

        {/* Quick actions */}
        <div className="fixed bottom-0 left-0 right-0 z-40 border-t border-slate-200 bg-white/95 backdrop-blur-md shadow-[0_-4px_24px_-8px_rgba(15,23,42,.12)] pb-[env(safe-area-inset-bottom,0px)]">
          <div className="max-w-[min(100%,96rem)] mx-auto px-4 py-2 flex flex-wrap items-center justify-center gap-2 sm:gap-3">
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="text-[10px] sm:text-xs font-semibold h-8"
              onClick={() => dispatchAction("create_tasks")}
            >
              <ClipboardList className="w-3.5 h-3.5 mr-1" />
              Tạo việc
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="text-[10px] sm:text-xs font-semibold h-8"
              onClick={() => dispatchAction("assign_accountant")}
            >
              <UserPlus className="w-3.5 h-3.5 mr-1" />
              Giao thu nợ
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              className="text-[10px] sm:text-xs font-semibold h-8"
              onClick={() => dispatchAction("batch_email")}
            >
              <Mail className="w-3.5 h-3.5 mr-1" />
              Email batch
            </Button>
            <Button type="button" size="sm" variant="outline" className="text-[10px] sm:text-xs font-semibold h-8" asChild>
              <Link to="/admin/analytics/debt">
                <Building2 className="w-3.5 h-3.5 mr-1" />
                Báo cáo
              </Link>
            </Button>
            <Button type="button" size="sm" variant="outline" className="text-[10px] sm:text-xs font-semibold h-8" asChild>
              <Link to="/admin/risk-customers">Rủi ro</Link>
            </Button>
            <Button type="button" size="sm" className="text-[10px] sm:text-xs font-semibold h-8" asChild>
              <Link to="/admin/ai/copilot">
                <Bot className="w-3.5 h-3.5 mr-1" />
                Copilot
              </Link>
            </Button>
            <Button type="button" size="sm" variant="ghost" className="text-[10px] sm:text-xs h-8" asChild>
              <Link to="/admin/actions/tasks">
                <Send className="w-3.5 h-3.5 mr-1" />
                Việc
              </Link>
            </Button>
          </div>
        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
