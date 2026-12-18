import { ActionIcon, Alert, Button, Group, Loader, Select, Stack, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconInbox, IconTrash } from '@tabler/icons-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Entity, type Page } from '../../api'
import { errorMessage } from '../../errors'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip } from '../ui/StatusChip'

interface Row { id: string; label: string; link_type: 'direct' | 'support' }

/** Mappatura rischio ↔ requisito, modificabile da entrambe le schede. `side` = lato su cui ci si trova. */
export function LinksEditor({ side, entityId, path, canEdit }: { side: 'requirement' | 'scenario'; entityId: string; path: string; canEdit: boolean }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const url = side === 'requirement' ? `/compliance/requirements/${entityId}/risks/` : `/risk/scenarios/${entityId}/requirements/`
  const otherKey = side === 'requirement' ? 'scenario' : 'requirement'
  const searchPath = side === 'requirement' ? '/risk/scenarios/' : '/compliance/requirements/'
  const q = useQuery({ queryKey: ['links', side, entityId], queryFn: () => api<Record<string, string>[]>(url) })
  const [rows, setRows] = useState<Row[]>([])
  const [dirty, setDirty] = useState(false)
  const [search, setSearch] = useState('')
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (q.data) {
      setRows(q.data.map((r) => ({
        id: r[otherKey], link_type: r.link_type as Row['link_type'],
        label: side === 'requirement' ? `${r.code} ${r.name}` : `${r.framework} ${r.name}`,
      })))
      setDirty(false)
    }
  }, [q.data, otherKey, side])
  const options = useQuery({
    queryKey: ['links-options', side, search], enabled: canEdit,
    queryFn: () => api<Page<Entity>>(`${searchPath}?page_size=20&search=${encodeURIComponent(search)}`),
  })
  const save = useMutation({
    mutationFn: () => api(url, { method: 'PUT', body: { links: rows.map((r) => ({ [otherKey]: r.id, link_type: r.link_type })) } }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['links'] })
      void qc.invalidateQueries({ queryKey: ['entities'] })
      void qc.invalidateQueries({ queryKey: ['entity'] })
      void qc.invalidateQueries({ queryKey: ['relations'] })
      void qc.invalidateQueries({ queryKey: ['history'] })
      notifications.show({ color: 'green', message: t('entity.saved') })
    },
    onError: (e) => setError(errorMessage(t, e)),
  })
  const update = (next: Row[]) => { setRows(next); setDirty(true); setError(null) }
  if (q.isLoading) return <Loader />
  const label = (e: Entity) => (side === 'requirement' ? `${(e.fields.code as string) ?? ''} ${e.name}` : `${(e.fields.framework as { name: string } | null)?.name ?? ''} ${e.name}`)
  void path
  return (
    <Stack gap="sm">
      <Text size="sm" c="dimmed">{t(side === 'requirement' ? 'compliance.risksHelp' : 'compliance.requirementsHelp')}</Text>
      {rows.length === 0 && <EmptyState icon={<IconInbox size={22} stroke={1.6} />} title={t('compliance.noLinks')} text={canEdit ? t('compliance.noLinksText') : undefined} />}
      {rows.map((r, i) => (
        <Group key={r.id} wrap="nowrap" gap="xs">
          <Text size="sm" style={{ flex: 1 }}>{r.label}</Text>
          {canEdit ? (
            <Select size="xs" w={140} allowDeselect={false} aria-label={`${r.label} — ${t('compliance.linkType')}`} value={r.link_type}
              data={[{ value: 'direct', label: t('compliance.linkDirect') }, { value: 'support', label: t('compliance.linkSupport') }]}
              onChange={(v) => v && update(rows.map((x, k) => (k === i ? { ...x, link_type: v as Row['link_type'] } : x)))} />
          ) : <StatusChip tone={r.link_type === 'direct' ? 'info' : 'neutral'} size="sm">{t(r.link_type === 'direct' ? 'compliance.linkDirect' : 'compliance.linkSupport')}</StatusChip>}
          {canEdit && <ActionIcon variant="subtle" color="red" aria-label={t('entity.remove')} onClick={() => update(rows.filter((_, k) => k !== i))}><IconTrash size={14} /></ActionIcon>}
        </Group>
      ))}
      {canEdit && (
        <>
          <Select label={t('compliance.addLink')} placeholder={t('compliance.searchToAdd')} searchable clearable value={null} searchValue={search} onSearchChange={setSearch} filter={({ options: o }) => o}
            data={(options.data?.results ?? []).filter((e) => !rows.some((r) => r.id === e.id)).map((e) => ({ value: e.id, label: label(e) }))}
            onChange={(v) => { const e = options.data?.results.find((x) => x.id === v); if (e) { update([...rows, { id: e.id, label: label(e), link_type: 'direct' }]); setSearch('') } }} />
          {error && <Alert color="red" role="alert">{error}</Alert>}
          <Group><Button loading={save.isPending} disabled={!dirty} onClick={() => save.mutate()}>{t('common.save')}</Button></Group>
        </>
      )}
    </Stack>
  )
}
