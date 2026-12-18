import { ActionIcon, Button, Group, Loader, Menu, Modal, Paper, ScrollArea, Stack, Text, Textarea } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconDots, IconLayoutKanban } from '@tabler/icons-react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, type Entity, type EntityMeta } from '../../api'
import { errorMessage } from '../../errors'
import { EmptyState } from '../ui/EmptyState'
import { FieldValue } from '../entity/ModelFieldInput'
import { isOverdue, OverdueChip, StateChip, useActions } from './common'

type Tr = NonNullable<EntityMeta['machine']>['transitions'][number]

/** Kanban per stato. Si sposta trascinando oppure dal menu della scheda (accessibile da tastiera). */
export function ActionKanban({ meta, query, onOpen }: { meta: EntityMeta; query: string; onOpen: (id: string) => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const list = useActions(meta.path, query)
  const machine = meta.machine
  const [dragging, setDragging] = useState<string | null>(null)
  const [pending, setPending] = useState<{ id: string; to: string; noteRequired: boolean } | null>(null)
  const [note, setNote] = useState('')
  const [error, setError] = useState<string | null>(null)

  const move = useMutation({
    mutationFn: (p: { id: string; to: string; note?: string }) => api(`${meta.path}/${p.id}/transition/`, { method: 'POST', body: { to: p.to, note: p.note ?? '' } }),
    onSuccess: () => {
      setPending(null); setNote(''); setError(null)
      void qc.invalidateQueries({ queryKey: ['entities', 'action'] })
      void qc.invalidateQueries({ queryKey: ['transitions'] })
    },
    onError: (e) => { const m = errorMessage(t, e); if (pending) setError(m); else notifications.show({ color: 'red', message: m }) },
  })
  const allowed = (a: Entity): Tr[] =>
    (machine?.transitions ?? []).filter((tr) => tr.sources.includes(a.fields.status as string) && meta.permissions.includes(tr.permission))
  const request = (a: Entity, to: string) => {
    const tr = allowed(a).find((x) => x.to === to)
    if (!tr) { notifications.show({ color: 'red', message: t('errors.transition_not_allowed') }); return }
    if (tr.note_required) { setPending({ id: a.id, to, noteRequired: true }); setNote(''); setError(null) }
    else move.mutate({ id: a.id, to })
  }
  if (!machine) return null
  if (list.isLoading) return <Loader />
  const items = [...(list.data?.results ?? [])].sort((x, y) => String(x.fields.due_date ?? '9999').localeCompare(String(y.fields.due_date ?? '9999')))
  if (items.length === 0) return <EmptyState icon={<IconLayoutKanban size={22} stroke={1.6} />} title={t('tasks.kanbanEmptyTitle')} text={t('tasks.kanbanEmptyText')} />
  const dragged = items.find((a) => a.id === dragging)
  return (
    <ScrollArea type="auto" offsetScrollbars>
      <Group align="flex-start" wrap="nowrap" gap="sm" pb="sm">
        {machine.states.map((st) => {
          const col = items.filter((a) => a.fields.status === st)
          const canDrop = !!dragged && allowed(dragged).some((x) => x.to === st)
          return (
            <Stack key={st} gap="xs" w={270} miw={270} className="grace-kanban-col" data-drop={dragging ? (canDrop ? 'ok' : 'no') : undefined}
              role="group" aria-label={`${t(`states.action.${st}`)} (${col.length})`}
              onDragOver={(e) => { if (canDrop) e.preventDefault() }}
              onDrop={() => { if (dragged) request(dragged, st); setDragging(null) }}>
              <Group gap="xs"><StateChip state={st} size="md" /><Text size="sm" c="dimmed">{col.length}</Text></Group>
              {col.map((a) => {
                const moves = allowed(a)
                return (
                  <Paper key={a.id} withBorder p="xs" radius="md" draggable={moves.length > 0}
                    onDragStart={() => setDragging(a.id)} onDragEnd={() => setDragging(null)}>
                    <Group justify="space-between" wrap="nowrap" align="flex-start" gap={4}>
                      <Text size="xs" c="dimmed">{a.code}</Text>
                      {moves.length > 0 && (
                        <Menu position="bottom-end" withinPortal withInitialFocusPlaceholder={false}>
                          <Menu.Target>
                            <ActionIcon variant="subtle" size="sm" aria-label={t('tasks.moveCard', { name: a.name })}><IconDots size={14} /></ActionIcon>
                          </Menu.Target>
                          <Menu.Dropdown>
                            {moves.map((tr) => <Menu.Item key={tr.to} onClick={() => request(a, tr.to)}>{t('transition.move', { state: t(`states.action.${tr.to}`) })}</Menu.Item>)}
                          </Menu.Dropdown>
                        </Menu>
                      )}
                    </Group>
                    <Text size="sm" fw={600} style={{ cursor: 'pointer' }} role="link" tabIndex={0} onClick={() => onOpen(a.id)}
                      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpen(a.id) } }}>{a.name}</Text>
                    <Group gap={6} mt={4} wrap="wrap">
                      {isOverdue(a) && <OverdueChip />}
                      {!!a.fields.due_date && <Text size="xs" c="dimmed"><FieldValue entity="action" def={meta.fields.find((f) => f.name === 'due_date')!} value={a.fields.due_date} /></Text>}
                      {!!a.fields.assignee && <Text size="xs" c="dimmed"><FieldValue entity="action" def={meta.fields.find((f) => f.name === 'assignee')!} value={a.fields.assignee} /></Text>}
                    </Group>
                  </Paper>
                )
              })}
            </Stack>
          )
        })}
      </Group>
      <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened={!!pending} onClose={() => setPending(null)} centered
        title={pending ? t('transition.move', { state: t(`states.action.${pending.to}`) }) : ''}>
        <Textarea label={t('transition.noteRequired')} required value={note} onChange={(e) => setNote(e.currentTarget.value)} autosize minRows={2} data-autofocus />
        {error && <Text c="red" size="sm" mt="sm" role="alert">{error}</Text>}
        <Group justify="flex-end" mt="md">
          <Button variant="default" onClick={() => setPending(null)}>{t('common.cancel')}</Button>
          <Button loading={move.isPending} disabled={!note.trim()} onClick={() => pending && move.mutate({ id: pending.id, to: pending.to, note })}>{t('transition.confirm')}</Button>
        </Group>
      </Modal>
    </ScrollArea>
  )
}
