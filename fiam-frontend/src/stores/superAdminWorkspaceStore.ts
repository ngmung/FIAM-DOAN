import { create } from "zustand"

const STORAGE_KEY = "fiam_sa_workspace"

export type SuperAdminWorkspacePersist = {
  companyId: string
  companyName: string | null
}

type State = {
  companyId: string | null
  companyName: string | null
  enterWorkspace: (companyId: string, companyName?: string | null) => void
  exitWorkspace: () => void
  hydrate: () => void
}

export const useSuperAdminWorkspaceStore = create<State>((set) => ({
  companyId: null,
  companyName: null,

  enterWorkspace: (companyId, companyName) => {
    const id = String(companyId || "").trim()
    if (!id) return
    const name = companyName != null && String(companyName).trim() ? String(companyName).trim() : null
    const payload: SuperAdminWorkspacePersist = { companyId: id, companyName: name }
    localStorage.setItem(STORAGE_KEY, JSON.stringify(payload))
    set({ companyId: id, companyName: name })
  },

  exitWorkspace: () => {
    localStorage.removeItem(STORAGE_KEY)
    set({ companyId: null, companyName: null })
  },

  hydrate: () => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY)
      if (!raw) return
      const o = JSON.parse(raw) as Partial<SuperAdminWorkspacePersist>
      const id = o?.companyId != null ? String(o.companyId).trim() : ""
      if (!id) {
        localStorage.removeItem(STORAGE_KEY)
        return
      }
      set({
        companyId: id,
        companyName: o.companyName != null ? String(o.companyName) : null,
      })
    } catch {
      localStorage.removeItem(STORAGE_KEY)
    }
  },
}))

if (typeof window !== "undefined") {
  useSuperAdminWorkspaceStore.getState().hydrate()
}
