import { SegmentedControl } from '@mantine/core'
import { useMutation } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'
import { api, type User } from '../api'
import { useAuth } from '../auth'

export function LanguageSwitch({ size = 'xs' }: { size?: 'xs' | 'sm' }) {
  const { i18n } = useTranslation()
  const { user, refresh } = useAuth()
  const save = useMutation({
    mutationFn: (language: string) => api<User>('/auth/me', { method: 'PATCH', body: { language } }),
    onSuccess: () => refresh(),
  })
  const current = i18n.resolvedLanguage === 'en' ? 'en' : 'it'
  return (
    <SegmentedControl
      size={size}
      value={current}
      data={[
        { value: 'it', label: 'IT' },
        { value: 'en', label: 'EN' },
      ]}
      onChange={(lng) => {
        void i18n.changeLanguage(lng)
        if (user) save.mutate(lng) // persiste sul profilo solo se autenticato
      }}
    />
  )
}
