import { ActionIcon, Button, Drawer, Group, MultiSelect, NumberInput, Paper, Select, Stack, Switch, Text, TextInput, Title } from '@mantine/core'
import { IconPlus, IconTrash } from '@tabler/icons-react'
import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'
import { errorMessage } from '../../errors'
import { Notice } from '../ui/Notice'
import { emptyOverride, type Effect, type MachineDetail, type OverrideData, type TransitionInfo } from './types'

const RANK: Record<string, number> = { transition: 1, approve: 2 }

export function TransitionEditor({ detail, tr, stateLabel, onClose, onSaved }: {
  detail: MachineDetail
  tr: TransitionInfo | null
  stateLabel: (s: string) => string
  onClose: () => void
  onSaved: (d: MachineDetail) => void
}) {
  const { t } = useTranslation()
  const [v, setV] = useState<OverrideData>(() => (tr?.override ? { ...emptyOverride(), ...tr.override } : emptyOverride()))
  const [error, setError] = useState<string | null>(null)
  const base = tr?.base
  const url = tr ? `/workflows/machines/${detail.entity}/transitions/${encodeURIComponent(tr.key)}/` : ''
  const save = useMutation({
    mutationFn: () => api<MachineDetail>(url, { method: 'PUT', body: { ...v, permission: v.permission === base?.permission ? '' : v.permission } }),
    onSuccess: (d) => onSaved(d),
    onError: (e) => setError(errorMessage(t, e)),
  })
  const reset = useMutation({
    mutationFn: () => api<MachineDetail>(url, { method: 'DELETE' }),
    onSuccess: (d) => onSaved(d),
    onError: (e) => setError(errorMessage(t, e)),
  })
  const set = <K extends keyof OverrideData>(k: K, val: OverrideData[K]) => setV((o) => ({ ...o, [k]: val }))
  const setEffect = (i: number, patch: Partial<Effect>) => set('effects', v.effects.map((e, j) => (j === i ? { ...e, ...patch } : e)))
  const fieldLabel = (f: string) => t(`fields.${detail.entity}.${f}`, { defaultValue: f })
  const userFieldOpts = detail.user_fields.map((f) => ({ value: f, label: fieldLabel(f) }))
  const roleOpts = detail.roles.map((r) => ({ value: r.key, label: r.name }))
  const permission = v.permission || base?.permission || 'transition'
  const noteRequired = !!(base?.note_required || v.note_required)

  const preview = tr && [
    t('workflows.pv.who', { perm: t(`workflows.perm.${permission}`) }),
    v.approver_roles.length || v.approver_field ? t('workflows.pv.approvers') : null,
    noteRequired ? t('workflows.pv.note') : null,
    v.required_fields.length ? t('workflows.pv.fields', { fields: v.required_fields.map(fieldLabel).join(', ') }) : null,
    v.segregation ? t(`workflows.pv.seg_${v.segregation}`) : null,
    v.effects.length ? t('workflows.pv.effects', { count: v.effects.length }) : null,
  ].filter(Boolean).join(' ')

  return (
    <Drawer opened={!!tr} onClose={onClose} position="right" size="xl" closeButtonProps={{ 'aria-label': t('common.close') }}
      title={tr ? <Title order={4}>{stateLabel(tr.sources[0])}{tr.sources.length > 1 ? ' …' : ''} → {stateLabel(tr.to)}</Title> : ''}>
      {tr && base && (
        <Stack gap="md">
          {(base.has_guard || base.has_effects) && (
            <Notice tone="info" role="status"><Text size="sm">{t('workflows.codeRules')}</Text></Notice>
          )}
          <Group align="flex-start" grow>
            <Select label={t('workflows.permission')} description={t('workflows.permissionHelp')} allowDeselect={false} value={permission}
              data={['transition', 'approve'].map((p) => ({ value: p, label: t(`workflows.perm.${p}`), disabled: RANK[p] < RANK[base.permission] }))}
              onChange={(x) => set('permission', x ?? '')} />
            <Switch mt={28} label={t('workflows.noteRequired')} description={base.note_required ? t('workflows.noteFixed') : undefined}
              checked={noteRequired} disabled={base.note_required} onChange={(e) => set('note_required', e.currentTarget.checked ? true : null)} />
          </Group>
          <Switch label={t('workflows.enabled')} description={tr.optional ? t('workflows.enabledHelp') : t('workflows.notOptional')}
            checked={v.enabled} disabled={!tr.optional} onChange={(e) => set('enabled', e.currentTarget.checked)} />
          <Group align="flex-start" grow>
            <TextInput label={t('workflows.buttonIt')} maxLength={40} value={v.label.it ?? ''} onChange={(e) => set('label', { ...v.label, it: e.currentTarget.value })} />
            <TextInput label={t('workflows.buttonEn')} maxLength={40} value={v.label.en ?? ''} onChange={(e) => set('label', { ...v.label, en: e.currentTarget.value })} />
          </Group>
          <MultiSelect label={t('workflows.requiredFields')} description={t('workflows.requiredFieldsHelp')} searchable clearable value={v.required_fields}
            data={detail.fields.map((f) => ({ value: f.name, label: fieldLabel(f.name) }))} onChange={(x) => set('required_fields', x)} />
          <Select label={t('workflows.segregation')} description={t('workflows.segregationHelp')} clearable value={v.segregation || null}
            data={['creator', 'responsible'].map((x) => ({ value: x, label: t(`workflows.seg.${x}`) }))} onChange={(x) => set('segregation', x ?? '')} />
          <Group align="flex-start" grow>
            <MultiSelect label={t('workflows.approverRoles')} description={t('workflows.approversHelp')} clearable value={v.approver_roles} data={roleOpts} onChange={(x) => set('approver_roles', x)} />
            <Select label={t('workflows.approverField')} clearable value={v.approver_field || null} data={userFieldOpts} onChange={(x) => set('approver_field', x ?? '')} />
          </Group>

          <Stack gap="xs">
            <Group justify="space-between">
              <Text fw={600}>{t('workflows.effects')}</Text>
              <Button size="xs" variant="default" leftSection={<IconPlus size={14} />} disabled={v.effects.length >= 5}
                onClick={() => set('effects', [...v.effects, { type: 'notify', title: {}, roles: [], user_fields: [] }])}>{t('workflows.addEffect')}</Button>
            </Group>
            <Text size="xs" c="dimmed">{t('workflows.effectsHelp')}</Text>
            {v.effects.length === 0 && <Text size="sm" c="dimmed">{t('workflows.noEffects')}</Text>}
            {v.effects.map((e, i) => (
              <Paper key={i} withBorder p="sm">
                <Stack gap="xs">
                  <Group justify="space-between" align="flex-end">
                    <Select label={t('workflows.effectType')} allowDeselect={false} value={e.type} w={260}
                      data={['notify', 'create_action'].map((x) => ({ value: x, label: t(`workflows.effectTypes.${x}`) }))}
                      onChange={(x) => setEffect(i, x === 'notify' ? { type: 'notify', roles: [], user_fields: [] } : { type: 'create_action', assignee_field: '', due_days: 7 })} />
                    <ActionIcon variant="subtle" color="red" aria-label={t('workflows.removeEffect')} onClick={() => set('effects', v.effects.filter((_, j) => j !== i))}><IconTrash size={16} /></ActionIcon>
                  </Group>
                  {e.type === 'notify' ? (
                    <Group align="flex-start" grow>
                      <MultiSelect label={t('workflows.recipientRoles')} value={e.roles ?? []} data={roleOpts} onChange={(x) => setEffect(i, { roles: x })} />
                      <MultiSelect label={t('workflows.recipientFields')} value={e.user_fields ?? []} data={userFieldOpts} onChange={(x) => setEffect(i, { user_fields: x })} />
                    </Group>
                  ) : (
                    <Group align="flex-start" grow>
                      <Select label={t('workflows.assigneeField')} clearable value={e.assignee_field || null} data={userFieldOpts} onChange={(x) => setEffect(i, { assignee_field: x ?? '' })} />
                      <NumberInput label={t('workflows.dueDays')} min={0} max={365} value={e.due_days ?? ''} onChange={(x) => setEffect(i, { due_days: x === '' ? null : Number(x) })} />
                    </Group>
                  )}
                  <Group align="flex-start" grow>
                    <TextInput label={t('workflows.textIt')} maxLength={200} value={e.title.it ?? ''} onChange={(ev) => setEffect(i, { title: { ...e.title, it: ev.currentTarget.value } })} />
                    {e.type === 'notify' && <TextInput label={t('workflows.textEn')} maxLength={200} value={e.title.en ?? ''} onChange={(ev) => setEffect(i, { title: { ...e.title, en: ev.currentTarget.value } })} />}
                  </Group>
                </Stack>
              </Paper>
            ))}
          </Stack>

          <Notice tone="info" role="status"><Text size="sm"><b>{t('workflows.preview')}</b> {preview}</Text></Notice>
          {error && <Text c="red" size="sm" role="alert">{error}</Text>}
          <Group justify="space-between">
            <Button variant="subtle" color="red" disabled={!tr.override} loading={reset.isPending} onClick={() => reset.mutate()}>{t('workflows.resetTransition')}</Button>
            <Group>
              <Button variant="default" onClick={onClose}>{t('common.cancel')}</Button>
              <Button loading={save.isPending} onClick={() => save.mutate()}>{t('common.save')}</Button>
            </Group>
          </Group>
        </Stack>
      )}
    </Drawer>
  )
}
