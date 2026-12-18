import { ActionIcon, Alert, Button, Group, Loader, Select, Stack, Text, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconInbox, IconPlus, IconTrash } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Entity, type Page } from '../../api'
import { useCatalogOptions } from '../../catalogs'
import { errorMessage } from '../../errors'
import { EmptyState } from '../ui/EmptyState'

interface Exc { target_type: 'group' | 'system'; target: string; state: string; note: string; label?: string }

/** Eccezioni allo stato GME: su un gruppo omogeneo (catalogo) o su un sistema. */
export function ExceptionsEditor({ statusId, canEdit }: { statusId: string; canEdit: boolean }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const groups = useCatalogOptions('homogeneous_groups')
  const states = useCatalogOptions('requirement_status_weights')
  const q = useQuery({ queryKey: ['exceptions', statusId], queryFn: () => api<Exc[]>(`/compliance/requirement-statuses/${statusId}/exceptions/`) })
  const systems = useQuery({ queryKey: ['systems-all'], queryFn: () => api<Page<Entity>>('/inventory/systems/?page_size=200'), staleTime: 60_000 })
  const [rows, setRows] = useState<Exc[]>([])
  const [dirty, setDirty] = useState(false)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => { if (q.data) { setRows(q.data); setDirty(false) } }, [q.data])
  const save = useMutation({
    mutationFn: () => api(`/compliance/requirement-statuses/${statusId}/exceptions/`, { method: 'PUT', body: { exceptions: rows.map(({ target_type, target, state, note }) => ({ target_type, target, state, note })) } }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['exceptions'] }); void qc.invalidateQueries({ queryKey: ['entity'] }); void qc.invalidateQueries({ queryKey: ['history'] })
      void qc.invalidateQueries({ queryKey: ['ict'] })
      notifications.show({ color: 'green', message: t('entity.saved') })
    },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const set = (i: number, p: Partial<Exc>) => { setRows((r) => r.map((x, k) => (k === i ? { ...x, ...p } : x))); setDirty(true); setError(null) }
  if (q.isLoading) return <Loader />
  const sysOptions = (systems.data?.results ?? []).map((s) => ({ value: s.id, label: `${s.code} ${s.name}` }))
  return (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">{t('compliance.exceptionsHelp')}</Text>
      {rows.length === 0 && <EmptyState icon={<IconInbox size={22} stroke={1.6} />} title={t('compliance.noExceptions')} />}
      {rows.map((r, i) => (
        <Group key={`${r.target_type}-${r.target}-${i}`} align="flex-end" wrap="wrap" gap="xs">
          <Select size="xs" w={120} label={i === 0 ? t('compliance.excType') : undefined} aria-label={t('compliance.excType')} disabled={!canEdit} allowDeselect={false} value={r.target_type}
            data={[{ value: 'group', label: t('compliance.excGroup') }, { value: 'system', label: t('compliance.excSystem') }]}
            onChange={(v) => v && set(i, { target_type: v as Exc['target_type'], target: '' })} />
          <Select size="xs" w={220} searchable label={i === 0 ? t('compliance.excTarget') : undefined} aria-label={t('compliance.excTarget')} disabled={!canEdit} value={r.target || null}
            data={r.target_type === 'group' ? groups : sysOptions} onChange={(v) => v && set(i, { target: v })} />
          <Select size="xs" w={190} label={i === 0 ? t('compliance.excState') : undefined} aria-label={t('compliance.excState')} disabled={!canEdit} allowDeselect={false} value={r.state || null}
            data={states} onChange={(v) => v && set(i, { state: v })} />
          <TextInput size="xs" style={{ flex: 1 }} miw={160} label={i === 0 ? t('entity.note') : undefined} aria-label={t('entity.note')} disabled={!canEdit} value={r.note} onChange={(e) => set(i, { note: e.currentTarget.value })} />
          {canEdit && <ActionIcon variant="subtle" color="red" aria-label={t('entity.remove')} onClick={() => { setRows(rows.filter((_, k) => k !== i)); setDirty(true) }}><IconTrash size={14} /></ActionIcon>}
        </Group>
      ))}
      {error && <Alert color="red" role="alert">{error}</Alert>}
      {canEdit && (
        <Group>
          <Button variant="default" leftSection={<IconPlus size={14} />} onClick={() => { setRows([...rows, { target_type: 'group', target: '', state: '', note: '' }]); setDirty(true) }}>{t('compliance.addException')}</Button>
          <Button loading={save.isPending} disabled={!dirty || rows.some((r) => !r.target || !r.state)} onClick={() => save.mutate()}>{t('common.save')}</Button>
        </Group>
      )}
    </Stack>
  )
}
