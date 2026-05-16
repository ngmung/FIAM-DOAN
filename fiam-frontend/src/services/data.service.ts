import apiClient from "@/lib/axios"
import type { AxiosError } from "axios"

export type DataUploadCategory = "sales" | "payment" | "master" | "aging"

export type UploadSavedMeta = {
  name: string
  stored_as: string
  path: string
  bytes: number
}

export type UploadResponse = {
  ok: boolean
  message?: string
  saved?: UploadSavedMeta[]
  category?: string
  apply_mart?: {
    ok: boolean
    message: string
    quality_report?: MartQualityReport
  } | null
}

export type MartQualityReport = {
  ok: boolean
  score: number
  rows?: number
  source?: string | null
  checked_at?: string
  issues: { code: string; message: string }[]
  metrics: Record<string, number>
}

export type IngestionResponse = {
  ok: boolean
  message?: string
  sync?: { landing_dir: string; copied: unknown[] }
  returncode?: number
  stdout?: string
  stderr?: string
}

export async function uploadDataFiles(formData: FormData): Promise<UploadResponse> {
  const { data } = await apiClient.post<UploadResponse>("/data/upload", formData, {
    timeout: 120_000,
  })
  return data
}

export async function runLandingIngestion(
  companyId?: string
): Promise<IngestionResponse> {
  const { data } = await apiClient.post<IngestionResponse>(
    "/data/run-ingestion",
    {},
    {
      timeout: 600_000,
      params:
        companyId && companyId.trim()
          ? { company_id: companyId.trim() }
          : undefined,
    }
  )
  return data
}

export async function getMartQuality(): Promise<MartQualityReport> {
  const { data } = await apiClient.get<{ ok: boolean; data: MartQualityReport }>("/data/mart-quality")
  if (!data?.ok || !data.data) {
    throw new Error("Không đọc được chất lượng mart")
  }
  return data.data
}

export type DataJobRow = {
  job_id: string
  company_id: string
  status: "queued" | "running" | "success" | "failed"
  created_at: string | null
  updated_at: string | null
  progress?: { step: string; pct: number }
}

export async function listDataJobs(): Promise<DataJobRow[]> {
  const { data } = await apiClient.get<{ ok: boolean; data: DataJobRow[] }>("/data/jobs")
  return data?.ok && Array.isArray(data.data) ? data.data : []
}

/** Backend route GET /api/data/jobs/{id} chưa được implement — sẽ trả 404. */
export async function getDataJob(id: string): Promise<DataJobRow | null> {
  try {
    const { data } = await apiClient.get<{ ok: boolean; data: DataJobRow }>(
      `/data/jobs/${encodeURIComponent(id)}`
    )
    return data?.ok && data.data ? data.data : null
  } catch {
    return null
  }
}

/** Backend route POST /api/data/jobs/{id}/cancel chưa được implement — sẽ trả 404. */
export async function cancelDataJob(id: string): Promise<{ ok: boolean; message?: string }> {
  const { data } = await apiClient.post<{ ok: boolean; message?: string }>(
    `/data/jobs/${encodeURIComponent(id)}/cancel`
  )
  return data
}

/** Lấy message lỗi từ API (JSON hoặc HTTP). */
export function formatDataApiError(err: unknown): string {
  const ax = err as AxiosError<{ message?: string; ok?: boolean }>
  const body = ax.response?.data
  if (body && typeof body === "object" && typeof body.message === "string") {
    return body.message
  }
  return ax.message || "Lỗi kết nối máy chủ."
}
