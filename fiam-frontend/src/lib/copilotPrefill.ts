/** CustomEvent trên window — AICopilotBox lắng nghe để điền câu hỏi (vd. từ Top risk). */
export const COPILOT_PREFILL_EVENT = "fiam:copilot-prefill"

export type CopilotPrefillDetail = {
  question: string
}

export function dispatchCopilotPrefill(question: string) {
  window.dispatchEvent(
    new CustomEvent<CopilotPrefillDetail>(COPILOT_PREFILL_EVENT, {
      detail: { question },
    })
  )
}
