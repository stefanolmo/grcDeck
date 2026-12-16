import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useContext, useEffect, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError, type User } from './api'

interface AuthState {
  user: User | null
  loading: boolean
  refresh: () => Promise<unknown>
  login: (email: string, password: string) => Promise<void>
  logout: () => Promise<void>
}

const AuthContext = createContext<AuthState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient()
  const { i18n } = useTranslation()
  const me = useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        return await api<User>('/auth/me')
      } catch (e) {
        if (e instanceof ApiError && (e.status === 401 || e.status === 403)) return null
        throw e
      }
    },
    retry: false,
    staleTime: 60_000,
  })
  const user = me.data ?? null

  // La lingua salvata sul profilo vince su quella del browser.
  useEffect(() => {
    if (user && user.language !== i18n.resolvedLanguage) void i18n.changeLanguage(user.language)
  }, [user, i18n])

  const value: AuthState = {
    user,
    loading: me.isLoading,
    refresh: () => qc.invalidateQueries({ queryKey: ['me'] }),
    login: async (email, password) => {
      const u = await api<User>('/auth/login', { method: 'POST', body: { email, password } })
      qc.setQueryData(['me'], u)
    },
    logout: async () => {
      await api('/auth/logout', { method: 'POST' })
      // Svuota i dati dell'utente precedente ma NON la query 'me': l'observer resterebbe agganciato a una query rimossa.
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' })
      qc.setQueryData(['me'], null)
    },
  }
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth fuori da AuthProvider')
  return ctx
}
