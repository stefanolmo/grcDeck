export class ApiError extends Error {
  status: number
  code: string
  data: unknown
  constructor(status: number, code: string, data: unknown) {
    super(code)
    this.status = status
    this.code = code
    this.data = data
  }
}

function csrfToken(): string {
  const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/)
  return m ? decodeURIComponent(m[1]) : ''
}

export async function api<T = unknown>(
  path: string,
  options: { method?: string; body?: unknown } = {},
): Promise<T> {
  const method = options.method ?? 'GET'
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  if (method !== 'GET') headers['X-CSRFToken'] = csrfToken()

  const res = await fetch(`/api${path}`, {
    method,
    headers,
    credentials: 'same-origin',
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  })
  if (res.status === 204) return undefined as T
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const code =
      (data && typeof data === 'object' && 'code' in data && String((data as { code: unknown }).code)) ||
      (res.status === 401 ? 'not_authenticated' : res.status === 403 && !data ? 'csrf_failed' : res.status === 400 && data ? 'validation_error' : 'unknown_error')
    throw new ApiError(res.status, code, data)
  }
  return data as T
}

export type Role = string // chiave di un ruolo (di sistema o personalizzato)

export interface User {
  id: string
  email: string
  first_name: string
  last_name: string
  full_name: string
  role: Role
  auth_source: 'local' | 'entra'
  language: 'it' | 'en'
  is_active: boolean
  last_login: string | null
  date_joined: string
}

export interface AuthConfig {
  local_enabled: boolean
  entra_enabled: boolean
  languages: string[]
}

export interface ModuleItem {
  key: string
  icon: string
  group: 'grc' | 'operations' | 'system'
  path: string
}

export interface Page<T> {
  count: number
  results: T[]
}

// --- Motore di entità -------------------------------------------------------------------
export type Labels = { it?: string; en?: string }
export type FieldType =
  | 'text' | 'long_text' | 'number' | 'date' | 'checkbox' | 'link' | 'select' | 'multi_select' | 'file'

export interface FieldOption { value: string; labels: Labels; tone?: 'neutral' | 'info' | 'ok' | 'warn' | 'high' | 'critical' }
export interface FieldDef {
  name: string
  type: FieldType
  labels: Labels
  help_text?: Labels
  options: FieldOption[]
  required: boolean
  default: unknown
}
export interface ConnMeta {
  key: string
  target: string
  labels: Labels
  forward: boolean
  hierarchical: boolean
}
export interface EntityMeta {
  key: string
  module: string
  path: string
  aliases?: string[]
  permissions: string[]
  prefix: string
  nav: boolean
  machine: { initial: string; states: string[]; locked_states: string[]; transitions: { sources: string[]; to: string; permission: string; note_required: boolean }[] } | null
  list_fields: string[]
  filter_fields: string[]
  fields: ModelFieldMeta[]
  custom_fields: FieldDef[]
  connections: ConnMeta[]
}
export interface ModelFieldMeta {
  name: string
  type: 'text' | 'long_text' | 'number' | 'date' | 'bool' | 'select' | 'multi_select' | 'catalog' | 'multi_catalog' | 'user' | 'files' | 'ref' | 'text_list' | 'json' | 'datetime'
  required: boolean
  editable: boolean
  catalog: string | null
  ref_entity: string | null
  choices: string[]
  computed_by: string | null
  unit?: string | null
}
export interface FileInfo { id: string; name: string; size: number; content_type: string }
export interface Entity {
  id: string
  incremental_id: number
  code: string
  name: string
  description: string
  fields: Record<string, unknown>
  custom_fields: Record<string, unknown>
  connections: Record<string, string[]>
  responsible_users: { id: string; email: string; full_name: string }[]
  version: number
  created_at: string
  updated_at: string
}
export interface Revision {
  version: number
  action: 'create' | 'update' | 'delete' | 'transition'
  note?: string
  changes: string[]
  user: string
  created_at: string
}

export async function postForm<T = unknown>(path: string, body: FormData): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: 'POST', body, credentials: 'same-origin',
    headers: { 'X-CSRFToken': csrfToken() },
  })
  const data = await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(res.status, data?.code ?? 'unknown_error', data)
  return data as T
}

export async function uploadFile(file: File): Promise<FileInfo> {
  const body = new FormData()
  body.append('file', file)
  const res = await fetch('/api/files/', {
    method: 'POST',
    body,
    credentials: 'same-origin',
    headers: { 'X-CSRFToken': (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/)?.[1] ?? '') },
  })
  const data = await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(res.status, data?.code ?? 'unknown_error', data)
  return data as FileInfo
}

export interface RelationItem { id: string; incremental_id: number; code: string; name: string; type: string; path: string }
export interface Relation {
  key: string
  labels: Labels
  forward: boolean
  hierarchical: boolean
  target: string
  count: number
  items: RelationItem[]
  hidden: number
}
export interface SearchResult { type: string; id: string; incremental_id: number; code: string; name: string; path: string }
