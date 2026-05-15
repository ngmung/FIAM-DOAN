/** Khớp tenant_status.json / API — lifecycle SaaS tenant */

export type TenantStatus =
  | "EMPTY"
  | "UPLOADED"
  | "VALIDATED"
  | "PROCESSING"
  | "MART_READY"
  | "ACTIVE"

export type TenantPipeline = {
  uploaded: boolean
  validated: boolean
  mapped: boolean
  etl_running: boolean
  mart_generated: boolean
  dashboard_active: boolean
}

export type TenantOnboarding = {
  sales_uploaded: boolean
  payment_uploaded: boolean
  master_uploaded: boolean
  data_verified: boolean
  mart_created: boolean
  dashboard_on: boolean
}

export type TenantSnapshot = {
  tenant_status: TenantStatus
  pipeline: TenantPipeline
  onboarding: TenantOnboarding
  updated_at?: string
  company_id: string
}
