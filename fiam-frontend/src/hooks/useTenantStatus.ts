import { useQuery, type UseQueryOptions } from "@tanstack/react-query"
import { tenantService } from "@/services/tenant.service"
import { useAuthStore } from "@/stores/authStore"
import { useSelectedCompanyStore } from "@/stores/selectedCompanyStore"
import type { TenantSnapshot } from "@/types/tenant"

export const tenantStatusQueryKey = ["tenant", "status"] as const

type TenantOpts = Pick<UseQueryOptions<TenantSnapshot | null>, "refetchInterval">

export function useTenantStatus(enabled = true, options?: TenantOpts) {
  const user = useAuthStore((s) => s.user)
  const token = useAuthStore((s) => s.token)
  const selectedCompanyId = useSelectedCompanyStore((s) => s.selectedCompanyId)
  const isSuper = user?.role === "SuperAdmin"

  return useQuery({
    // Include selectedCompanyId in key so the cache busts on company switch
    queryKey: [...tenantStatusQueryKey, selectedCompanyId],
    queryFn: () => tenantService.getStatus(),
    enabled: enabled && !isSuper && !!selectedCompanyId && !!token?.trim(),
    staleTime: 30_000,
    refetchInterval: options?.refetchInterval,
  })
}
