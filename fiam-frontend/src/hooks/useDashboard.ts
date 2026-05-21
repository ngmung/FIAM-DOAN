// ═══════════════════════════════════════════════════════════
// FILE: fiam-frontend/src/hooks/useDashboard.ts
// ═══════════════════════════════════════════════════════════

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query"
import { dashboardService } from "@/services/dashboard.service"
import { useAuthStore } from "@/stores/authStore"
import { useSelectedCompanyStore } from "@/stores/selectedCompanyStore"

const dashboardQueryOptions = {
  staleTime: 0,
  gcTime: 10 * 60 * 1000,
  refetchOnMount: "always" as const,
  retry: 2,
}

/**
 * Mỗi phiên đăng nhập + công ty được chọn có queryKey riêng.
 * - SuperAdmin: không cần selectedCompanyId (dùng workspace scope của SA).
 * - Các role khác: chỉ kích hoạt query khi đã chọn công ty cụ thể.
 */
function useDashboardSession() {
  const token = useAuthStore((s) => s.token)
  const user = useAuthStore((s) => s.user)
  const selectedCompanyId = useSelectedCompanyStore((s) => s.selectedCompanyId)

  const tokenOk =
    typeof token === "string" &&
    token.trim().length > 0 &&
    token.trim() !== "undefined" &&
    token.trim() !== "null"

  const isSuperAdmin = user?.role === "SuperAdmin"
  // Non-SuperAdmin must have a selectedCompanyId before firing any dashboard query
  const ready = Boolean(tokenOk && user && (isSuperAdmin || selectedCompanyId))
  const sessionKey =
    ready && token && user
      ? `${user.id}:${token.length}:${token.slice(-12)}:${selectedCompanyId ?? ""}`
      : ""

  return { ready, sessionKey }
}

const MART_META_REFETCH_MS = 60_000

export function useMartMeta() {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "mart-meta", sessionKey],
    queryFn: () => dashboardService.getMartMeta(),
    enabled: ready,
    refetchInterval: MART_META_REFETCH_MS,
    ...dashboardQueryOptions,
  })
}

export function useKPI() {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "kpi", sessionKey],
    queryFn: () => dashboardService.getKPI(),
    enabled: ready,
    ...dashboardQueryOptions,
  })
}

export function useDebtTrend(months: number = 12) {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "debt-trend", sessionKey, months],
    queryFn: () => dashboardService.getDebtTrend(months),
    enabled: ready,
    ...dashboardQueryOptions,
  })
}

export function useTopRisk(limit: number = 5) {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "top-risk", sessionKey, limit],
    queryFn: () => dashboardService.getTopRisk(limit),
    enabled: ready,
    ...dashboardQueryOptions,
  })
}

export function useDebtDistribution() {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "debt-distribution", sessionKey],
    queryFn: () => dashboardService.getDebtDistribution(),
    enabled: ready,
    ...dashboardQueryOptions,
  })
}

export function useReceivablesOverview(months: number = 12) {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "receivables-overview", sessionKey, months],
    queryFn: () => dashboardService.getReceivablesOverview(months),
    enabled: ready,
    ...dashboardQueryOptions,
  })
}

export function useAlerts(limit: number = 10, queryOpts?: { enabled?: boolean }) {
  const { ready, sessionKey } = useDashboardSession()
  const extraEnabled = queryOpts?.enabled !== false
  return useQuery({
    queryKey: ["dashboard", "alerts", sessionKey, limit],
    queryFn: () => dashboardService.getAlerts(limit),
    enabled: ready && extraEnabled,
    ...dashboardQueryOptions,
    refetchInterval: 120_000,
  })
}

export function useTasks(limit: number = 5, queryOpts?: { enabled?: boolean }) {
  const { ready, sessionKey } = useDashboardSession()
  const extraEnabled = queryOpts?.enabled !== false
  return useQuery({
    queryKey: ["dashboard", "tasks", sessionKey, limit],
    queryFn: () => dashboardService.getTasks(limit),
    enabled: ready && extraEnabled,
    ...dashboardQueryOptions,
  })
}

export function useAIInsight() {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "ai-insight", sessionKey],
    queryFn: () => dashboardService.getAIInsight(),
    enabled: ready,
    ...dashboardQueryOptions,
  })
}

export function useCashflowForecast() {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "cashflow-forecast", sessionKey],
    queryFn: () => dashboardService.getCashflowForecast(),
    enabled: ready,
    ...dashboardQueryOptions,
  })
}

export function useRevenueForecast() {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "revenue-forecast", sessionKey],
    queryFn: () => dashboardService.getRevenueForecast(),
    enabled: ready,
    ...dashboardQueryOptions,
  })
}

export function useAskCopilot() {
  return useMutation({
    mutationFn: (payload: {
      question: string
      dashboardYear?: number
      highRiskCount?: number
      debtTrendPct?: number
    }) =>
      dashboardService.askCopilot(payload.question, {
        dashboardYear: payload.dashboardYear,
        highRiskCount: payload.highRiskCount,
        debtTrendPct: payload.debtTrendPct,
      }),
  })
}

export function useAskCopilotV2() {
  return useMutation({
    mutationFn: (payload: {
      question: string
      dashboardYear?: number
      highRiskCount?: number
      debtTrendPct?: number
      role?: "admin" | "accountant"
      /** Danh sách company_id để copilot merge dữ liệu nhiều công ty */
      companyIds?: string[]
    }) =>
      dashboardService.askCopilotV2(payload.question, {
        dashboardYear: payload.dashboardYear,
        highRiskCount: payload.highRiskCount,
        debtTrendPct: payload.debtTrendPct,
        role: payload.role,
        companyIds: payload.companyIds,
      }),
  })
}

export function usePatchTaskState() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: dashboardService.patchTaskState,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["dashboard", "tasks"] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "reminder-calendar"] })
    },
  })
}

export function useCreateCustomTask() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: dashboardService.createCustomTask,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["dashboard", "tasks"] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "reminder-calendar"] })
    },
  })
}

export function useCreateRecoveryTasks() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (limit: number) => dashboardService.createRecoveryTasks(limit),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["dashboard", "tasks"] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "reminder-calendar"] })
    },
  })
}

export function useExportSummaryCsv() {
  return useMutation({
    mutationFn: () => dashboardService.downloadExportSummaryCsv(),
  })
}

export function useExportSummaryXlsx() {
  return useMutation({
    mutationFn: () => dashboardService.downloadExportSummaryXlsx(),
  })
}

export function useRiskExplain(customerId?: string | null) {
  const { ready, sessionKey } = useDashboardSession()
  const id = (customerId ?? "").trim()
  return useQuery({
    queryKey: ["dashboard", "risk-explain", sessionKey, id],
    queryFn: () => dashboardService.getRiskExplain(id || undefined),
    enabled: ready,
    ...dashboardQueryOptions,
  })
}

export function useEarlyWarningExplain(customerId?: string | null, nTop: number = 5) {
  const { ready, sessionKey } = useDashboardSession()
  const id = (customerId ?? "").trim()
  return useQuery({
    queryKey: ["dashboard", "early-warning-explain", sessionKey, id, nTop],
    queryFn: () => dashboardService.getEarlyWarningExplain(id, nTop),
    enabled: ready && id.length > 0,
    ...dashboardQueryOptions,
  })
}

export function useActivityTimeline(limit: number = 12) {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "activity-timeline", sessionKey, limit],
    queryFn: () => dashboardService.getActivityTimeline(limit),
    enabled: ready,
    refetchInterval: 120_000,
    ...dashboardQueryOptions,
  })
}

export function useReminderCalendar(weekStartISO?: string, queryOpts?: { enabled?: boolean }) {
  const { ready, sessionKey } = useDashboardSession()
  const extraEnabled = queryOpts?.enabled !== false
  return useQuery({
    queryKey: ["dashboard", "reminder-calendar", sessionKey, weekStartISO ?? ""],
    queryFn: () => dashboardService.getReminderCalendar(weekStartISO),
    enabled: ready && extraEnabled,
    ...dashboardQueryOptions,
  })
}

export function useNotifications(queryOpts?: { enabled?: boolean }) {
  const { ready, sessionKey } = useDashboardSession()
  const extraEnabled = queryOpts?.enabled !== false
  return useQuery({
    queryKey: ["dashboard", "notifications", sessionKey],
    queryFn: () => dashboardService.getNotifications(),
    enabled: ready && extraEnabled,
    refetchInterval: 90_000,
    ...dashboardQueryOptions,
  })
}

export function useRiskCustomers(queryOpts?: { enabled?: boolean }) {
  const { ready, sessionKey } = useDashboardSession()
  const extraEnabled = queryOpts?.enabled !== false
  return useQuery({
    queryKey: ["dashboard", "risk-customers", sessionKey],
    queryFn: () => dashboardService.getRiskCustomers(),
    enabled: ready && extraEnabled,
    ...dashboardQueryOptions,
  })
}

export function useCustomerDirectory(queryOpts?: { enabled?: boolean }) {
  const { ready, sessionKey } = useDashboardSession()
  const extraEnabled = queryOpts?.enabled !== false
  return useQuery({
    queryKey: ["dashboard", "customer-directory", sessionKey],
    queryFn: () => dashboardService.getCustomerDirectory(),
    enabled: ready && extraEnabled,
    ...dashboardQueryOptions,
  })
}

export function useCustomerPayments(
  customerId: string | undefined,
  options?: { enabled?: boolean }
) {
  const { ready, sessionKey } = useDashboardSession()
  const id = (customerId ?? "").trim()
  const extra = options?.enabled ?? true
  return useQuery({
    queryKey: ["dashboard", "customer-payments", sessionKey, id],
    queryFn: () => dashboardService.getCustomerPayments(id),
    enabled: ready && id.length > 0 && extra,
    ...dashboardQueryOptions,
  })
}

export function useUpdateAlertStatus() {
  const qc = useQueryClient()
  const { sessionKey } = useDashboardSession()
  return useMutation({
    mutationFn: ({
      alertId,
      status,
      resolvedAt,
    }: {
      alertId: string
      status: "pending" | "processing" | "done"
      resolvedAt?: string
    }) => dashboardService.patchAlertStatus(alertId, status, resolvedAt),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["dashboard", "alerts", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "notifications", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "activity-timeline", sessionKey] })
    },
  })
}

export function usePatchReceivableState() {
  const qc = useQueryClient()
  const { sessionKey } = useDashboardSession()
  return useMutation({
    mutationFn: dashboardService.patchReceivableState,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["dashboard", "risk-customers", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "customer-directory", sessionKey] })
    },
  })
}

export function useCollectReceivablePayment() {
  const qc = useQueryClient()
  const { sessionKey } = useDashboardSession()
  return useMutation({
    mutationFn: dashboardService.collectReceivablePayment,
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["dashboard", "tasks", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "kpi", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "debt-trend", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "top-risk", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "risk-customers", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "customer-directory", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "receivables-overview", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "cashflow-forecast", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "ai-insight", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "reminder-calendar", sessionKey] })
      void qc.invalidateQueries({ queryKey: ["dashboard", "activity-timeline", sessionKey] })
    },
  })
}

export function useSimulationScenario() {
  return useMutation({
    mutationFn: (inputs: {
      overdue_relief_pct: number
      collection_boost_pct: number
      delay_improve_days: number
    }) => dashboardService.postSimulation(inputs),
  })
}

export function useSHAPGlobal() {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "shap-global", sessionKey],
    queryFn: () => dashboardService.getSHAPGlobal(),
    enabled: ready,
    staleTime: 5 * 60 * 1000,
    gcTime: 15 * 60 * 1000,
    retry: 1,
  })
}

export function useSHAPBeeswarm() {
  const { ready, sessionKey } = useDashboardSession()
  return useQuery({
    queryKey: ["dashboard", "shap-beeswarm", sessionKey],
    queryFn: () => dashboardService.getSHAPBeeswarm(),
    enabled: ready,
    staleTime: 5 * 60 * 1000,
    gcTime: 15 * 60 * 1000,
    retry: 1,
  })
}
