import { ActionIcon, Button, Chip, Group, Paper, Stack, Text, TextInput, Textarea } from '@mantine/core'
import { TimeInput } from '@mantine/dates'
import { IconPlus, IconTrash } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'
import { DateField } from '../DateField'
import { DurationField } from '../DurationField'

export interface CriticalWindow {
  label: string; weekdays: number[]; time_from: string; time_to: string
  date_from: string | null; date_to: string | null; rto: number | null; rto_rationale: string
}

export const emptyWindow = (): CriticalWindow => ({ label: '', weekdays: [0, 1, 2, 3, 4], time_from: '08:00', time_to: '18:00', date_from: null, date_to: null, rto: null, rto_rationale: '' })

/** Fasce orarie critiche (§12.2): giorni, orari (anche a cavallo della mezzanotte), periodo dell'anno facoltativo, RTO e motivazione. */
export function WindowsEditor({ value, onChange, disabled }: { value: CriticalWindow[]; onChange: (v: CriticalWindow[]) => void; disabled?: boolean }) {
  const { t } = useTranslation()
  const set = (i: number, patch: Partial<CriticalWindow>) => onChange(value.map((w, j) => (j === i ? { ...w, ...patch } : w)))
  return (
    <Stack gap="sm">
      <Group justify="space-between">
        <Text fw={600} size="sm">{t('bcm.windowsTitle')}</Text>
        {!disabled && <Button size="xs" variant="default" leftSection={<IconPlus size={14} />} onClick={() => onChange([...value, emptyWindow()])}>{t('bcm.addWindow')}</Button>}
      </Group>
      <Text size="xs" c="dimmed">{t('bcm.windowsHelp')}</Text>
      {value.length === 0 && <Text size="sm" c="dimmed">{t('bcm.noWindows')}</Text>}
      {value.map((w, i) => (
        <Paper key={i} withBorder p="sm" radius="md">
          <Stack gap="xs">
            <Group align="flex-end" justify="space-between" wrap="nowrap">
              <TextInput label={t('bcm.windowLabel')} disabled={disabled} value={w.label} maxLength={100} onChange={(e) => set(i, { label: e.currentTarget.value })} style={{ flex: 1 }} />
              {!disabled && <ActionIcon variant="subtle" color="red" aria-label={t('bcm.removeWindow')} onClick={() => onChange(value.filter((_, j) => j !== i))}><IconTrash size={16} /></ActionIcon>}
            </Group>
            <div>
              <Text size="sm" fw={500} mb={4}>{t('bcm.windowDays')}</Text>
              <Chip.Group multiple value={w.weekdays.map(String)} onChange={(v) => set(i, { weekdays: v.map(Number).sort() })}>
                <Group gap={6}>{[0, 1, 2, 3, 4, 5, 6].map((d) => <Chip key={d} value={String(d)} size="xs" disabled={disabled}>{t(`bcm.weekday.${d}`)}</Chip>)}</Group>
              </Chip.Group>
              <Text size="xs" c="dimmed" mt={4}>{t('bcm.windowDaysHelp')}</Text>
            </div>
            <Group align="flex-start" grow>
              <TimeInput label={t('bcm.timeFrom')} disabled={disabled} value={w.time_from} onChange={(e) => set(i, { time_from: e.currentTarget.value })} />
              <TimeInput label={t('bcm.timeTo')} disabled={disabled} value={w.time_to} onChange={(e) => set(i, { time_to: e.currentTarget.value })} />
              <DateField label={t('bcm.dateFrom')} disabled={disabled} value={w.date_from} onChange={(v) => set(i, { date_from: v })} />
              <DateField label={t('bcm.dateTo')} disabled={disabled} value={w.date_to} onChange={(v) => set(i, { date_to: v })} />
            </Group>
            <DurationField label={t('bcm.windowRtoLabel')} required disabled={disabled} value={w.rto} onChange={(v) => set(i, { rto: v })} />
            <Textarea label={t('bcm.windowWhyLabel')} description={t('bcm.windowWhyHelp')} required disabled={disabled} autosize minRows={2} value={w.rto_rationale} onChange={(e) => set(i, { rto_rationale: e.currentTarget.value })} />
          </Stack>
        </Paper>
      ))}
    </Stack>
  )
}
