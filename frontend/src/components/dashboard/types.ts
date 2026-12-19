export interface DItem { id: string; label: string; date?: string; count?: number; path: string; step?: string; label_obj?: { it?: string; en?: string }; due_at?: string | null; window_start?: string | null; overdue?: boolean; remaining_seconds?: number | null }
export interface DGroup { key: string; count: number; items: DItem[]; link: string; pinned?: boolean; unit_applied?: boolean; unit_ignored?: boolean; documents?: number }
export interface Deadlines { groups: DGroup[]; soon_days: number }
export interface Counters { items: { key: string; count: number; link: string }[] }
export interface Band { code: string; min: number; max: number; tone?: string }
export interface Cell { probability: string; impact: string; count: number }
export interface RisksData {
  campaigns: { id: string; name: string; status: string; year: number | null }[]
  campaign: { id: string; name: string; status: string; year: number | null } | null
  scales?: { probability: { code: string; value: number }[]; impact: { code: string; value: number }[]; bands: Band[]; threshold: number }
  inherent?: Cell[]; current?: Cell[]; expected?: Cell[]
  bands?: { code: string; count: number }[]
  by_group?: { group: string; bands: { code: string; count: number }[]; total: number }[]
  top?: { id: string; scenario: string; name: string; group: string; score: number; band: string; label: string }[]
  progress?: { items: number; items_with_measures: number; measures: number; completed: number; verified: number; plan_status: string | null }
  assessed?: number; mine_note?: boolean; unit_ignored?: boolean; link?: string
}
export interface FwData {
  id: string; name: string; link: string
  summary: { total: number; not_assessed: number; excluded: number; assessed: number; percentage: number | null; counts: Record<string, number> }
  functions: { code: string; percentage: number | null; total: number; assessed: number; not_assessed: number }[]
}
export interface ComplianceData {
  frameworks: FwData[]
  not_implemented: { framework: string; function: string; category: string; count: number }[]
  not_implemented_total: number
  ict: { requirements: number; summary: FwData['summary']; systems: number; link: string }
  exceptions_open: number; unit_applied: boolean; mine_ignored: boolean
}
export interface DashboardData {
  filters: { mine: boolean; unit: string | null; campaign: string | null }
  counters: Counters | null; deadlines: Deadlines | null; risks: RisksData | null; compliance: ComplianceData | null
}
