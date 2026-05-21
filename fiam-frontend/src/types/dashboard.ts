// ═══════════ KPI ═══════════
export type KPIMetric = {
  value: string | number
  trend: number
  sparkline: number[]
}

export type KPIData = {
  revenue: KPIMetric
  debt: KPIMetric
  overdue_rate: KPIMetric
  high_risk_count: KPIMetric
  expected_loss: KPIMetric
  meta?: {
    latest_month: string | null
    prev_month: string | null
    /** "monthly_snapshot" | "intra_year_timeseries" | "multi_period" | "unknown" */
    period_type: string
    /** Số tháng phân biệt phát hiện trong dataset */
    distinct_months: number
    year: number | null
    can_compare: boolean
    insufficient_data: boolean
  }
}

// ═══════════ Debt Trend ═══════════
export type DebtTrendPoint = {
  month: string
  total_debt: number
  overdue_debt: number
  overdue_rate: number
}

// ═══════════ Top Risk ═══════════

/**
 * Overdue status from the backend metric contract.
 *   known_zero — confirmed no overdue (aging days = 0)
 *   estimated  — aging days > 0; overdue_debt is a conservative estimate (= outstanding)
 *   unknown    — no due-date data available; show UNKNOWN_OVERDUE_DISPLAY placeholder
 */
export type OverdueStatus = "known_zero" | "estimated" | "unknown"

/** Data quality gate returned by the backend scope-validator. */
export type DataQualityStatus = "valid" | "warning" | "invalid"

export type TopRiskCustomer = {
  rank: number
  customer_id: string
  name: string
  total_debt: number
  /**
   * Overdue amount.
   *   null   = due-date data unavailable → show "Chưa đủ dữ liệu kỳ hạn thanh toán"
   *   0      = no confirmed overdue
   *   number = conservative estimate (when overdue_status = "estimated")
   *
   * NEVER assume overdue_debt === total_debt.
   * NEVER display this value when data_quality_status === "invalid".
   */
  overdue_debt: number | null
  /** Semantic status of the overdue_debt value. */
  overdue_status?: OverdueStatus
  risk_score: number
  /**
   * "valid"   — all invariants hold, amounts are reliable
   * "warning" — amounts are estimated (e.g. overdue derived from aging days)
   * "invalid" — invariant violated; suppress all money amounts in the UI
   */
  data_quality_status?: DataQualityStatus
  /**
   * Set by the backend scope-validator when a customer-level metric fails
   * an invariant (e.g. outstanding > portfolio total).  When present the UI
   * must NOT display money amounts — show this string instead.
   */
  data_quality_warning?: string | null
  /** Human-readable explanation when data_quality_status !== "valid". */
  data_quality_message?: string | null
}

/** GET /dashboard/risk-customers — một dòng mart + enrichment v2 + trạng thái công nợ (task store) */
export type RiskCustomerMartRow = {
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
  aging_days_since_last_payment?: number | null
  last_payment_date?: string | null
  pipeline_hint?: string | null
  collection_status?: string
  assignee?: string
}

/** GET /dashboard/customer-directory — KPI + urgent + bảng mở rộng (đồng bộ mart) */
export type CustomerDirectoryKpis = {
  overdue_customers: { count: number; delta_vs_prev_month: number }
  total_debt: { vnd: number; label: string; delta_vnd: number; delta_label: string }
  ai_high_risk: { count: number; pct_of_tracked: number }
  over_sla: { count: number; pct_of_tracked: number }
  recovery_week: { vnd: number; label: string; delta_pct: number }
}

export type CustomerDirectoryUrgent = {
  customer_id: string
  name: string
  outstanding_label: string
  risk_score: number
  sla_caption: string
}

export type CustomerDirectoryRow = RiskCustomerMartRow & {
  tax_id?: string
  risk_grade?: string
  aging_display_days?: number | null
  months_no_payment_3m?: number
  sla_days_overdue?: number | null
  risk_trend_7?: number[]
  aging_buckets_pct?: Record<string, number>
  ai_confidence_pct?: number
  /** 0–1 từ mart risk_probability — lọc “dự báo default cao” */
  risk_probability?: number
  ai_detection_bullets?: string[]
}

export type CustomerDirectoryData = {
  kpis: CustomerDirectoryKpis
  urgent_customers: CustomerDirectoryUrgent[]
  customers: CustomerDirectoryRow[]
  meta: { latest_month: string | null; prev_month: string | null }
}

export type CustomerPaymentMonthRow = {
  month: string
  total_sales: number
  total_payment: number
  collection_gap: number
}

export type ReceivableStatePatchResult = {
  customer_id: string
  collection_status?: string
  assignee?: string
  updated_at?: string
  updated_by?: string
}

export type ReceivableCollectionResult = {
  entry_id: string
  task_id?: string | null
  customer_id: string
  customer_name: string
  amount_requested: number
  amount_applied: number
  amount_clipped: number
  outstanding_before: number
  outstanding_after: number
  status_after: string
  auto_closed_task: boolean
  updated_at?: string
}

// ═══════════ API Response Wrapper ═══════════
export type ApiResponse<T> = {
  ok: boolean
  data: T
  message?: string
}

export type MartMeta = {
  filename: string | null
  last_updated_at: string | null
  last_updated_label: string | null
  status: string
  /** true khi thư mục công ty chưa có CSV và API đang đọc mart mẫu company_1_phuong_bac */
  using_demo_mart?: boolean
  /** Tuổi file mart (giây) — từ API mtime */
  age_seconds?: number | null
  /** Nhãn tương đối kiểu enterprise: "cách đây 5 phút" */
  relative_sync_label?: string | null
  server_time_iso?: string | null
}

// ═══════════ Risk explain (GET /dashboard/risk-explain) ═══════════
export type RiskDriverGlobal = {
  factor: string
  impact_score: number
  summary: string
}

export type RiskFactorBar = {
  label: string
  bar: number
  value_hint: string
}

export type RiskExplainCustomer = {
  customer_id: string
  name: string
  risk_score: number
  factors: RiskFactorBar[]
  caption: string
}

export type RiskExplainResponse = {
  drivers_global: RiskDriverGlobal[]
  customer: RiskExplainCustomer | null
}

// ═══════════ Simulation (POST /dashboard/simulation) ═══════════
export type SimulationInputs = {
  overdue_relief_pct: number
  collection_boost_pct: number
  delay_improve_days: number
}

export type WaterfallPoint = {
  name: string
  start: number
  value: number
  end: number
  type: "baseline" | "positive" | "negative" | "total"
}

export type ScenarioResult = {
  inputs: SimulationInputs
  cashflow_30d_billion: number
  delta_cashflow_billion: number
  implied_recovery_billion: number
  waterfall: WaterfallPoint[]
}

export type SimulationResponse = {
  baseline: {
    cashflow_30d_billion: number
    confidence: number
    total_gap_billion: number
  }
  presets: {
    conservative: ScenarioResult
    moderate: ScenarioResult
    aggressive: ScenarioResult
  }
  custom: ScenarioResult
  // legacy fields kept for backward compat
  inputs: SimulationInputs
  scenario: {
    cashflow_30d_billion: number
    delta_cashflow_billion: number
    implied_recovery_billion: number
  }
  assumptions: string[]
}

// ═══════════ SHAP (GET /dashboard/risk-explain?type=global|beeswarm|dependence) ═══════════
export type SHAPGlobalBar = {
  rank: number
  feature: string
  label: string
  mean_abs_shap: number
  mean_shap: number
}

export type SHAPBeeswarmPoint = {
  feature: string
  label: string
  shap_value: number
  predicted_prob: number
  customer_id: string
}

export type SHAPDependencePoint = {
  feature: string
  label: string
  shap_value: number
  predicted_prob: number
  customer_id: string
  customer_name: string
}

// ═══════════ Activity / notifications ═══════════
export type TimelineEvent = {
  id: string
  at: string
  relative: string
  kind: string
  title: string
  detail: string
  /** Resolved/processing status — only present for alert-kind events */
  status?: "active" | "resolved" | "processing" | "unresolved"
  is_resolved?: boolean
  alert_id?: string
}

export type DashboardNotification = {
  id: string
  title: string
  body: string
  at: string
  level: "info" | "warning" | "error"
}

// ═══════════ Debt Distribution (donut) ═══════════
export type DebtDistributionItem = {
  name: string          // "Nhóm A"
  description: string   // "Tốt"
  color: string         // "#10b981"
  value_billion: number // 1.12
  percent: number       // 34.3
}

// Endpoint trả về { ok, total_billion, data } — dạng custom response
export type DebtDistributionResponse = {
  ok: boolean
  total_billion: number
  data: DebtDistributionItem[]
  message?: string
}

/** GET /dashboard/receivables-overview — dashboard công nợ phải thu (mart công ty). */
export type ReceivablesOverviewKpis = {
  total_ar_billion: number
  total_ar_trend_pct: number
  overdue_90_plus_billion: number
  overdue_90_trend_pct: number
  recovery_week_billion: number
  recovery_week_trend_pct: number
  ai_high_risk_count: number
  ai_high_risk_delta: number
  sla_debt_billion: number
  sla_customers: number
  forecast_30d_billion: number
  forecast_confidence: number
}

export type ReceivablesAgingStackPoint = {
  month: string
  b0_30: number
  b31_60: number
  b61_90: number
  b91: number
}

export type ReceivablesRecoverabilitySeg = {
  code: string
  label: string
  probability: number
  billion: number
  color: string
}

export type ReceivablesIndustryRow = {
  label: string
  billion: number
  percent: number
}

export type ReceivablesOverviewData = {
  kpis: ReceivablesOverviewKpis
  aging_stack: ReceivablesAgingStackPoint[]
  recoverability: ReceivablesRecoverabilitySeg[]
  industry_breakdown: ReceivablesIndustryRow[]
  aging_insight: string
  meta: {
    latest_month: string | null
    prev_month: string | null
    customer_count: number
    /** Có khi backend đã cập nhật — debug phiên bản handler */
    handler_version?: string
  }
}

// ═══════════ Alert History ═══════════
export type AlertItem = {
  id: string
  icon: "alert-circle" | "alert-triangle" | "trending-down" | "check-circle"
  title: string
  time: string
  level: "Cao" | "Trung bình" | "Thấp"
  /** Backend-persisted status. Fallback to localStorage if absent. */
  status?: "pending" | "processing" | "done"
  resolved_at?: string | null
}
// ═══════════ Tasks ═══════════
export type TaskActivityEntry = {
  at: string
  text: string
}

export type TaskItem = {
  id: string
  icon: "alert-circle" | "mail" | "phone" | "file-text" | "clock"
  title: string
  description: string
  amount: string | null
  priority: "Cao" | "Trung bình" | "Thấp"
  /** Mở rộng ERP — backend có thể bổ sung dần */
  customer_id?: string | null
  customer_name?: string | null
  reason?: string | null
  due_at?: string | null
  assignee?: string | null
  status?: string | null
  /** Lý do ngắn AI tạo / ưu tiên task */
  ai_rationale?: string[]
  manager_note?: string | null
  activity_log?: TaskActivityEntry[]
}

/** PATCH /tasks/state — task tùy chỉnh trả về TaskItem đầy đủ; việc mart chỉ trả delta */
export type TaskPatchResult = TaskItem | { task_id: string; status?: string; assignee?: string; due_at?: string; manager_note?: string; activity_log?: TaskActivityEntry[] }

// ═══════════ AI Insight — mở rộng trang Gợi ý ưu tiên (GET /dashboard/ai-insight) ═══════════
export type PriorityStudioMeta = {
  mart_filename: string | null
  cycle_days: number
  engine_label: string
  server_time_iso: string
}

export type PriorityStudioStatusStrip = {
  ai_confidence_pct: number
  priority_level: "CAO" | "TB" | "THAP"
  expected_impact_bn: number
  expected_impact_label: string
}

export type PriorityStudioAccount = {
  customer_id?: string
  name: string
  delta_bn?: number
  display: string
}

export type PriorityStudioForecastPoint = {
  date: string
  label: string
  current_bn: number
  forecast_bn: number
}

export type PriorityStudioAction = {
  rank: number
  theme: "danger" | "warning" | "success" | "info"
  title: string
  body_lines: string[]
  impact: string
  action_key: string
  action_label: string
}

export type PriorityStudioFactor = {
  key: string
  title: string
  subtitle: string
}

export type PriorityStudioSidebar = {
  today_focus: string[]
  impact_metrics: { label: string; value: string; hint: string }[]
  top_accounts: {
    name: string
    customer_id: string
    risk_score: number
    outstanding_bn: number
    group: string
  }[]
  summary_checklist: string[]
}

export type PrioritySuggestionsStudio = {
  meta: PriorityStudioMeta
  status_strip: PriorityStudioStatusStrip
  insight_title: string
  detection_bullets: string[]
  assessment_bullets: string[]
  assessment_accounts: PriorityStudioAccount[]
  forecast_14d: PriorityStudioForecastPoint[]
  priority_actions: PriorityStudioAction[]
  influence_factors: PriorityStudioFactor[]
  sidebar: PriorityStudioSidebar
  root_cause: string
}

export type AISemanticMetrics = {
  confidence_pct: number
  risk_hot_rate_pct: number
  overdue_ratio_pct: number
  expected_loss_bn: number
  sample_size: number
}

// ═══════════ AI Insight ═══════════
export type AIInsight = {
  severity: "Cao" | "Trung bình" | "Thấp"
  title: string
  main_message?: string         // Nếu severity = Thấp (no issue)
  main_message_html?: string    // Có thể chứa <strong>...</strong>
  root_cause: string
  suggestions: string[]
  /** AI Insight Engine — điểm phát hiện cụ thể */
  detection_bullets?: string[]
  /** Đánh giá / hệ quả vận hành */
  assessment_bullets?: string[]
  /** Metric AI chuẩn hóa ngữ nghĩa toàn hệ */
  ai_metrics?: AISemanticMetrics
  /** Bố cục dashboard Gợi ý ưu tiên — đồng bộ mart công ty */
  priority_studio?: PrioritySuggestionsStudio
}

export type AIActionAuditItem = {
  id: string
  at: string
  actor: string
  action: string
  target: string
  detail?: Record<string, unknown>
}
// ═══════════ Cashflow Forecast ═══════════
export type CashflowPoint = {
  day: string
  /** 1, 5, 10, … — đồng bộ với backend khi có */
  day_index?: number
  segment?: "actual" | "forecast"
  value_billion: number
  upper_billion?: number
  lower_billion?: number
}

export type ForecastBasisDetails = {
  data_range?: string
  n_months?: number
  rolling_n?: number
  rolling_avg_billion?: number
  method?: string
  confidence_rationale?: string
  limitations?: string[]
  col_used?: string
}

export type CashflowForecastData = {
  total_billion: number
  confidence: number // 60-95
  points: CashflowPoint[]
  historical_points?: CashflowPoint[]
  baseline_monthly_billion?: number
  baseline_daily_billion?: number
  message: string
  basis_details?: ForecastBasisDetails
}

// ═══════════ Revenue Forecast ═══════════
export type RevenueForecastData = CashflowForecastData & {
  /** Alias của total_billion — field mới từ backend v2 */
  projected_revenue_30d?: number
  /** Alias của message — field mới từ backend v2 */
  summary?: string
  /** % tăng/giảm so với kỳ trước (0 nếu không thể so sánh) */
  delta_pct?: number
  /** Nhãn kỳ so sánh, ví dụ "trung bình 3 tháng 2025-09 → 2025-11"; null nếu không có */
  comparison_period_label?: string | null
  /** "monthly_snapshot" | "intra_year_timeseries" | "multi_period" | "unknown" */
  period_type?: string
  can_compare?: boolean
}

// ═══════════ Collection Recommendation Engine ═══════════

/**
 * Priority level from the collection recommendation engine.
 *   LOW       → "Theo dõi"
 *   MEDIUM    → "Cần follow-up"
 *   HIGH      → "Cần xử lý"
 *   VERY_HIGH → "Escalate khẩn cấp"
 */
export type CollectionPriorityLevel = "LOW" | "MEDIUM" | "HIGH" | "VERY_HIGH"

export type CollectionRecommendation = {
  priority_level: CollectionPriorityLevel
  urgency: string
  recommended_actions: string[]
  escalation_needed: boolean
  freeze_credit_recommended: boolean
  followup_window_hours: number
  rationale: string
  /** Present when returned from /collection-recommendation endpoint */
  customer_id?: string
  customer_name?: string
  display_score?: number
  overdue_days?: number
}

export function collectionPriorityBadge(level: CollectionPriorityLevel): {
  label: string
  cls: string
} {
  switch (level) {
    case "VERY_HIGH": return { label: "Escalate khẩn cấp", cls: "bg-red-100 text-red-800 border-red-200" }
    case "HIGH":      return { label: "Cần xử lý",         cls: "bg-orange-100 text-orange-800 border-orange-200" }
    case "MEDIUM":    return { label: "Cần follow-up",     cls: "bg-amber-100 text-amber-800 border-amber-200" }
    default:          return { label: "Theo dõi",           cls: "bg-sky-100 text-sky-800 border-sky-200" }
  }
}

// ═══════════ Early Warning Explainability (GET /dashboard/early-warning/explain) ═══════════

export type EarlyWarningFactor = {
  /** Raw internal feature name — never display this in the UI */
  feature: string
  /** Short Vietnamese business label */
  label_vi: string
  /** Whether this factor increases or decreases overdue risk */
  impact_direction: "increase" | "decrease"
  /** Raw SHAP value (or importance×value proxy when SHAP unavailable) */
  impact_value: number
  /** Percentage of total absolute impact this factor contributes */
  contribution_pct: number
  /** One-sentence Vietnamese explanation of the feature */
  explanation: string
}

export type EarlyWarningExplainResponse = {
  customer_id: string
  customer_name: string
  /** Raw model probability 0–100. Do NOT display directly as "xác suất". Use display_score_100. */
  probability_30d: number
  /**
   * Calibrated display score 0–100.
   * 100 only when confirmed overdue ≥ 90 days + material amount.
   * When absent (legacy backend), fall back to min(probability_30d, 89).
   */
  display_score_100?: number
  /** Vietnamese label for the display band ("Rất cao" / "Cao" / "Trung bình" / "Thấp") */
  display_label_vi?: string
  /** One-sentence explanation of why the score was capped or boosted */
  score_explanation?: string
  /** True = extreme overdue case (≥90 days + material amount) */
  is_extreme_case?: boolean
  warning_band: "high" | "medium" | "low"
  warning_band_vn: string
  is_calibrated: boolean
  /**
   * "Xác suất phát sinh quá hạn" when is_calibrated=true
   * "Mức cảnh báo nội bộ"        when is_calibrated=false
   */
  probability_label: string
  top_contributing_factors: EarlyWarningFactor[]
  recommended_actions: string[]
  /** Structured collection recommendation from the shared engine */
  collection_recommendation?: CollectionRecommendation | null
  shap_available: boolean
  /** Non-null when SHAP unavailable — show as disclaimer */
  fallback_note: string | null
  source: "ml_model"
}

// ═══════════ AI Copilot Conversations (multi-turn memory) ═══════════

export type ConversationSummary = {
  id: number
  title: string
  message_count: number
  created_at: string
  updated_at: string
}

export type ConversationMessage = {
  id: number
  conversation_id: number
  role: "user" | "assistant" | "system"
  content: string
  intent?: string | null
  /** Reconstructed response payload (items, suggested_questions, etc.) */
  entities_json?: Record<string, unknown> | null
  facts_json?: Record<string, unknown> | null
  created_at: string
}

// ═══════════ AI Copilot (POST /dashboard/copilot/ask) ═══════════
export type CopilotItem = {
  label: string
  value: string
}

export type CopilotIntent =
  | "revenue_forecast"
  | "risk_customer"
  | "debt"
  | "alerts"
  | "tasks"
  | "general"
  | "low_risk"
  | "expected_loss"
  | "workflow_help"

/** A navigation action button inside a WorkflowHelpCard. */
export type WorkflowAction = {
  label: string
  /** React-Router route, e.g. "/dashboard/risk-customers" */
  route: string
}

/** Structured payload when intent === "workflow_help". */
export type WorkflowHelpPayload = {
  type: "workflow_help"
  title: string
  description: string
  steps: string[]
  actions: WorkflowAction[]
  related_questions: string[]
}

export type CopilotResponse = {
  answer: string
  items: CopilotItem[]
  /** Backend signals the response contains actionable steps */
  has_action?: boolean
  /** Follow-up suggestions returned by v2 LLM endpoint */
  suggested_questions?: string[]
  /** Which backend answered: "engine" | "engine+llm" | "engine:risk" | … */
  source?: string
  /** Detected intent — drives which UI blocks are rendered */
  intent?: CopilotIntent
  /** Structured facts computed by deterministic engine — source of truth */
  facts?: Record<string, unknown>
  /** True when LLM was invoked for explanation; false when engine-only */
  llm_used?: boolean
  // ── workflow_help fields (present when intent === "workflow_help") ──────────
  type?: string
  title?: string
  description?: string
  steps?: string[]
  actions?: WorkflowAction[]
  related_questions?: string[]
}

// ═══════════ Lịch nhắc việc (GET /dashboard/reminder-calendar) ═══════════
export type ReminderCalendarKpis = {
  today: { count: number; sub: string }
  overdue: { count: number; sub: string }
  upcoming_24h: { count: number; sub: string }
  commitment_today: { count: number; sub: string }
  month_total: { count: number; sub: string; month: string }
}

export type ReminderCalendarEvent = {
  id: string
  task_id: string
  kind: string
  starts_at: string
  ends_at: string
  title: string
  customer_name?: string | null
  amount?: string | null
  status?: string | null
  assignee?: string | null
  priority?: string | null
  overdue_days?: number | null
  icon?: string | null
}

export type ReminderCalendarData = {
  server_time_iso: string
  week_start: string
  week_end: string
  kpis: ReminderCalendarKpis
  events: ReminderCalendarEvent[]
  today_events: ReminderCalendarEvent[]
  tasks_considered: number
}