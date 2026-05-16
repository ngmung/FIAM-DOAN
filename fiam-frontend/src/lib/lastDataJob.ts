/** Job upload gần nhất — đồng bộ với trang Trạng thái xử lý (sessionStorage). */

export const LAST_DATA_JOB_KEY = "fiam_last_data_job"

export type LastDataJobMode = "initial" | "refresh"

export type LastDataJob = {
  jobId: string
  fileName: string
  category: string
  categoryLabel: string
  rowCount: number
  warnRows: number
  errRows: number
  strictQualityPct: number
  startedAt: string
  finishedAt?: string
  uploaderName?: string
  mode: LastDataJobMode
  errorMessage?: string
  martApplied?: boolean
  ingestionRan?: boolean
  sizeLabel?: string
}

export function categoryToLabel(category: string): string {
  const m: Record<string, string> = {
    sales: "Bán hàng & Doanh thu",
    payment: "Thu tiền & Ngân hàng",
    master: "Danh mục khách hàng",
    aging: "Công nợ",
  }
  return m[category] ?? category
}

export function makeJobId(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0")
  return `JOB_${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}_${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`
}

export function loadLastDataJob(): LastDataJob | null {
  try {
    const raw = sessionStorage.getItem(LAST_DATA_JOB_KEY)
    if (!raw) return null
    const o = JSON.parse(raw) as LastDataJob
    if (!o || typeof o.fileName !== "string" || typeof o.startedAt !== "string") return null
    return o
  } catch {
    return null
  }
}

export function saveLastDataJob(job: LastDataJob): void {
  try {
    sessionStorage.setItem(LAST_DATA_JOB_KEY, JSON.stringify(job))
  } catch {
    /* quota / private mode */
  }
}

export function clearLastDataJob(): void {
  try {
    sessionStorage.removeItem(LAST_DATA_JOB_KEY)
  } catch {
    /* ignore */
  }
}
