export type AlertProcessStatus = "pending" | "processing" | "done"

export const ALERT_STATUS_STORAGE_KEY = "fiam-alert-status-v1"
export const ALERT_STATUS_CHANGED_EVENT = "fiam-alert-status-changed"

export function loadAlertStatuses(): Record<string, AlertProcessStatus> {
  try {
    const raw = localStorage.getItem(ALERT_STATUS_STORAGE_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw) as unknown
    if (!parsed || typeof parsed !== "object") return {}
    return parsed as Record<string, AlertProcessStatus>
  } catch {
    return {}
  }
}

export function saveAlertStatuses(next: Record<string, AlertProcessStatus>) {
  try {
    localStorage.setItem(ALERT_STATUS_STORAGE_KEY, JSON.stringify(next))
    window.dispatchEvent(new CustomEvent(ALERT_STATUS_CHANGED_EVENT))
  } catch {
    // ignore localStorage errors
  }
}
