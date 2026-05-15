import apiClient from "@/lib/axios"
import type { TenantSnapshot } from "@/types/tenant"

export const tenantService = {
  async getStatus(): Promise<TenantSnapshot | null> {
    const { data } = await apiClient.get<{ ok: boolean; data?: TenantSnapshot }>(
      "/dashboard/tenant/status"
    )
    return data.ok && data.data ? data.data : null
  },
}
