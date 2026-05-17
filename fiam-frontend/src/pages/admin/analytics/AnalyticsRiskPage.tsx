import { Fragment, useCallback, useEffect, useMemo, useState } from "react"
import { Link } from "react-router-dom"
import {
  ChevronDown,
  Eye,
  Mail,
  AlertTriangle,
  Sparkles,
  UserRound,
  ClipboardList,
  BarChart2,
} from "lucide-react"
import apiClient from "@/lib/axios"
import { matchesVnSearch } from "@/lib/searchNormalize"
import { ErpWorkbenchShell } from "@/components/layout/ErpWorkbenchShell"
import { AnalysisStepTitle } from "@/components/analytics/AnalysisStepTitle"
import { AnalysisToolbar } from "@/components/analytics/AnalysisToolbar"
import { periodToMonths, type AnalysisPeriodLabel } from "@/components/analytics/analysisPeriod"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { useSHAPGlobal, useSHAPBeeswarm } from "@/hooks/useDashboard"
import SHAPGlobalBarChart from "@/components/dashboard/SHAPGlobalBarChart"
import SHAPBeeswarmPlot from "@/components/dashboard/SHAPBeeswarmPlot"

type Customer = {
  rank: number
  customer_id: string
  name: string
  total_sales: number
  total_payment: number
  outstanding: number
  risk_score: number
  risk_level: string
  suggestion: string
  hint: string
}

function levelBadge(level: string): { label: string; cls: string } {
  const u = level.toUpperCase()
  if (u === "HIGH" || u === "CRITICAL") return { label: "CRITICAL", cls: "bg-rose-100 text-rose-800 border-rose-200" }
  if (u === "MEDIUM") return { label: "HIGH", cls: "bg-orange-100 text-orange-900 border-orange-200" }
  if (u === "LOW") return { label: "MEDIUM", cls: "bg-emerald-100 text-emerald-900 border-emerald-200" }
  return { label: level, cls: "bg-slate-100 text-slate-700 border-slate-200" }
}

function groupDot(level: string): { g: string; cls: string } {
  const u = level.toUpperCase()
  if (u === "HIGH") return { g: "C", cls: "bg-rose-100 text-rose-700 border-rose-200" }
  if (u === "MEDIUM") return { g: "B", cls: "bg-cyan-50 text-cyan-800 border-cyan-200" }
  return { g: "A", cls: "bg-emerald-100 text-emerald-800 border-emerald-200" }
}

function MiniTrend({ bad }: { bad: boolean }) {
  const pts = Array.from({ length: 8 }, (_, i) => ({
    i,
    v: 50 + (bad ? i * 4 : -i * 3) + (i % 2) * 2,
  }))
  return (
    <svg width="56" height="28" className="shrink-0">
      <polyline
        fill="none"
        stroke={bad ? "#f43f5e" : "#10b981"}
        strokeWidth="2"
        points={pts.map((p, i) => `${4 + i * 7},${24 - p.v / 5}`).join(" ")}
      />
    </svg>
  )
}

export default function AnalyticsRiskPage() {
  const [customers, setCustomers] = useState<Customer[]>([])
  const [search, setSearch] = useState("")
  const [groupFilter, setGroupFilter] = useState("ALL")
  const [levelFilter, setLevelFilter] = useState("ALL")
  const [period, setPeriod] = useState<AnalysisPeriodLabel>("6 tháng gần nhất")
  const [expanded, setExpanded] = useState<string | null>(null)
  const [shapTab, setShapTab] = useState<"global" | "beeswarm">("global")

  const shapGlobal    = useSHAPGlobal()
  const shapBeeswarm  = useSHAPBeeswarm()

  useEffect(() => {
    apiClient
      .get("/dashboard/risk-customers")
      .then((res) => setCustomers(res.data?.data ?? []))
      .catch(() => setCustomers([]))
  }, [])

  const toggle = useCallback((id: string) => {
    setExpanded((e) => (e === id ? null : id))
  }, [])

  const filtered = useMemo(() => {
    let data = [...customers]
    if (search.trim()) {
      data = data.filter((c) =>
        matchesVnSearch(search, [c.name, c.customer_id, c.hint, c.suggestion])
      )
    }
    if (groupFilter !== "ALL") {
      const g = groupFilter
      data = data.filter((c) => groupDot(c.risk_level).g === g)
    }
    if (levelFilter !== "ALL") {
      data = data.filter((c) => c.risk_level.toUpperCase() === levelFilter)
    }
    data.sort((a, b) => b.risk_score - a.risk_score)
    return data
  }, [customers, search, groupFilter, levelFilter])

  const pageSize = 6
  const [page, setPage] = useState(1)
  const pageCount = Math.max(1, Math.ceil(filtered.length / pageSize))
  const currentPage = Math.min(page, pageCount)

  const pageRows = filtered.slice((currentPage - 1) * pageSize, currentPage * pageSize)
  const restAboveFirstPage = Math.max(0, filtered.length - pageSize)

  return (
    <ErpWorkbenchShell
      breadcrumbs={[
        { label: "Phân tích", to: "/admin/analytics/revenue" },
        { label: "Rủi ro khách hàng" },
      ]}
      title={<AnalysisStepTitle step={3} title="Rủi ro khách hàng" />}
      subtitle="Danh sách khách hàng theo điểm rủi ro và mức rủi ro."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <AnalysisToolbar period={period} onPeriodChange={setPeriod} />
          <Button variant="outline" size="sm" className="h-8 text-xs" asChild>
            <Link to="/admin">AI Command Center</Link>
          </Button>
        </div>
      }
    >
      <div className="max-w-7xl space-y-4">
        <p className="text-[11px] text-gray-500">
          Khung thời gian hiển thị (mock UI): {periodToMonths(period)} tháng — có thể nối filter API sau.
        </p>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={groupFilter}
            onChange={(e) => setGroupFilter(e.target.value)}
            className="rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs shadow-sm"
          >
            <option value="ALL">Tất cả nhóm KH</option>
            <option value="A">Nhóm A</option>
            <option value="B">Nhóm B</option>
            <option value="C">Nhóm C</option>
          </select>
          <select
            value={levelFilter}
            onChange={(e) => setLevelFilter(e.target.value)}
            className="rounded-lg border border-gray-200 bg-white px-3 py-2 text-xs shadow-sm"
          >
            <option value="ALL">Tất cả mức rủi ro</option>
            <option value="HIGH">Cao (HIGH)</option>
            <option value="MEDIUM">Trung bình</option>
            <option value="LOW">Thấp</option>
          </select>
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Tìm nhanh trong danh sách…"
            className="min-w-[200px] flex-1 max-w-md rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm shadow-sm"
          />
        </div>

        <div className="overflow-hidden rounded-xl border border-gray-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[960px] text-sm">
              <thead className="border-b border-gray-100 bg-slate-50/90 text-[10px] uppercase tracking-wide text-slate-600">
                <tr>
                  <th className="px-3 py-3 text-left font-semibold w-10">#</th>
                  <th className="px-3 py-3 text-left font-semibold">Khách hàng</th>
                  <th className="px-3 py-3 text-left font-semibold">Nhóm KH</th>
                  <th className="px-3 py-3 text-right font-semibold">Điểm rủi ro</th>
                  <th className="px-3 py-3 text-left font-semibold">Mức rủi ro</th>
                  <th className="px-3 py-3 text-right font-semibold">Nợ quá hạn</th>
                  <th className="px-3 py-3 text-right font-semibold">&gt; 90 ngày</th>
                  <th className="px-3 py-3 text-center font-semibold">Xu hướng</th>
                  <th className="px-3 py-3 text-right font-semibold w-32">Hành động</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {pageRows.map((c, idx) => {
                  const open = expanded === c.customer_id
                  const lb = levelBadge(c.risk_level)
                  const gd = groupDot(c.risk_level)
                  const overdueEst = c.outstanding * 0.85
                  const badTrend = c.risk_score >= 70

                  return (
                    <Fragment key={c.customer_id}>
                      <tr className="hover:bg-slate-50/60 bg-white">
                        <td className="px-3 py-2.5 text-gray-500">
                          {(currentPage - 1) * pageSize + idx + 1}
                        </td>
                        <td className="px-3 py-2.5">
                          <p className="font-semibold text-gray-900">{c.name}</p>
                          <p className="text-[11px] text-gray-400">{c.customer_id}</p>
                        </td>
                        <td className="px-3 py-2.5">
                          <span
                            className={cn(
                              "inline-flex size-8 items-center justify-center rounded-full border text-xs font-bold",
                              gd.cls
                            )}
                          >
                            {gd.g}
                          </span>
                        </td>
                        <td className="px-3 py-2.5 text-right font-bold tabular-nums text-gray-900">
                          {c.risk_score}
                        </td>
                        <td className="px-3 py-2.5">
                          <span
                            className={cn(
                              "inline-flex rounded-md border px-2 py-0.5 text-[10px] font-bold",
                              lb.cls
                            )}
                          >
                            {lb.label}
                          </span>
                        </td>
                        <td className="px-3 py-2.5 text-right font-medium text-rose-700 tabular-nums">
                          {(c.outstanding / 1e9).toFixed(2)} tỷ
                        </td>
                        <td className="px-3 py-2.5 text-right text-gray-700 tabular-nums">
                          {(overdueEst / 1e9).toFixed(2)} tỷ
                        </td>
                        <td className="px-3 py-2.5">
                          <div className="flex justify-center">
                            <MiniTrend bad={badTrend} />
                          </div>
                        </td>
                        <td className="px-3 py-2.5 text-right">
                          <div className="inline-flex items-center gap-0.5">
                            <Button variant="ghost" size="icon-xs" className="text-gray-500" asChild>
                              <Link to={`/admin/risk-customers?q=${encodeURIComponent(c.name)}`}>
                                <Eye className="size-4" />
                              </Link>
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon-xs"
                              className="text-gray-500"
                              onClick={() => {
                                window.location.href = `mailto:?subject=${encodeURIComponent(`Nhắc nợ — ${c.name}`)}`
                              }}
                            >
                              <Mail className="size-4" />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon-xs"
                              className="text-gray-600"
                              onClick={() => toggle(c.customer_id)}
                              aria-expanded={open}
                            >
                              <ChevronDown
                                className={cn("size-4 transition-transform", open && "rotate-180")}
                              />
                            </Button>
                          </div>
                        </td>
                      </tr>
                      {open ? (
                        <tr className="bg-slate-50/95">
                          <td colSpan={9} className="px-4 py-4">
                            <div className="grid gap-4 md:grid-cols-3">
                              <div className="rounded-lg border border-rose-100 bg-white p-3">
                                <h4 className="flex items-center gap-1.5 text-xs font-bold text-rose-800 uppercase tracking-wide">
                                  <AlertTriangle className="size-3.5" />
                                  Vì sao rủi ro cao?
                                </h4>
                                <ul className="mt-2 space-y-1.5 text-xs text-gray-700">
                                  <li>
                                    • Nợ quá hạn ước tính: {(overdueEst / 1e9).toFixed(2)} tỷ (
                                    {c.outstanding > 0
                                      ? ((overdueEst / c.outstanding) * 100).toFixed(0)
                                      : 0}
                                    % tổng nợ)
                                  </li>
                                  <li>
                                    •{" "}
                                    {c.hint ||
                                      "Tỷ lệ thanh toán thấp hơn trung bình nhóm an toàn (mart)."}
                                  </li>
                                  <li>• Tuổi nợ trung bình ước tính: {45 + (c.risk_score % 40)} ngày.</li>
                                </ul>
                              </div>
                              <div className="rounded-lg border border-violet-100 bg-white p-3">
                                <h4 className="flex items-center gap-1.5 text-xs font-bold text-violet-800 uppercase tracking-wide">
                                  <Sparkles className="size-3.5" />
                                  AI khuyến nghị
                                </h4>
                                <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs text-gray-700">
                                  <li>Ưu tiên liên hệ trực tiếp trong 24–48h.</li>
                                  <li>Rà soát hạn mức và điều khoản thanh toán.</li>
                                  <li>Theo dõi tuần cho tới khi dòng tiền cải thiện.</li>
                                </ul>
                              </div>
                              <div className="rounded-lg border border-gray-200 bg-white p-3 space-y-2">
                                <h4 className="text-xs font-bold text-gray-800 uppercase tracking-wide">
                                  Hành động nhanh
                                </h4>
                                <Button
                                  variant="outline"
                                  size="sm"
                                  className="w-full justify-start gap-2 border-violet-200 text-violet-800"
                                >
                                  <UserRound className="size-4" />
                                  Giao cho nhân viên thu hồi
                                </Button>
                                <Button
                                  variant="outline"
                                  size="sm"
                                  className="w-full justify-start gap-2 border-emerald-200 text-emerald-800"
                                >
                                  <ClipboardList className="size-4" />
                                  Tạo nhiệm vụ nhắc nợ
                                </Button>
                                <Button variant="outline" size="sm" className="w-full justify-start gap-2" asChild>
                                  <Link to={`/admin/risk-customers?q=${encodeURIComponent(c.name)}`}>
                                    Xem hồ sơ khách hàng
                                  </Link>
                                </Button>
                              </div>
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>

          {filtered.length === 0 ? (
            <div className="p-10 text-center text-sm text-gray-500">Không có khách hàng phù hợp bộ lọc.</div>
          ) : null}

          <div className="flex flex-col gap-3 border-t border-gray-100 bg-slate-50/50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-xs text-gray-600">
              <Link to="/admin/risk-customers" className="font-medium text-violet-700 hover:underline">
                {restAboveFirstPage > 0
                  ? `Xem thêm ${restAboveFirstPage} khách hàng`
                  : "Mở danh sách đầy đủ"}
              </Link>
            </p>
            <div className="flex items-center gap-1">
              <Button
                variant="outline"
                size="sm"
                className="h-8 px-2"
                disabled={currentPage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                ←
              </Button>
              {Array.from({ length: Math.min(5, pageCount) }, (_, i) => i + 1).map((p) => (
                <Button
                  key={p}
                  variant={p === currentPage ? "default" : "outline"}
                  size="sm"
                  className="h-8 w-8 p-0"
                  onClick={() => setPage(p)}
                >
                  {p}
                </Button>
              ))}
              {pageCount > 5 ? <span className="px-1 text-gray-400">…</span> : null}
              <Button
                variant="outline"
                size="sm"
                className="h-8 px-2"
                disabled={currentPage >= pageCount}
                onClick={() => setPage((p) => Math.min(pageCount, p + 1))}
              >
                →
              </Button>
            </div>
          </div>
        </div>

        {/* SHAP Feature Importance section */}
        <div className="rounded-xl border border-gray-200 bg-white shadow-sm overflow-hidden">
          <div className="px-4 py-3 border-b border-gray-100 bg-gray-50/80 flex items-center gap-2">
            <BarChart2 className="w-4 h-4 text-violet-600 shrink-0" />
            <div>
              <h3 className="text-sm font-semibold text-gray-900">Phân tích SHAP — Yếu tố rủi ro</h3>
              <p className="text-xs text-gray-500">
                Tầm quan trọng đặc trưng toàn cục · Phân phối đóng góp theo khách hàng
              </p>
            </div>
          </div>

          <div className="flex border-b border-gray-100">
            {(["global", "beeswarm"] as const).map((tab) => (
              <button
                key={tab}
                onClick={() => setShapTab(tab)}
                className={`px-4 py-2 text-xs font-semibold border-b-2 transition-colors ${
                  shapTab === tab
                    ? "border-violet-600 text-violet-700 bg-violet-50/50"
                    : "border-transparent text-gray-500 hover:text-gray-800"
                }`}
              >
                {tab === "global" ? "Tầm quan trọng đặc trưng" : "Phân phối SHAP"}
              </button>
            ))}
          </div>

          <div className="p-4">
            {shapTab === "global" ? (
              shapGlobal.isLoading ? (
                <p className="text-xs text-gray-400 py-6 text-center">Đang tải…</p>
              ) : shapGlobal.isError ? (
                <p className="text-xs text-rose-500 py-4">Không tải được dữ liệu SHAP (cần chạy pipeline enrichment trước).</p>
              ) : (
                <div>
                  <p className="text-[11px] text-gray-500 mb-3">
                    Màu đỏ = đặc trưng tăng rủi ro · Màu xanh = đặc trưng giảm rủi ro · Chiều dài = độ ảnh hưởng TB
                  </p>
                  <SHAPGlobalBarChart data={shapGlobal.data ?? []} />
                </div>
              )
            ) : (
              shapBeeswarm.isLoading ? (
                <p className="text-xs text-gray-400 py-6 text-center">Đang tải…</p>
              ) : shapBeeswarm.isError ? (
                <p className="text-xs text-rose-500 py-4">Không tải được dữ liệu beeswarm.</p>
              ) : (
                <div>
                  <p className="text-[11px] text-gray-500 mb-3">
                    Mỗi chấm = 1 khách hàng · SHAP &gt; 0 = tăng xác suất rủi ro · Màu = mức rủi ro dự báo
                  </p>
                  <SHAPBeeswarmPlot data={shapBeeswarm.data ?? []} />
                </div>
              )
            )}
          </div>
        </div>
      </div>
    </ErpWorkbenchShell>
  )
}
