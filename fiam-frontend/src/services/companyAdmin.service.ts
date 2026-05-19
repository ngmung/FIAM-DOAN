import apiClient from "@/lib/axios"

export type CompanyProfileDto = {
  id: string
  name: string
  tax: string | null
  city: string | null
  industry: string | null
  phone: string | null
  email: string | null
  status: string
}

export type PermissionMatrixUser = {
  id: string
  name: string
  role: string
}

// ─── Multi-company management ────────────────────────────────────────────────

/** Một công ty khách hàng mà admin đang quản lý */
export type ClientCompany = {
  id: string
  name: string
  tax: string | null
  city: string | null
  industry: string | null
  phone: string | null
  email: string | null
  status: string
  created_at: string
  member_count?: number
}

/** Thành viên (user) của một công ty */
export type CompanyMember = {
  user_id: number
  username: string
  full_name: string
  role: string
  email: string | null
  status: string
  joined_at: string
}

export type CreateCompanyPayload = {
  name: string
  tax?: string
  industry?: string
  phone?: string
  city?: string
  email?: string
}

export const companyAdminService = {
  async getProfile(
    companyId?: string
  ): Promise<{ company: CompanyProfileDto; extra: Record<string, unknown> } | null> {
    const { data } = await apiClient.get<{
      ok: boolean
      company?: CompanyProfileDto
      extra?: Record<string, unknown>
    }>("/company/profile", {
      params: companyId ? { company_id: companyId } : undefined,
    })
    if (!data.ok || !data.company) return null
    return { company: data.company, extra: data.extra ?? {} }
  },

  async patchProfile(
    body: Record<string, unknown>,
    companyId?: string
  ): Promise<{ ok: boolean; message?: string }> {
    const { data } = await apiClient.patch<{ ok: boolean; message?: string }>(
      "/company/profile",
      body,
      { params: companyId ? { company_id: companyId } : undefined }
    )
    return data
  },

  /**
   * SuperAdmin phải truyền `companyId` (backend `_company_scope`: `?company_id=`).
   * CompanyAdmin có thể bỏ qua — lấy theo JWT.
   */
  async getPermissions(
    companyId?: string
  ): Promise<{
    users: PermissionMatrixUser[]
    grants: Record<string, Record<string, boolean>>
  } | null> {
    const { data } = await apiClient.get<{
      ok: boolean
      users?: PermissionMatrixUser[]
      grants?: Record<string, Record<string, boolean>>
    }>("/company/permissions", {
      params: companyId ? { company_id: companyId } : undefined,
    })
    if (!data.ok || !data.users || !data.grants) return null
    return { users: data.users, grants: data.grants }
  },

  /** SuperAdmin: truyền `companyId` giống GET. */
  async savePermissions(
    grants: Record<string, Record<string, boolean>>,
    companyId?: string
  ): Promise<{ ok: boolean; message?: string }> {
    const { data } = await apiClient.put<{ ok: boolean; message?: string }>(
      "/company/permissions",
      { grants },
      { params: companyId ? { company_id: companyId } : undefined }
    )
    return data
  },

  // ─── Multi-company management ──────────────────────────────────────────────

  /** Tất cả công ty user hiện tại đang quản lý (từ user_companies). */
  async listMyCompanies(): Promise<ClientCompany[]> {
    const { data } = await apiClient.get<{ ok: boolean; companies: ClientCompany[]; message?: string }>("/companies")
    if (!data.ok) throw new Error(data.message ?? "Không tải được danh sách công ty")
    return data.companies ?? []
  },

  /** Tạo công ty khách hàng mới; backend tự gán creator vào user_companies. */
  async createClientCompany(
    body: CreateCompanyPayload
  ): Promise<{ ok: boolean; message: string; company_id?: string }> {
    const { data } = await apiClient.post<{
      ok: boolean; message: string; company_id?: string
    }>("/companies", body)
    return data
  },

  /** Danh sách thành viên của một công ty. */
  async getCompanyMembers(companyId: string): Promise<CompanyMember[]> {
    const { data } = await apiClient.get<{ ok: boolean; members: CompanyMember[] }>(
      `/companies/${encodeURIComponent(companyId)}/members`
    )
    return data.ok ? (data.members ?? []) : []
  },

  /** Gán user vào công ty. */
  async addCompanyMember(
    companyId: string,
    userId: number
  ): Promise<{ ok: boolean; message: string }> {
    const { data } = await apiClient.post<{ ok: boolean; message: string }>(
      `/companies/${encodeURIComponent(companyId)}/members`,
      { user_id: userId }
    )
    return data
  },

  /** Gỡ user khỏi công ty. */
  async removeCompanyMember(
    companyId: string,
    userId: number
  ): Promise<{ ok: boolean; message: string }> {
    const { data } = await apiClient.delete<{ ok: boolean; message: string }>(
      `/companies/${encodeURIComponent(companyId)}/members/${userId}`
    )
    return data
  },
}
