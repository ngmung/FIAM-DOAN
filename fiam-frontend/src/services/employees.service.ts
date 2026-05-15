import type { AxiosError } from "axios"
import apiClient from "@/lib/axios"

function axiosErrorMessage(error: unknown, fallback: string): string {
  const ax = error as AxiosError<{ message?: string }>
  const m = ax.response?.data?.message
  if (typeof m === "string" && m.trim()) return m.trim()
  if (typeof ax.message === "string" && ax.message.trim()) return ax.message.trim()
  return fallback
}

export type InvitationDto = {
  id: number
  company_id?: string
  email: string
  full_name: string
  role: string
  status: "pending" | "accepted" | "expired" | "cancelled" | "email_failed"
  sent_by: string | null
  sent_at: string | null
  accepted_at: string | null
  expires_at: string | null
}

export type EmployeeDto = {
  id: number
  username: string
  full_name: string
  email: string
  role: string
  initials: string | null
  status: string
  phone?: string | null
  joined_at?: string | null
}

export const employeesService = {
  async listEmployees(companyId?: string): Promise<EmployeeDto[]> {
    const { data } = await apiClient.get<{ ok: boolean; data: EmployeeDto[] }>(
      "/company/employees",
      companyId
        ? { params: { company_id: companyId } }
        : undefined
    )
    return data.ok && Array.isArray(data.data) ? data.data : []
  },

  async setEmployeeStatus(
    userId: number,
    status: "active" | "inactive",
    companyId?: string
  ): Promise<{ ok: boolean; message?: string }> {
    try {
      const { data } = await apiClient.patch<{
        ok: boolean
        message?: string
      }>(`/company/employees/${userId}`, { status }, {
        params: companyId ? { company_id: companyId } : undefined,
      })
      return data
    } catch (e: unknown) {
      const err = e as { response?: { data?: { message?: string } } }
      const msg = err.response?.data?.message
      return {
        ok: false,
        message: typeof msg === "string" ? msg : "Không cập nhật được trạng thái.",
      }
    }
  },

  /** Gỡ khỏi công ty; xóa user nếu không còn tenant — có thể mời lại cùng email. */
  async removeEmployeeFromCompany(
    userId: number,
    companyId?: string
  ): Promise<{ ok: boolean; message?: string }> {
    try {
      const { data } = await apiClient.delete<{ ok: boolean; message?: string }>(
        `/company/employees/${userId}`,
        { params: companyId ? { company_id: companyId } : undefined }
      )
      return data
    } catch (e: unknown) {
      const err = e as { response?: { data?: { message?: string } } }
      const msg = err.response?.data?.message
      return {
        ok: false,
        message:
          typeof msg === "string" ? msg : "Không gỡ được nhân viên.",
      }
    }
  },

  async listInvitations(companyId?: string): Promise<InvitationDto[]> {
    const { data } = await apiClient.get<{ ok: boolean; data: InvitationDto[] }>(
      "/invitations",
      companyId
        ? { params: { company_id: companyId } }
        : undefined
    )
    return data.ok && Array.isArray(data.data) ? data.data : []
  },

  async patchInvitation(
    id: number,
    body: { email?: string; full_name?: string; role?: string },
    companyId?: string
  ): Promise<void> {
    await apiClient.patch(`/invitations/${id}`, body, {
      params: companyId ? { company_id: companyId } : undefined,
    })
  },

  async resendInvitation(id: number, companyId?: string): Promise<void> {
    await apiClient.post(
      `/invitations/${id}/resend`,
      {},
      { params: companyId ? { company_id: companyId } : undefined }
    )
  },

  async cancelInvitation(id: number, companyId?: string): Promise<void> {
    await apiClient.post(
      `/invitations/${id}/cancel`,
      {},
      { params: companyId ? { company_id: companyId } : undefined }
    )
  },

  async deleteInvitation(id: number, companyId?: string): Promise<void> {
    await apiClient.delete(`/invitations/${id}`, {
      params: companyId ? { company_id: companyId } : undefined,
    })
  },
}

export type AcceptPreview = {
  email: string
  full_name: string
  role: string
  company_name?: string
}

export const invitePublicService = {
  async preview(token: string): Promise<AcceptPreview> {
    try {
      const { data } = await apiClient.get<{
        ok: boolean
        message?: string
        email?: string
        full_name?: string
        role?: string
        company_name?: string
      }>("/invitations/accept-preview", { params: { token } })
      if (!data.ok) {
        throw new Error(data.message ?? "Không tải được lời mời")
      }
      return {
        email: data.email ?? "",
        full_name: data.full_name ?? "",
        role: data.role ?? "",
        company_name: data.company_name,
      }
    } catch (e) {
      throw new Error(axiosErrorMessage(e, "Không tải được lời mời."))
    }
  },

  async accept(token: string, password: string): Promise<string> {
    try {
      const { data } = await apiClient.post<{ ok: boolean; username?: string; message?: string }>(
        "/invitations/accept",
        { token, password }
      )
      if (!data.ok) {
        throw new Error(data.message ?? "Không kích hoạt được")
      }
      return data.username ?? ""
    } catch (e) {
      throw new Error(axiosErrorMessage(e, "Không kích hoạt được."))
    }
  },
}
