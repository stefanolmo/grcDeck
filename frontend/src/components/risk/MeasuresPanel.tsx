import { Alert, Button, Checkbox, Group, Loader, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { errorMessage } from '../../errors'
import { EmptyState } from '../ui/EmptyState'

interface Candidate { requirement: string; framework: string; name: string; link_type: string; state: string }

/** «Proponi misure»: requisiti non attuati o parziali collegati allo scenario; scegliendoli si creano le azioni. */
export function MeasuresPanel({ itemId, canEdit }: { itemId: string; canEdit: boolean }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['measures', itemId], queryFn: () => api<Candidate[]>(`/risk/plan-items/${itemId}/measures/`) })
  const [chosen, setChosen] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)
  const create = useMutation({
    mutationFn: () => api<{ code: string }[]>(`/risk/plan-items/${itemId}/measures/`, { method: 'POST', body: { requirements: chosen } }),
    onSuccess: (r) => {
      setChosen([]); setError(null)
      void qc.invalidateQueries()
      notifications.show({ color: 'green', message: t('risk.measuresCreated', { codes: r.map((a) => a.code).join(', ') }) })
    },
    onError: (e) => setError(errorMessage(t, e)),
  })
  if (q.isLoading) return <Loader />
  const list = q.data ?? []
  if (list.length === 0) return <EmptyState title={t('risk.noCandidates')} text={t('risk.noCandidatesText')} />
  return (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">{t('risk.measuresHelp')}</Text>
      {list.map((c) => (
        <Checkbox key={c.requirement} disabled={!canEdit} checked={chosen.includes(c.requirement)}
          label={`${c.framework} ${c.name} — ${t(`compliance.link${c.link_type === 'direct' ? 'Direct' : 'Support'}`)} · ${t(`risk.reqState.${c.state}`)}`}
          onChange={(e) => setChosen(e.currentTarget.checked ? [...chosen, c.requirement] : chosen.filter((x) => x !== c.requirement))} />
      ))}
      {error && <Alert color="red" role="alert">{error}</Alert>}
      {canEdit && <Group><Button loading={create.isPending} disabled={chosen.length === 0} onClick={() => create.mutate()}>{t('risk.createMeasures', { count: chosen.length })}</Button></Group>}
    </Stack>
  )
}
