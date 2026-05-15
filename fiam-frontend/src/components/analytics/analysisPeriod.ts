export const PERIOD_OPTS = ["3 tháng gần nhất", "6 tháng gần nhất", "12 tháng gần nhất"] as const

export type AnalysisPeriodLabel = (typeof PERIOD_OPTS)[number]

export function periodToMonths(p: AnalysisPeriodLabel): number {
  if (p.startsWith("3")) return 3
  if (p.startsWith("12")) return 12
  return 6
}
