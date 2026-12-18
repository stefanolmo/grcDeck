import { Alert, Button, Group, NumberInput, Stack, Text, Textarea, Timeline } from '@mantine/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { IconNotes } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { errorMessage } from '../../errors'
import { EmptyState } from '../ui/EmptyState'

interface Update { id: number; author: string; text: string; progress: number | null; created_at: string }

/** Diario di avanzamento di un'azione (anche quando è verificata o annullata). */
export function ActionDiary({ path, id, canWrite }: { path: string; id: string; canWrite: boolean }) {
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['diary', id], queryFn: () => api<Update[]>(`${path}/${id}/updates/`) })
  const [text, setText] = useState('')
  const [progress, setProgress] = useState<number | string>('')
  const [error, setError] = useState<string | null>(null)
  const add = useMutation({
    mutationFn: () => api(`${path}/${id}/updates/`, { method: 'POST', body: { text, progress: progress === '' ? null : progress } }),
    onSuccess: () => {
      setText(''); setProgress(''); setError(null)
      void qc.invalidateQueries({ queryKey: ['diary', id] })
      void qc.invalidateQueries({ queryKey: ['entity', 'action', id] })
      void qc.invalidateQueries({ queryKey: ['entities', 'action'] })
    },
    onError: (e) => setError(errorMessage(t, e)),
  })
  return (
    <Stack gap="md">
      {canWrite && (
        <form onSubmit={(e) => { e.preventDefault(); add.mutate() }}>
          <Stack gap="xs">
            <Textarea label={t('tasks.diaryNew')} required autosize minRows={2} value={text} onChange={(e) => setText(e.currentTarget.value)} maxLength={5000} />
            <NumberInput label={t('tasks.diaryProgress')} description={t('tasks.diaryProgressHelp')} min={0} max={100} w={200} value={progress} onChange={setProgress} />
            {error && <Alert color="red" role="alert">{error}</Alert>}
            <Group><Button type="submit" loading={add.isPending} disabled={!text.trim()}>{t('tasks.diaryAdd')}</Button></Group>
          </Stack>
        </form>
      )}
      {q.data && q.data.length === 0 && <EmptyState icon={<IconNotes size={22} stroke={1.6} />} title={t('tasks.diaryEmptyTitle')} text={t('tasks.diaryEmptyText')} />}
      <Timeline active={0} bulletSize={14} lineWidth={2}>
        {(q.data ?? []).map((u) => (
          <Timeline.Item key={u.id} title={<Text size="sm" fw={600}>{u.text}</Text>}>
            <Text size="xs" c="dimmed">
              {u.author || '—'} · {new Date(u.created_at).toLocaleString(i18n.resolvedLanguage)}
              {u.progress !== null && ` · ${t('tasks.diaryProgressValue', { value: u.progress })}`}
            </Text>
          </Timeline.Item>
        ))}
      </Timeline>
    </Stack>
  )
}
