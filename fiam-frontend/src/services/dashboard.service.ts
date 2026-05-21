// ═══════════════════════════════════════════════════════════
// FILE: fiam-frontend/src/services/dashboard.service.ts
// REPLACE TOÀN BỘ FILE
// ═══════════════════════════════════════════════════════════

import apiClient from "@/lib/axios"
import type {
  ApiResponse,
  MartMeta,
  KPIData,
  DebtTrendPoint,
  TopRiskCustomer,
  DebtDistributionResponse,
  AlertItem,
  TaskItem,
  TaskPatchResult,
  AIInsight,
  CashflowForecastData,
  RevenueForecastData,
  CopilotResponse,
  CopilotItem,
  RiskExplainResponse,
  SimulationResponse,
  SimulationInputs,
  TimelineEvent,
  DashboardNotification,
  RiskCustomerMartRow,
  CustomerPaymentMonthRow,
  ReceivableStatePatchResult,
  ReceivableCollectionResult,
  ReminderCalendarData,
  CustomerDirectoryData,
  ReceivablesOverviewData,
  AIActionAuditItem,
  SHAPGlobalBar,
  SHAPBeeswarmPoint,
  SHAPDependencePoint,
  EarlyWarningExplainResponse,
  ConversationSummary,
  ConversationMessage,
} from "@/types/dashboard"

/** Bắt ok=false hoặc thiếu data — tránh React Query coi là success với kpi = undefined. */
function unwrapApi<T>(body: ApiResponse<T>, label: string): T {
  if (!body || typeof body !== "object" || !("ok" in body)) {
    throw new Error(`${label}: phản hồi không đúng định dạng`)
  }
  if (!body.ok) {
    throw new Error(body.message ?? `${label}: thất bại`)
  }
  if (body.data === undefined || body.data === null) {
    throw new Error(body.message ?? `${label}: thiếu trường data`)
  }
  return body.data
}

/**
 * Chuẩn hóa payload copilot về CopilotResponse an toàn.
 * Hỗ trợ field answer | reply | message | content từ nhiều backend mode.
 * items và suggested_questions luôn là array.
 */
function normalizeCopilotResponse(payload: Record<string, unknown>): CopilotResponse {
  const answer = String(
    payload.answer ?? payload.reply ?? payload.message ?? payload.content ?? ""
  ).trim()
  const items: CopilotItem[] = Array.isArray(payload.items)
    ? (payload.items as CopilotItem[])
    : []
  const suggested_questions: string[] = Array.isArray(payload.suggested_questions)
    ? (payload.suggested_questions as string[])
    : []
  const normalized: CopilotResponse = {
    answer,
    items,
    has_action:          Boolean(payload.has_action),
    suggested_questions,
    source:              payload.source   != null ? String(payload.source)  : undefined,
    intent:              payload.intent   != null ? String(payload.intent)  as import("../types/dashboard").CopilotIntent : undefined,
    facts:               payload.facts    != null && typeof payload.facts === "object"
                           ? (payload.facts as Record<string, unknown>)
                           : undefined,
    llm_used:            payload.llm_used != null ? Boolean(payload.llm_used) : undefined,
  }
  // Preserve workflow_help fields so WorkflowHelpCard renders correctly
  if (payload.type != null)             normalized.type             = String(payload.type)
  if (payload.title != null)            normalized.title            = String(payload.title)
  if (payload.description != null)      normalized.description      = String(payload.description)
  if (Array.isArray(payload.steps))     normalized.steps            = payload.steps as string[]
  if (Array.isArray(payload.actions))   normalized.actions          = payload.actions as import("../types/dashboard").WorkflowAction[]
  if (Array.isArray(payload.related_questions)) normalized.related_questions = payload.related_questions as string[]
  console.log("[TRACE_WORKFLOW_HELP_RENDER] type=", normalized.type, "title=", normalized.title)
  return normalized
}

export const dashboardService = {
  async getRiskCustomers(): Promise<RiskCustomerMartRow[]> {
    const { data } = await apiClient.get<ApiResponse<RiskCustomerMartRow[]>>(
      "/dashboard/risk-customers"
    )
    return unwrapApi(data, "risk-customers")
  },

  async getCustomerDirectory(): Promise<CustomerDirectoryData> {
    const { data } = await apiClient.get<ApiResponse<CustomerDirectoryData>>(
      "/dashboard/customer-directory"
    )
    return unwrapApi(data, "customer-directory")
  },

  async patchReceivableState(payload: {
    customer_id: string
    status?: string
    assignee?: string
  }): Promise<ReceivableStatePatchResult> {
    const { data } = await apiClient.patch<ApiResponse<ReceivableStatePatchResult>>(
      "/dashboard/receivables/state",
      payload
    )
    return unwrapApi(data, "receivables/state")
  },

  async collectReceivablePayment(payload: {
    task_id?: string
    customer_id?: string
    customer_name?: string
    amount_vnd: number
    note?: string
    paid_at?: string
  }): Promise<ReceivableCollectionResult> {
    const { data } = await apiClient.post<ApiResponse<ReceivableCollectionResult>>(
      "/dashboard/receivables/collect",
      payload
    )
    return unwrapApi(data, "receivables/collect")
  },

  async getCustomerPayments(customerId: string): Promise<CustomerPaymentMonthRow[]> {
    const enc = encodeURIComponent(customerId.trim())
    const { data } = await apiClient.get<ApiResponse<CustomerPaymentMonthRow[]>>(
      `/dashboard/customers/${enc}/payments`
    )
    return unwrapApi(data, "customers/payments")
  },

  async getMartMeta(): Promise<MartMeta> {
    const { data } = await apiClient.get<ApiResponse<MartMeta>>("/dashboard/mart-meta")
    return unwrapApi(data, "mart-meta")
  },

  async getKPI(): Promise<KPIData> {
    const { data } = await apiClient.get<ApiResponse<KPIData>>(
      "/dashboard/kpi"
    )
    return unwrapApi(data, "kpi")
  },

  async getDebtTrend(months: number = 12): Promise<DebtTrendPoint[]> {
    const { data } = await apiClient.get<ApiResponse<DebtTrendPoint[]>>(
      "/dashboard/debt-trend",
      { params: { months } }
    )
    return unwrapApi(data, "debt-trend")
  },

  async getTopRisk(limit: number = 5): Promise<TopRiskCustomer[]> {
    const { data } = await apiClient.get<ApiResponse<TopRiskCustomer[]>>(
      "/dashboard/top-risk",
      { params: { limit } }
    )
    return unwrapApi(data, "top-risk")
  },

  async getDebtDistribution(): Promise<DebtDistributionResponse> {
    const { data } = await apiClient.get<DebtDistributionResponse>(
      "/dashboard/debt-distribution"
    )
    if (!data || typeof data !== "object" || !data.ok) {
      throw new Error(data?.message ?? "debt-distribution: thất bại")
    }
    return data
  },

  async getReceivablesOverview(months: number = 12): Promise<ReceivablesOverviewData> {
    const { data } = await apiClient.get<ApiResponse<ReceivablesOverviewData>>(
      "/dashboard/receivables-overview",
      { params: { months } }
    )
    return unwrapApi(data, "receivables-overview")
  },

  // ═══════════ NEW: Alerts ═══════════
  async getAlerts(limit: number = 10): Promise<AlertItem[]> {
    const { data } = await apiClient.get<ApiResponse<AlertItem[]>>(
      "/dashboard/alerts",
      { params: { limit } }
    )
    return unwrapApi(data, "alerts")
  },

  async getTasks(limit: number = 5): Promise<TaskItem[]> {
    const { data } = await apiClient.get<ApiResponse<TaskItem[]>>(
      "/dashboard/tasks",
      { params: { limit } }
    )
    return unwrapApi(data, "tasks")
  },

  async patchTaskState(payload: {
    task_id: string
    status?: string
    assignee?: string
    due_at?: string
    note?: string
    activity_append?: string
  }): Promise<TaskPatchResult> {
    const { data } = await apiClient.patch<ApiResponse<TaskPatchResult>>(
      "/dashboard/tasks/state",
      payload
    )
    return unwrapApi(data, "tasks/state")
  },

  async createCustomTask(payload: {
    title: string
    description?: string
    amount?: string | null
    priority?: TaskItem["priority"]
    customer_name?: string | null
    reason?: string | null
    due_at?: string | null
    icon?: TaskItem["icon"]
    status?: string
    assignee?: string | null
  }): Promise<TaskItem> {
    const { data } = await apiClient.post<ApiResponse<TaskItem>>(
      "/dashboard/tasks/custom",
      payload
    )
    return unwrapApi(data, "tasks/custom")
  },

  async createRecoveryTasks(limit: number = 3): Promise<{ created: TaskItem[]; count: number }> {
    const { data } = await apiClient.post<
      ApiResponse<{ created: TaskItem[]; count: number }>
    >("/dashboard/tasks/recovery-batch", { limit })
    return unwrapApi(data, "tasks/recovery-batch")
  },

  /** Tải CSV tóm tắt KPI + top rủi ro (UTF-8 BOM, mở được bằng Excel) */
  async downloadExportSummaryCsv(view: "role" | "full" = "role"): Promise<void> {
    const res = await apiClient.get("/dashboard/export/summary", {
      params: { format: "csv", view },
      responseType: "blob",
    })
    const blob = new Blob([res.data as BlobPart], {
      type: "text/csv;charset=utf-8",
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = `fiam_command_summary_${view}_${new Date().toISOString().slice(0, 10)}.csv`
    a.click()
    URL.revokeObjectURL(url)
  },

  /** Tải XLSX tóm tắt KPI + top rủi ro + nhiệm vụ (3 sheet) */
  async downloadExportSummaryXlsx(view: "role" | "full" = "role"): Promise<void> {
    const res = await apiClient.get("/dashboard/export/summary", {
      params: { format: "xlsx", view },
      responseType: "blob",
    })
    const blob = new Blob([res.data as BlobPart], {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    })
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = `fiam_command_summary_${view}_${new Date().toISOString().slice(0, 10)}.xlsx`
    a.click()
    URL.revokeObjectURL(url)
  },

  async logAiAction(action: string, target?: string, detail?: Record<string, unknown>): Promise<void> {
    await apiClient.post<ApiResponse<{ id: string }>>("/dashboard/ai-actions/log", {
      action,
      target,
      detail,
    })
  },

  async getAiActionAudit(limit: number = 100): Promise<AIActionAuditItem[]> {
    const { data } = await apiClient.get<ApiResponse<AIActionAuditItem[]>>(
      "/dashboard/ai-actions/audit",
      { params: { limit } }
    )
    return unwrapApi(data, "ai-actions/audit")
  },

  async getAIInsight(): Promise<AIInsight> {
    const { data } = await apiClient.get<ApiResponse<AIInsight>>(
      "/dashboard/ai-insight"
    )
    return unwrapApi(data, "ai-insight")
  },

  async getCashflowForecast(): Promise<CashflowForecastData> {
    const { data } = await apiClient.get<ApiResponse<CashflowForecastData>>(
      "/dashboard/cashflow-forecast"
    )
    return unwrapApi(data, "cashflow-forecast")
  },

  async getRevenueForecast(): Promise<RevenueForecastData> {
    const { data } = await apiClient.get<ApiResponse<RevenueForecastData>>(
      "/dashboard/revenue-forecast"
    )
    return unwrapApi(data, "revenue-forecast")
  },

  async askCopilot(
    question: string,
    context?: { dashboardYear?: number; highRiskCount?: number; debtTrendPct?: number }
  ): Promise<CopilotResponse> {
    const { data } = await apiClient.post<ApiResponse<CopilotResponse>>(
      "/dashboard/copilot/ask",
      {
        question,
        dashboard_year: context?.dashboardYear,
        high_risk_count: context?.highRiskCount,
        debt_trend_pct: context?.debtTrendPct,
      }
    )
    return unwrapApi(data, "copilot/ask")
  },

  async askCopilotV2(
    question: string,
    context?: {
      dashboardYear?: number
      highRiskCount?: number
      debtTrendPct?: number
      role?: "admin" | "accountant"
      /** Danh sách company_id để merge dữ liệu nhiều công ty */
      companyIds?: string[]
    }
  ): Promise<CopilotResponse> {
    // timeout 90s — Ollama 3B cần ~45s + backend overhead
    const { data: raw } = await apiClient.post<unknown>(
      "/dashboard/copilot/ask-v2",
      {
        question,
        dashboard_year: context?.dashboardYear,
        high_risk_count: context?.highRiskCount,
        debt_trend_pct: context?.debtTrendPct,
        role: context?.role,
        ...(context?.companyIds?.length ? { company_ids: context.companyIds } : {}),
      },
      { timeout: 90_000 },
    )

    console.log("[copilot/ask-v2] raw response:", JSON.stringify(raw).slice(0, 2000))

    const body = (raw ?? {}) as Record<string, unknown>

    // Chỉ throw khi backend trả ok=false — không throw cho HTTP 200 bất kể body
    if (body.ok === false) {
      throw new Error(String(body.message ?? "copilot/ask-v2: thất bại"))
    }

    // Hỗ trợ cả { ok, data: {...} } và flat { answer, ... }
    const payload = (
      body.data != null && typeof body.data === "object"
        ? body.data
        : body
    ) as Record<string, unknown>

    return normalizeCopilotResponse(payload)
  },

  async getRiskExplain(customerId?: string): Promise<RiskExplainResponse> {
    const { data } = await apiClient.get<ApiResponse<RiskExplainResponse>>(
      "/dashboard/risk-explain",
      { params: customerId?.trim() ? { customer_id: customerId.trim() } : undefined }
    )
    return unwrapApi(data, "risk-explain")
  },

  async getSHAPGlobal(): Promise<SHAPGlobalBar[]> {
    const { data } = await apiClient.get<ApiResponse<SHAPGlobalBar[]>>(
      "/dashboard/risk-explain",
      { params: { type: "global" } }
    )
    return unwrapApi(data, "shap-global")
  },

  async getSHAPBeeswarm(): Promise<SHAPBeeswarmPoint[]> {
    const { data } = await apiClient.get<ApiResponse<SHAPBeeswarmPoint[]>>(
      "/dashboard/risk-explain",
      { params: { type: "beeswarm" } }
    )
    return unwrapApi(data, "shap-beeswarm")
  },

  async getSHAPDependence(feature: string): Promise<SHAPDependencePoint[]> {
    const { data } = await apiClient.get<ApiResponse<SHAPDependencePoint[]>>(
      "/dashboard/risk-explain",
      { params: { type: "dependence", feature } }
    )
    return unwrapApi(data, "shap-dependence")
  },

  async postSimulation(inputs: SimulationInputs): Promise<SimulationResponse> {
    const { data } = await apiClient.post<ApiResponse<SimulationResponse>>(
      "/dashboard/simulation",
      {
        overdue_relief_pct: inputs.overdue_relief_pct,
        collection_boost_pct: inputs.collection_boost_pct,
        delay_improve_days: inputs.delay_improve_days,
      }
    )
    return unwrapApi(data, "simulation")
  },

  async patchAlertStatus(
    alertId: string,
    status: "pending" | "processing" | "done",
    resolvedAt?: string,
  ): Promise<void> {
    await apiClient.patch(`/dashboard/alerts/${alertId}/status`, {
      status,
      resolved_at: resolvedAt,
    })
  },

  async getActivityTimeline(limit: number = 12): Promise<TimelineEvent[]> {
    const { data } = await apiClient.get<ApiResponse<TimelineEvent[]>>(
      "/dashboard/activity-timeline",
      { params: { limit } }
    )
    return unwrapApi(data, "activity-timeline")
  },

  async getReminderCalendar(weekStart?: string): Promise<ReminderCalendarData> {
    const { data } = await apiClient.get<ApiResponse<ReminderCalendarData>>("/dashboard/reminder-calendar", {
      params: weekStart?.trim() ? { week_start: weekStart.trim() } : undefined,
    })
    return unwrapApi(data, "reminder-calendar")
  },

  async getNotifications(): Promise<DashboardNotification[]> {
    const { data } = await apiClient.get<ApiResponse<DashboardNotification[]>>(
      "/dashboard/notifications"
    )
    return unwrapApi(data, "notifications")
  },

  async getEarlyWarningExplain(
    customerId: string,
    nTop: number = 5,
  ): Promise<EarlyWarningExplainResponse> {
    const { data } = await apiClient.get<ApiResponse<EarlyWarningExplainResponse>>(
      "/dashboard/early-warning/explain",
      { params: { customer_id: customerId.trim(), n_top: nTop } },
    )
    return unwrapApi(data, "early-warning-explain")
  },

  // ── Conversation Memory ──────────────────────────────────────────────────

  async createConversation(title?: string): Promise<ConversationSummary> {
    const { data } = await apiClient.post<ApiResponse<ConversationSummary>>(
      "/dashboard/copilot/conversations",
      { title: title ?? "Cuộc hội thoại mới" },
    )
    return unwrapApi(data, "create-conversation")
  },

  async listConversations(): Promise<ConversationSummary[]> {
    const { data } = await apiClient.get<ApiResponse<ConversationSummary[]>>(
      "/dashboard/copilot/conversations",
    )
    return unwrapApi(data, "list-conversations")
  },

  async getConversationMessages(conversationId: number): Promise<ConversationMessage[]> {
    const { data } = await apiClient.get<ApiResponse<ConversationMessage[]>>(
      `/dashboard/copilot/conversations/${conversationId}/messages`,
    )
    return unwrapApi(data, "get-conv-messages")
  },

  async sendConversationMessage(
    conversationId: number,
    question: string,
    context?: {
      dashboardYear?: number
      role?: "admin" | "accountant"
      companyIds?: string[]
    },
  ): Promise<CopilotResponse & { conversation_id?: number; conversation_title?: string }> {
    const { data } = await apiClient.post<ApiResponse<CopilotResponse & { conversation_id?: number; conversation_title?: string }>>(
      `/dashboard/copilot/conversations/${conversationId}/message`,
      {
        question,
        dashboard_year: context?.dashboardYear,
        role: context?.role,
        company_ids: context?.companyIds,
      },
      { timeout: 90_000 },
    )
    const raw = unwrapApi(data, "send-conv-message")
    return { ...normalizeCopilotResponse(raw as unknown as Record<string, unknown>), conversation_id: raw.conversation_id, conversation_title: raw.conversation_title }
  },

  async deleteConversation(conversationId: number): Promise<void> {
    await apiClient.delete(`/dashboard/copilot/conversations/${conversationId}`)
  },

  async renameConversation(conversationId: number, title: string): Promise<void> {
    await apiClient.patch(
      `/dashboard/copilot/conversations/${conversationId}/title`,
      { title },
    )
  },
}
