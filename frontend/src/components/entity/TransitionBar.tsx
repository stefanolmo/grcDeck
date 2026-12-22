import { Button, Group, Modal, Text, Textarea } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type EntityMeta } from '../../api'
import { errorMessage } from '../../errors'
import { StatusChip } from '../ui/StatusChip'

interface TransitionInfo { state: string | null; transitions: { to: string; permission: string; note_required: boolean; label?: { it?: string; en?: string } | null }[] }

/** Stato attuale e pulsanti di transizione (solo per entità con macchina a stati: campo `status` calcolato). */
export function TransitionBar({ meta, id, onChanged, intercept }: {
  meta: EntityMeta; id: string; onChanged: () => void
  intercept?: (to: string) => boolean // true = gestita dal chiamante (es. registrazione di una delibera con dati aggiuntivi)
}) {
  const { t, i18n } = useTranslation()
  const lang = i18n.resolvedLanguage === 'en' ? 'en' : 'it'
  const qc = useQueryClient()
  const stateLabel = (s: string) => t(`states.${meta.key}.${s}`, { defaultValue: s })
  const q = useQuery({ queryKey: ['transitions', meta.key, id], queryFn: () => api<TransitionInfo>(`${meta.path}/${id}/transitions/`) })
  const [pending, setPending] = useState<{ to: string; noteRequired: boolean } | null>(null)
  const [note, setNote] = useState('')
  const [error, setError] = useState<string | null>(null)

  const run = useMutation({
    mutationFn: (to: string) => api(`${meta.path}/${id}/transition/`, { method: 'POST', body: { to, note } }),
    onSuccess: () => {
      setPending(null); setNote(''); setError(null)
      void qc.invalidateQueries({ queryKey: ['transitions', meta.key] })
      onChanged()
      notifications.show({ color: 'green', message: t('transition.done') })
    },
    onError: (e) => setError(errorMessage(t, e)),
  })

  if (!q.data?.state) return null
  return (
    <Group gap="sm" mb="md" wrap="wrap">
      <Text size="sm" fw={600}>{t('transition.title')}</Text>
      <StatusChip tone="info" size="sm">{stateLabel(q.data.state)}</StatusChip>
      {q.data.transitions.map((tr) => (
        <Button key={tr.to} size="xs" variant="default" onClick={() => { if (intercept?.(tr.to)) return; setPending({ to: tr.to, noteRequired: tr.note_required }); setNote(''); setError(null) }}>
          {tr.label?.[lang] || tr.label?.it || t('transition.move', { state: stateLabel(tr.to) })}
        </Button>
      ))}
      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={!!pending} onClose={() => setPending(null)}
        title={pending ? t('transition.move', { state: stateLabel(pending.to) }) : ''} centered>
        <Textarea label={pending?.noteRequired ? t('transition.noteRequired') : t('transition.note')} required={pending?.noteRequired}
          value={note} onChange={(e) => setNote(e.currentTarget.value)} autosize minRows={2} data-autofocus />
        {error && <Text c="red" size="sm" mt="sm" role="alert">{error}</Text>}
        <Group justify="flex-end" mt="md">
          <Button variant="default" onClick={() => setPending(null)}>{t('common.cancel')}</Button>
          <Button loading={run.isPending} disabled={!!pending?.noteRequired && !note.trim()} onClick={() => pending && run.mutate(pending.to)}>
            {t('transition.confirm')}
          </Button>
        </Group>
      </Modal>
    </Group>
  )
}
