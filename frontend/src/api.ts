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
      (res.status === 401 ? 'not_authenticated' : res.status === 403 && !data ? 'csrf_failed' : 'unknown_error')
    throw new ApiError(res.status, code, data)
  }
  return data as T
}

export type Role = 'viewer' | 'contributor' | 'manager' | 'admin'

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
