import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useAuthStore } from "@/stores/authStore"
import { systemAdminService } from "@/services/systemAdmin.service"

export function useSuperAdminOverview() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "overview"],
    queryFn: () => systemAdminService.getOverview(),
    enabled,
    staleTime: 20_000,
  })
}

export function useSystemCompanies(status: string | undefined) {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "companies", status ?? "all"],
    queryFn: () =>
      systemAdminService.listCompanies({
        status: status && status !== "all" ? status : undefined,
        limit: 200,
      }),
    enabled,
  })
}

export function useSystemUsers() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "users"],
    queryFn: () => systemAdminService.listUsers({ limit: 500 }),
    enabled,
  })
}

export function useSystemAuditLog() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "audit"],
    queryFn: () => systemAdminService.getAuditLog({ limit: 450 }),
    enabled,
    staleTime: 12_000,
    refetchInterval: 20_000,
  })
}

export function useSystemPublicConfig() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "public-config"],
    queryFn: () => systemAdminService.getPublicConfig(),
    enabled,
    staleTime: 60_000,
  })
}

export function usePlatformControlPanel() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "control-panel"],
    queryFn: () => systemAdminService.getControlPanel(),
    enabled,
    staleTime: 12_000,
    refetchInterval: 25_000,
  })
}

export function useBackupDashboard() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "backup-dashboard"],
    queryFn: () => systemAdminService.getBackupDashboard(),
    enabled,
    staleTime: 15_000,
    refetchInterval: 35_000,
  })
}

export function useSmtpProbe() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: () => systemAdminService.probeSmtp(),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ["system", "control-panel"] })
    },
  })
}

export function usePatchCompanyStatus() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (args: {
      companyId: string
      status: string
      rejected_reason?: string
    }) => {
      const res = await systemAdminService.patchCompanyStatus(args.companyId, {
        status: args.status,
        rejected_reason: args.rejected_reason,
      })
      if (!res.ok) throw new Error(res.message || "Cập nhật thất bại")
      return res
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["system"] })
    },
  })
}

export function usePlatformDashboard() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "platform-dashboard"],
    queryFn: () => systemAdminService.getPlatformDashboard(),
    enabled,
    staleTime: 15_000,
  })
}

export function useTenantsDirectory() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "tenants-directory"],
    queryFn: () => systemAdminService.listTenantsDirectory(),
    enabled,
    staleTime: 12_000,
  })
}

export function useCompanyAdminsSuperadmin() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "company-admins"],
    queryFn: () => systemAdminService.listCompanyAdmins(),
    enabled,
  })
}

export function usePipelineJobs() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "pipeline-jobs"],
    queryFn: () => systemAdminService.listPipelineJobs(),
    enabled,
    refetchInterval: 20_000,
  })
}

export function useUsageSnapshot() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "usage-snapshot"],
    queryFn: () => systemAdminService.listUsageSnapshot(),
    enabled,
    staleTime: 30_000,
  })
}

export function useAIQualitySummary() {
  const role = useAuthStore((s) => s.user?.role)
  const enabled = role === "SuperAdmin"
  return useQuery({
    queryKey: ["system", "ai-quality-summary"],
    queryFn: () => systemAdminService.getAIQualitySummary(),
    enabled,
    staleTime: 60_000,
  })
}

export function useBootstrapTenant() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (body: Parameters<typeof systemAdminService.bootstrapTenant>[0]) => {
      const res = await systemAdminService.bootstrapTenant(body)
      if (!res.ok) throw new Error(res.message || "Tạo tenant thất bại")
      return res
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["system"] })
    },
  })
}
