export type LoginPayload = {
  username: string
  password: string
}

export type LoginResponse = {
  ok: boolean
  redirect_url?: string
  message?: string
  // Các field tôi sẽ đề xuất bạn thêm vào Flask:
  token?: string
  user?: {
    id: number
    username: string
    full_name: string
    initials: string
    role: "admin" | "superadmin" | "accountant"
    company_id?: number
    company_name?: string
  }
}