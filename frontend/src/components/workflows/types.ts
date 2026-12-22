import type { Labels } from '../../api'

export interface Effect {
  type: 'notify' | 'create_action'
  title: Labels
  roles?: string[]
  user_fields?: string[]
  assignee_field?: string
  due_days?: number | null
}

export interface OverrideData {
  permission: string
  note_required: boolean | null
  enabled: boolean
  required_fields: string[]
  segregation: string
  approver_roles: string[]
  approver_field: string
  effects: Effect[]
  label: Labels
}

export interface TransitionInfo {
  key: string
  sources: string[]
  to: string
  optional: boolean
  base: { permission: string; note_required: boolean; has_guard: boolean; has_effects: boolean; has_allow: boolean }
  override: OverrideData | null
  effective: { enabled: boolean; permission?: string; note_required?: boolean }
}

export interface Issue { level: 'error' | 'warning'; code: string; state: string }

export interface MachineDetail {
  entity: string
  module: string
  plural: string
  initial: string
  states: string[]
  locked_states: string[]
  state_labels: Record<string, Labels>
  transitions: TransitionInfo[]
  fields: { name: string; type: string }[]
  user_fields: string[]
  roles: { key: string; name: string }[]
  issues: Issue[]
}

export interface MachineSummary { entity: string; module: string; plural: string; states: number; transitions: number; customized: number }

export const emptyOverride = (): OverrideData => ({
  permission: '', note_required: null, enabled: true, required_fields: [], segregation: '', approver_roles: [], approver_field: '', effects: [], label: {},
})
