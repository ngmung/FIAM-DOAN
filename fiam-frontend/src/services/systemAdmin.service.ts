import apiClient from "@/lib/axios"

/**
 * SuperAdmin — gọi `/api/system/*` trên cùng `apiClient` (base `/api`).
 * Định tuyến Flask: `app/api/auth_api.py` (hàm `api_system_*`).
 *
 * - listPipelineJobs → GET `/system/pipeline-jobs` — mỗi tenant một snapshot từ workspace
 *   (`get_tenant_api_payload` / `sync_tenant_record_from_disk`), không phải bảng job riêng.
 * - Ma trận quyền: dùng `companyAdmin.service` GET/PUT `/company/permissions` với `params.company_id`
 *   (SuperAdmin bắt buộc có `?company_id=` theo `_company_scope`).
 */
export type SuperAdminOverview = {
  companies: {
    total: number
    by_status: Record<string, number>
    pending_preview: Array<{
      id: string
      name: string
      city: string | null
      industry: string | null
      status: string
      created_at?: string | null
    }>
    recent: Array<{
      id: string
      name: string
      status: string
      created_at?: string | null
    }>
  }
  users: {
    total: number
    by_role: Record<string, number>
  }
}

export type SystemCompanyRow = {
  id: string
  name: string
  tax: string | null
  city: string | null
  industry: string | null
  email: string | null
  phone: string | null
  status: string
  owner_user_id: number | null
  rejected_reason: string | null
  approved_by: string | null
  approved_at: string | null
  created_at: string | null
}

export type SystemUserRow = {
  id: number
  username: string
  full_name: string
  email: string
  phone: string | null
  role: string
  status: string
  created_at: string | null
  company_ids: string | null
  initials?: string | null
  invited_at?: string | null
  invited_by?: string | null
}

export type AuditEventCategory =
  | "auth"
  | "data"
  | "permission"
  | "security"
  | "pipeline"
  | "system"

export type AuditSeverity = "info" | "warning" | "critical"

export type AuditResult = "success" | "failure"

export type SystemAuditRow = {
  id: number
  username: string | null
  action: string | null
  detail: string | null
  created_at: string | null
  event_category?: AuditEventCategory
  severity?: AuditSeverity
  result?: AuditResult | string
  tenant_id?: string | null
  tenant_name?: string | null
  ip?: string | null
  role_hint?: string | null
  user_agent?: string | null
}

export type SystemPublicConfig = {
  FIAM_DEFAULT_COMPANY_ID: string
  FIAM_USE_DEMO_MART_WHEN_EMPTY: string
  STREAMLIT_URL: string
  max_upload_mb: number
  db_name: string
}

export type PlatformKpis = {
  total_companies: number
  active: number
  inactive_data: number
  locked: number
  onboarding: number
  pipeline_running: number
  pipeline_failed_today: number
  data_storage_bytes: number
  ai_jobs_today?: number
}

export type PlatformKpiCard = {
  key: string
  title: string
  value?: number
  value_bytes?: number
  subtitle: string
  trend: "up" | "down" | "flat"
  status: "ok" | "warn" | "bad" | "neutral"
}

export type AIQualitySummary = {
  total_scored: number
  message?: string
  base_avg?: number
  lora_avg?: number
  lora_wins?: number
  base_wins?: number
  ties?: number
  lora_win_rate?: number
  base_win_rate?: number
  tie_rate?: number
  breakdown?: Record<string, {
    n: number
    base_avg: number
    lora_avg: number
    lora_wins: number
    base_wins: number
    ties: number
  }>
}

export type SystemHealthRow = {
  id: string
  label: string
  state: string
  detail: string
}

export type TenantAttentionRow = {
  tenant_id: string
  tenant_name: string
  issue: string
  severity: "low" | "medium" | "high"
  action_label: string
  action_path: string
}

export type PlatformRecentCompany = {
  company_id: string
  name?: string
  ui_status?: string
  db_status?: string
  admin_name?: string | null
  plan_code?: string
  storage_bytes?: number
  mart_ok?: boolean
  pipeline_status?: string
  pipeline_step?: string
  last_sync_at?: string | null
}

export type PlatformDashboard = {
  kpis: PlatformKpis
  kpi_cards?: PlatformKpiCard[]
  system_health?: SystemHealthRow[]
  tenants_trend?: {
    eligible: boolean
    distinct_months?: number
    title: string
    hint?: string | null
  }
  tenant_mini_table?: Array<{
    company_id?: string
    name?: string
    ui_status?: string
    has_data?: boolean
    plan_code?: string
  }>
  tenants_attention?: TenantAttentionRow[]
  recent_audit?: Array<{
    id?: number
    username?: string | null
    action?: string | null
    detail?: string | null
    created_at?: string | null
  }>
  recent_companies?: PlatformRecentCompany[]
  running_pipelines?: PipelineJobRow[]
  charts: {
    tenants_by_month: Array<{ month: string; count: number }>
    pipeline: { success: number; failed: number }
    usage_by_company: Array<{
      company_id?: string
      name?: string
      storage_gb?: number
      ai_calls?: number
    }>
  }
  alerts: Array<{ level: string; title: string; detail: string }>
}

export type TenantAiInsight = {
  severity: "ok" | "warn" | "critical" | "info"
  text: string
}

export type TenantDirectoryRow = {
  company_id: string
  name?: string
  db_status?: string
  ui_status?: string
  admin_name?: string | null
  admin_email?: string | null
  user_count?: number
  plan_code?: string
  has_data?: boolean
  mart_count?: number
  tenant_status?: string
  last_sync_at?: string | null
  created_at?: string | null
  storage_bytes?: number
  storage_quota_bytes?: number
  pipeline_ui_status?: string
  pipeline_error?: string | null
  lifecycle_key?: string
  lifecycle_label?: string
  health?: string
  ai_insights?: TenantAiInsight[]
}

export type CompanyAdminRow = {
  user_id: number
  username: string
  full_name?: string
  email?: string
  user_status?: string
  company_id?: string
  company_name?: string
  company_status?: string
  invited_at?: string | null
  created_at?: string | null
  plan_code?: string
  mart_count?: number
  staff_count?: number
  pipeline_ui_status?: string
  tenant_health?: string
  tenant_last_sync_at?: string | null
  pipeline_health_key?: string
}

export type PipelineJobRow = {
  id: string
  tenant_id: string
  tenant_name?: string
  job_type: string
  data_kind: string
  status: string
  current_step?: string
  stage_index?: number
  progress_pct?: number
  started_at?: string | null
  duration_sec?: number | null
  error_message?: string | null
  updated_at?: string | null
}

export type UsageRow = {
  company_id: string
  company_name?: string
  plan?: string
  user_limit?: number
  storage_bytes?: number
  rows_processed?: number
  api_calls_30d?: number
  ai_calls_30d?: number
}

export type PlatformControlPanel = {
  generated_at: string
  runtime: {
    python_version: string
    app_version: string
    environment: string
    timezone: string
  }
  api: {
    state: string
    db_ping_ms: number | null
    db_ok: boolean
    db_label: string
  }
  smtp: {
    state: string
    host: string
    port: string
    tls: boolean
    username_set: boolean
    password_set: boolean
    sender: string
    detail: string
  }
  ai: {
    state: string
    provider: string
    model: string
    api_key_configured: boolean
    mode: string
    usage_jobs_today: number
    usage_pct_hint: number
    monthly_quota_pct_hint: number
  }
  storage: {
    data_bytes: number
    disk_used_pct: number | null
    disk_free_gb: number | null
    data_dir_ok: boolean
  }
  pipeline: {
    running_jobs: number
    tracked_jobs: number
  }
  retention: {
    audit_days: number
    job_log_days: number
    mart_cleanup_days: number
    backup_interval_hours: number
  }
  backup: {
    auto: boolean
    last_note: string | null
    cron_hint: string
  }
  flags: {
    maintenance_mode: boolean
    disable_signup: boolean
    virus_scan_upload: boolean
  }
  upload: {
    max_mb: number
    allowed_ext: string[]
  }
  security?: {
    jwt_secret_configured: boolean
  }
}

export type BackupSnapshotRow = {
  id: string
  created_at: string
  type: string
  scope: string
  tenant_id: string | null
  size_bytes: number
  compressed_bytes: number
  compression_pct: number
  status: string
  checksum_algo: string
  encrypted: boolean
  signed_manifest: boolean
}

export type BackupDashboardPayload = {
  generated_at: string
  demo_notice: string
  kpis: {
    health: string
    last_success_at: string | null
    running_jobs: number
    pending_snapshots: number
    failed_recent_window: number
    total_backup_raw_bytes: number
    total_backup_compressed_bytes: number
    compression_pct_nominal: number
    recovery_points_30d: number
    cloud_sync: string
    cloud_target: string | null
    workspace_data_bytes: number
  }
  schedule: {
    auto_enabled: boolean
    interval_hours: number
    daily_time_local: string
    weekly_full_enabled: boolean
    retention_days: number
    encryption: string
    checksum_algo: string
    signed_manifests: boolean
  }
  jobs_summary: {
    success: number
    failed: number
    pending: number
    running: number
  }
  snapshots: BackupSnapshotRow[]
  storage_breakdown_pct: {
    backup: number
    tenant_data: number
    free: number
  }
  growth: Array<{ month: string; backup_bytes: number; snapshot_count: number }>
  recent_activity: Array<{ at: string; user: string; text: string }>
}

export const systemAdminService = {
  async getOverview(): Promise<SuperAdminOverview> {
    const { data } = await apiClient.get<{ ok: boolean; data: SuperAdminOverview }>(
      "/system/overview"
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được tổng quan.")
    return data.data
  },

  async listCompanies(params?: {
    status?: string
    limit?: number
    offset?: number
  }): Promise<SystemCompanyRow[]> {
    const { data } = await apiClient.get<{ ok: boolean; data: SystemCompanyRow[] }>(
      "/system/companies",
      { params }
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được danh sách công ty.")
    return data.data
  },

  async listUsers(params?: { limit?: number; offset?: number }): Promise<SystemUserRow[]> {
    const { data } = await apiClient.get<{ ok: boolean; data: SystemUserRow[] }>(
      "/system/users",
      { params }
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được danh sách người dùng.")
    return data.data
  },

  async getAuditLog(params?: {
    limit?: number
    offset?: number
  }): Promise<{ data: SystemAuditRow[]; hint: string | null }> {
    const { data } = await apiClient.get<{
      ok: boolean
      data: SystemAuditRow[]
      hint?: string | null
    }>("/system/audit-log", { params })
    if (!data.ok || !Array.isArray(data.data)) throw new Error("Không đọc được audit log.")
    return { data: data.data, hint: data.hint ?? null }
  },

  async getPublicConfig(): Promise<SystemPublicConfig> {
    const { data } = await apiClient.get<{ ok: boolean; data: SystemPublicConfig }>(
      "/system/public-config"
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được cấu hình.")
    return data.data
  },

  async getControlPanel(): Promise<PlatformControlPanel> {
    const { data } = await apiClient.get<{ ok: boolean; data: PlatformControlPanel }>(
      "/system/control-panel"
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được control panel.")
    return data.data
  },

  async getBackupDashboard(): Promise<BackupDashboardPayload> {
    const { data } = await apiClient.get<{ ok: boolean; data: BackupDashboardPayload }>(
      "/system/backup-dashboard"
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được trung tâm sao lưu.")
    return data.data
  },

  async backupOps(body: {
    action: string
    snapshot_id?: string
  }): Promise<{ ok: boolean; message?: string }> {
    const { data } = await apiClient.post<{ ok: boolean; message?: string }>(
      "/system/backup-ops",
      body
    )
    return data
  },

  async probeSmtp(): Promise<{ ok: boolean; message?: string }> {
    const { data } = await apiClient.post<{ ok: boolean; message?: string }>("/system/smtp-probe")
    return data
  },

  async platformOps(action: string): Promise<{ ok: boolean; message?: string }> {
    const { data } = await apiClient.post<{ ok: boolean; message?: string }>("/system/platform-ops", {
      action,
    })
    return data
  },

  async patchCompanyStatus(
    companyId: string,
    body: { status: string; rejected_reason?: string }
  ): Promise<{ ok: boolean; message?: string }> {
    const { data } = await apiClient.patch<{ ok: boolean; message?: string }>(
      `/system/companies/${encodeURIComponent(companyId)}`,
      body
    )
    return data
  },

  async getPlatformDashboard(): Promise<PlatformDashboard> {
    const { data } = await apiClient.get<{ ok: boolean; data: PlatformDashboard }>(
      "/system/platform-dashboard"
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được dashboard nền tảng.")
    return data.data
  },

  async listTenantsDirectory(): Promise<TenantDirectoryRow[]> {
    const { data } = await apiClient.get<{ ok: boolean; data: TenantDirectoryRow[] }>(
      "/system/tenants-directory"
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được danh sách tenant.")
    return data.data
  },

  async listCompanyAdmins(): Promise<CompanyAdminRow[]> {
    const { data } = await apiClient.get<{ ok: boolean; data: CompanyAdminRow[] }>(
      "/system/company-admins"
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được admin công ty.")
    return data.data
  },

  async listPipelineJobs(): Promise<PipelineJobRow[]> {
    const { data } = await apiClient.get<{ ok: boolean; data: PipelineJobRow[] }>(
      "/system/pipeline-jobs"
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được pipeline jobs.")
    return data.data
  },

  async listUsageSnapshot(): Promise<UsageRow[]> {
    const { data } = await apiClient.get<{ ok: boolean; data: UsageRow[] }>(
      "/system/usage-snapshot"
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được usage.")
    return data.data
  },

  async getAIQualitySummary(): Promise<AIQualitySummary> {
    const { data } = await apiClient.get<{ ok: boolean; data: AIQualitySummary }>(
      "/system/ai-quality-summary"
    )
    if (!data.ok || !data.data) throw new Error("Không đọc được AI quality summary.")
    return data.data
  },

  async bootstrapTenant(body: {
    company_id: string
    company_name: string
    tax_code?: string
    industry?: string
    admin_username: string
    admin_password: string
    admin_email: string
    admin_full_name: string
    plan_code: string
  }): Promise<{ ok: boolean; message?: string; data?: { company_id: string; admin_user_id: number } }> {
    const { data } = await apiClient.post("/system/bootstrap-tenant", body)
    return data
  },
}
