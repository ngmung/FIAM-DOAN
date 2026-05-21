import { AlertTriangle, TrendingDown, TrendingUp, Loader2, ShieldAlert, Info, AlertCircle } from "lucide-react"
import { useEarlyWarningExplain } from "@/hooks/useDashboard"
import type { EarlyWarningFactor, CollectionRecommendation } from "@/types/dashboard"
import { collectionPriorityBadge } from "@/types/dashboard"
import { cn } from "@/lib/utils"

// ─── helpers ──────────────────────────────────────────────────────────────────

function fmtPct(v: number): string {
  return `${v >= 0 ? "+" : ""}${Math.round(v)}%`
}

function bandMeta(band: string): { cls: string; dot: string } {
  if (band === "high")   return { cls: "text-rose-700 bg-rose-50 border-rose-200",   dot: "bg-rose-500" }
  if (band === "medium") return { cls: "text-amber-700 bg-amber-50 border-amber-200", dot: "bg-amber-500" }
  return                        { cls: "text-sky-700 bg-sky-50 border-sky-200",       dot: "bg-sky-400" }
}

// ─── FactorRow ────────────────────────────────────────────────────────────────

function FactorRow({ factor }: { factor: EarlyWarningFactor }) {
  const isIncrease = factor.impact_direction === "increase"
  const Icon = isIncrease ? TrendingUp : TrendingDown
  const pctLabel = fmtPct(isIncrease ? factor.contribution_pct : -factor.contribution_pct)

  return (
    <li className="flex items-start gap-2.5 py-2 border-b border-gray-100 last:border-0">
      <div
        className={cn(
          "mt-0.5 flex-shrink-0 rounded-full p-1",
          isIncrease
            ? "bg-rose-100 text-rose-600"
            : "bg-emerald-100 text-emerald-600",
        )}
      >
        <Icon className="w-3.5 h-3.5" />
      </div>

      <div className="flex-1 min-w-0">
        <div className="flex items-center justify-between gap-2">
          <span className="text-sm font-medium text-gray-900 leading-snug">
            {factor.label_vi}
          </span>
          <span
            className={cn(
              "text-xs font-bold tabular-nums flex-shrink-0",
              isIncrease ? "text-rose-600" : "text-emerald-600",
            )}
          >
            {pctLabel}
          </span>
        </div>

        {/* bar */}
        <div className="mt-1.5 h-1.5 rounded-full bg-gray-100 overflow-hidden">
          <div
            className={cn(
              "h-full rounded-full",
              isIncrease
                ? "bg-gradient-to-r from-rose-400 to-rose-500"
                : "bg-gradient-to-r from-emerald-400 to-emerald-500",
            )}
            style={{ width: `${Math.min(100, factor.contribution_pct)}%` }}
          />
        </div>

        {factor.explanation && (
          <p className="text-[11px] text-gray-500 mt-1 leading-relaxed">
            {factor.explanation}
          </p>
        )}
      </div>
    </li>
  )
}

// ─── CollectionRecommendationSection ─────────────────────────────────────────

function CollectionRecommendationSection({ rec }: { rec: CollectionRecommendation }) {
  const badge = collectionPriorityBadge(rec.priority_level)

  const sectionBg =
    rec.priority_level === "VERY_HIGH" ? "bg-red-50 border-red-200" :
    rec.priority_level === "HIGH"      ? "bg-orange-50 border-orange-200" :
    rec.priority_level === "MEDIUM"    ? "bg-amber-50 border-amber-200" :
                                         "bg-sky-50 border-sky-200"

  const titleColor =
    rec.priority_level === "VERY_HIGH" ? "text-red-800" :
    rec.priority_level === "HIGH"      ? "text-orange-800" :
    rec.priority_level === "MEDIUM"    ? "text-amber-800" :
                                         "text-sky-800"

  const dotColor =
    rec.priority_level === "VERY_HIGH" ? "text-red-500" :
    rec.priority_level === "HIGH"      ? "text-orange-500" :
    rec.priority_level === "MEDIUM"    ? "text-amber-500" :
                                         "text-sky-500"

  return (
    <div className={cn("rounded-lg border p-3 space-y-2.5", sectionBg)}>
      {/* Header row */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <AlertCircle className={cn("w-3.5 h-3.5 flex-shrink-0", titleColor)} />
          <p className={cn("text-xs font-semibold", titleColor)}>Khuyến nghị hành động</p>
        </div>
        <span
          className={cn(
            "inline-flex items-center text-[10px] font-bold px-2 py-0.5 rounded-full border",
            badge.cls,
          )}
        >
          {badge.label}
        </span>
      </div>

      {/* Urgency label */}
      <p className={cn("text-[11px] font-medium", titleColor)}>{rec.urgency}</p>

      {/* Action list */}
      {rec.recommended_actions.length > 0 && (
        <ul className="space-y-1">
          {rec.recommended_actions.map((a, i) => (
            <li key={i} className={cn("flex items-start gap-1.5 text-xs", titleColor)}>
              <span className={cn("flex-shrink-0 mt-0.5", dotColor)}>•</span>
              {a}
            </li>
          ))}
        </ul>
      )}

      {/* Warning flags */}
      {(rec.escalation_needed || rec.freeze_credit_recommended) && (
        <div className="flex flex-wrap gap-1.5 pt-1 border-t border-current/10">
          {rec.escalation_needed && (
            <span className="inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded bg-red-100 text-red-700 border border-red-200">
              ↑ Leo thang
            </span>
          )}
          {rec.freeze_credit_recommended && (
            <span className="inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded bg-gray-100 text-gray-700 border border-gray-300">
              ⛔ Tạm dừng tín dụng
            </span>
          )}
        </div>
      )}

      {/* Follow-up window */}
      <p className="text-[10px] text-gray-500">
        Theo dõi lại trong: <span className="font-medium text-gray-700">{rec.followup_window_hours}h</span>
      </p>
    </div>
  )
}

// ─── Main component ───────────────────────────────────────────────────────────

type Props = {
  customerId: string
  className?: string
}

export default function EarlyWarningExplainabilityCard({ customerId, className }: Props) {
  const { data, isPending, isError } = useEarlyWarningExplain(customerId, 5)

  if (isPending) {
    return (
      <div
        className={cn(
          "rounded-xl border border-gray-200 bg-white p-6 flex items-center justify-center gap-2 text-sm text-gray-500",
          className,
        )}
      >
        <Loader2 className="w-4 h-4 animate-spin text-violet-500" />
        Đang phân tích lý do cảnh báo…
      </div>
    )
  }

  if (isError || !data) {
    return (
      <div
        className={cn(
          "rounded-xl border border-amber-100 bg-amber-50 p-4 text-sm text-amber-800",
          className,
        )}
      >
        Không tải được dữ liệu giải thích. Mô hình có thể chưa sẵn sàng.
      </div>
    )
  }

  const band         = bandMeta(data.warning_band)
  const factors      = data.top_contributing_factors ?? []
  const actions      = data.recommended_actions ?? []
  const rec          = data.collection_recommendation ?? null
  // Use calibrated display_score_100 when available; fall back to capped probability
  const displayScore = data.display_score_100 ?? Math.min(Math.round(data.probability_30d), 89)
  const displayLabel = data.display_label_vi ?? data.warning_band_vn

  return (
    <div
      className={cn(
        "rounded-xl border border-gray-200 bg-white overflow-hidden",
        className,
      )}
    >
      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <div className="px-4 py-3 border-b border-gray-100 bg-gray-50/80 flex items-start gap-2.5">
        <ShieldAlert className="w-4 h-4 text-violet-600 mt-0.5 shrink-0" />
        <div className="flex-1">
          <h3 className="text-sm font-semibold text-gray-900">
            Vì sao khách hàng này bị cảnh báo?
          </h3>
          <p className="text-xs text-gray-500 mt-0.5">
            {data.customer_name}
          </p>
        </div>
        {/* Warning band badge */}
        <span
          className={cn(
            "inline-flex items-center gap-1 text-[10px] font-semibold px-2 py-0.5 rounded-full border flex-shrink-0",
            band.cls,
          )}
        >
          <span className={cn("w-1.5 h-1.5 rounded-full", band.dot)} />
          {data.warning_band_vn}
        </span>
      </div>

      <div className="p-4 space-y-4">
        {/* ── Display score pill ────────────────────────────────────────────── */}
        <div className="flex items-center gap-2 flex-wrap">
          <AlertTriangle className="w-3.5 h-3.5 text-amber-500 flex-shrink-0" />
          <span className="text-xs text-gray-600">
            Điểm cảnh báo:{" "}
            <span className="font-bold text-gray-900">{displayScore}/100</span>
            {" "}— Mức cảnh báo nội bộ:{" "}
            <span className="font-semibold text-gray-800">{displayLabel}</span>
          </span>
        </div>

        {/* ── Fallback disclaimer ───────────────────────────────────────────── */}
        {data.fallback_note && (
          <div className="flex items-start gap-1.5 bg-sky-50 border border-sky-100 rounded-lg px-3 py-2">
            <Info className="w-3.5 h-3.5 text-sky-500 mt-0.5 flex-shrink-0" />
            <p className="text-[11px] text-sky-700">{data.fallback_note}</p>
          </div>
        )}

        {/* ── Contributing factors ──────────────────────────────────────────── */}
        {factors.length > 0 ? (
          <ul className="divide-y divide-gray-100 -mx-4 px-4">
            {factors.map((f) => (
              <FactorRow key={f.feature} factor={f} />
            ))}
          </ul>
        ) : (
          <p className="text-xs text-gray-500">
            Chưa xác định được yếu tố đóng góp.
          </p>
        )}

        {/* ── Collection recommendation (rich section) ─────────────────────── */}
        {rec ? (
          <CollectionRecommendationSection rec={rec} />
        ) : actions.length > 0 && (
          /* Fallback: simple action list when engine result not available */
          <div className="rounded-lg bg-violet-50 border border-violet-100 p-3">
            <p className="text-xs font-semibold text-violet-800 mb-1.5">Khuyến nghị</p>
            <ul className="space-y-1">
              {actions.map((a, i) => (
                <li key={i} className="flex items-start gap-1.5 text-xs text-violet-700">
                  <span className="text-violet-400 flex-shrink-0">•</span>
                  {a}
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  )
}
