import { create } from "zustand"
import { useAuthStore } from "@/stores/authStore"

type SelectedCompanyState = {
  selectedCompanyId: string | null
  selectedCompanyName: string | null
  setSelectedCompany: (id: string, name?: string | null) => void
  clearSelection: () => void
  /**
   * Validate the stored selection against `validIds`.
   * - If stored ID is still valid: keep it (optionally update name from nameMap).
   * - If only one ID in validIds: auto-select it.
   * - Otherwise: clear.
   */
  hydrate: (validIds: string[], nameMap?: Record<string, string>) => void
}

const STORAGE_KEY = "fiam_selected_company"

export const useSelectedCompanyStore = create<SelectedCompanyState>((set) => ({
  selectedCompanyId: null,
  selectedCompanyName: null,

  setSelectedCompany: (id, name) => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ id, name: name ?? null }))
    set({ selectedCompanyId: id, selectedCompanyName: name ?? null })
  },

  clearSelection: () => {
    localStorage.removeItem(STORAGE_KEY)
    set({ selectedCompanyId: null, selectedCompanyName: null })
  },

  hydrate: (validIds, nameMap) => {
    if (!validIds.length) {
      set({ selectedCompanyId: null, selectedCompanyName: null })
      return
    }
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) {
      try {
        const parsed = JSON.parse(raw) as { id: string; name: string | null }
        if (parsed.id && validIds.includes(parsed.id)) {
          const name = nameMap?.[parsed.id] ?? parsed.name
          set({ selectedCompanyId: parsed.id, selectedCompanyName: name ?? null })
          return
        }
      } catch { /* ignore malformed storage */ }
    }
    // Auto-select when there is exactly one company
    if (validIds.length === 1) {
      const autoId = validIds[0]
      const autoName = nameMap?.[autoId] ?? null
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ id: autoId, name: autoName }))
      set({ selectedCompanyId: autoId, selectedCompanyName: autoName })
    }
  },
}))

// Synchronous hydration at module-load time so the first render already knows the company.
// authStore.hydrate() runs at its own module-load level; by the time this module is evaluated
// authStore's state is already populated from localStorage.
if (typeof window !== "undefined") {
  const user = useAuthStore.getState().user
  if (user?.company_ids?.length) {
    useSelectedCompanyStore.getState().hydrate(user.company_ids)
  }
}
