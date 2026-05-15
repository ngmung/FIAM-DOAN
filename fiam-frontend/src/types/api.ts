// Type wrapper chung cho mọi response từ Flask
export type ApiResponse<T> = {
  ok: boolean
  data?: T
  message?: string
}

// Type cho lỗi từ Flask
export type ApiError = {
  ok: false
  message: string
  code?: string
}