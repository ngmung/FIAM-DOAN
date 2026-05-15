import { Check, Loader2, AlertCircle } from "lucide-react"
import { cn } from "@/lib/utils"

export type StepperStepState = "pending" | "active" | "done" | "loading" | "error" | "skipped"

export type StepperStep = {
  label: string
  state: StepperStepState
  at?: string
}

type Props = { steps: StepperStep[] }

export function PipelineStepper({ steps }: Props) {
  return (
    <div className="overflow-x-auto rounded-xl border border-gray-200 bg-white px-3 py-4 shadow-sm">
      <div className="flex min-w-[620px] items-start justify-between gap-1">
        {steps.map((step, idx) => (
          <div key={idx} className="flex flex-1 flex-col items-center gap-2 text-center px-0.5">
            <div className={cn(
              "flex h-9 w-9 items-center justify-center rounded-full border-2 text-xs font-bold transition-colors",
              step.state === "done" && "border-emerald-500 bg-emerald-50 text-emerald-700",
              step.state === "active" && "border-violet-600 bg-violet-50 text-violet-800",
              step.state === "loading" && "border-violet-600 bg-violet-50",
              step.state === "error" && "border-red-400 bg-red-50",
              (step.state === "pending" || step.state === "skipped") && "border-gray-200 bg-gray-50 text-gray-400",
            )}>
              {step.state === "done" ? (
                <Check className="h-4 w-4" strokeWidth={2.5} />
              ) : step.state === "loading" ? (
                <Loader2 className="h-4 w-4 animate-spin text-violet-600" />
              ) : step.state === "error" ? (
                <AlertCircle className="h-4 w-4 text-red-500" />
              ) : step.state === "skipped" ? (
                <span className="text-base leading-none">—</span>
              ) : (
                <span>{idx + 1}</span>
              )}
            </div>
            <span className={cn(
              "text-[10px] font-semibold leading-tight max-w-[90px]",
              step.state === "done" && "text-emerald-800",
              (step.state === "active" || step.state === "loading") && "text-violet-800",
              step.state === "error" && "text-red-700",
              (step.state === "pending" || step.state === "skipped") && "text-gray-400",
            )}>
              {step.label}
            </span>
            {step.at && <span className="text-[9px] text-gray-400 tabular-nums">{step.at}</span>}
          </div>
        ))}
      </div>
    </div>
  )
}
