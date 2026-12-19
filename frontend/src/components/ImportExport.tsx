import { Alert, Button, Checkbox, FileInput, Group, Menu, Modal, Select, Stack, Table, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { IconChevronDown, IconDownload, IconUpload } from '@tabler/icons-react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { TFunction } from 'i18next'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, ApiError, postForm } from '../api'
import { errorMessage } from '../errors'
import { StatusChip } from './ui/StatusChip'

interface Summary { created: number; updated: number; unchanged: number; skipped: number; error: number; total: number }
interface RowResult { row: number; action: string; key: string; error: { code: string; reason?: string; column?: string; value?: string } | null }
interface Job { id: string; status: 'previewed' | 'done'; summary: Summary; results: RowResult[]; filename: string }

function rowError(t: TFunction, e: NonNullable<RowResult['error']>): string {
  const reason = e.reason ? t(`importexport.reason.${e.reason}`, { defaultValue: e.reason }) : ''
  return t(`errors.${e.code}`, { defaultValue: e.code, column: e.column ?? '', reason, value: e.value ?? '' })
}

/** Menu «Dati»: esporta (Excel/CSV/modello) e importa in massa da file. `profile` = «entity:<chiave>» o «catalog:<chiave>». */
export function ImportExportMenu({ profile, canImport, canExport, onImported }: {
  profile: string; canImport: boolean; canExport: boolean; onImported?: () => void
}) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  if (!canImport && !canExport) return null
  const url = (q: string) => `/api/importexport/${profile}/export/?${q}`
  return (
    <>
      <Menu position="bottom-end" withinPortal withInitialFocusPlaceholder={false}>
        <Menu.Target>
          <Button variant="default" rightSection={<IconChevronDown size={14} />}>{t('importexport.menu')}</Button>
        </Menu.Target>
        <Menu.Dropdown>
          {canExport && <Menu.Item leftSection={<IconDownload size={14} />} component="a" href={url('fmt=xlsx')}>{t('importexport.exportXlsx')}</Menu.Item>}
          {canExport && <Menu.Item leftSection={<IconDownload size={14} />} component="a" href={url('fmt=csv')}>{t('importexport.exportCsv')}</Menu.Item>}
          {canExport && <Menu.Item leftSection={<IconDownload size={14} />} component="a" href={url('fmt=xlsx&template=1')}>{t('importexport.template')}</Menu.Item>}
          {canImport && <Menu.Item leftSection={<IconUpload size={14} />} onClick={() => setOpen(true)}>{t('importexport.import')}</Menu.Item>}
        </Menu.Dropdown>
      </Menu>
      {open && <ImportWizard profile={profile} onClose={() => setOpen(false)} onImported={onImported} />}
    </>
  )
}

function ImportWizard({ profile, onClose, onImported }: { profile: string; onClose: () => void; onImported?: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [mode, setMode] = useState<string>('upsert')
  const [job, setJob] = useState<Job | null>(null)
  const [skipErrors, setSkipErrors] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const analyze = useMutation({
    mutationFn: () => {
      const fd = new FormData()
      fd.append('file', file as File); fd.append('mode', mode)
      return postForm<Job>(`/importexport/${profile}/preview/`, fd)
    },
    onSuccess: (j) => { setJob(j); setError(null) },
    onError: (e) => setError(importMessage(t, e)),
  })
  const confirm = useMutation({
    mutationFn: () => api<Job>(`/importexport/jobs/${job!.id}/confirm/`, { method: 'POST', body: { skip_errors: skipErrors } }),
    onSuccess: (j) => {
      setJob(j); setError(null)
      void qc.invalidateQueries()
      onImported?.()
      notifications.show({ color: 'green', message: t('importexport.done') })
    },
    onError: (e) => setError(importMessage(t, e)),
  })

  const s = job?.summary
  const done = job?.status === 'done'
  const errors = (job?.results ?? []).filter((r) => r.action === 'error')
  const blocked = !!s && s.error > 0 && !skipErrors
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={onClose} title={t('importexport.import')} size="lg" centered>
      <Stack gap="sm">
        {!done && (
          <>
            <Text size="sm" c="dimmed">{t('importexport.help')}</Text>
            <FileInput label={t('importexport.file')} accept=".csv,.xlsx" value={file} onChange={(f) => { setFile(f); setJob(null) }} clearable
              clearButtonProps={{ 'aria-label': t('common.clear') }} />
            <Select label={t('importexport.mode')} allowDeselect={false} value={mode} onChange={(v) => { setMode(v ?? 'upsert'); setJob(null) }}
              data={[{ value: 'upsert', label: t('importexport.modeUpsert') }, { value: 'new_only', label: t('importexport.modeNew') }]} />
            <Group justify="flex-end">
              <Button variant="default" loading={analyze.isPending} disabled={!file} onClick={() => analyze.mutate()}>{t('importexport.analyze')}</Button>
            </Group>
          </>
        )}
        {error && <Alert color="red" role="alert">{error}</Alert>}
        {s && (
          <Stack gap="xs">
            <Text fw={600} size="sm">{done ? t('importexport.resultTitle') : t('importexport.previewTitle')}</Text>
            <Group gap="xs">
              <StatusChip tone="ok" size="sm">{t('importexport.created', { count: s.created })}</StatusChip>
              <StatusChip tone="info" size="sm">{t('importexport.updated', { count: s.updated })}</StatusChip>
              <StatusChip tone="neutral" size="sm">{t('importexport.unchanged', { count: s.unchanged })}</StatusChip>
              {s.skipped > 0 && <StatusChip tone="neutral" size="sm">{t('importexport.skipped', { count: s.skipped })}</StatusChip>}
              <StatusChip tone={s.error ? 'critical' : 'neutral'} size="sm">{t('importexport.errors', { count: s.error })}</StatusChip>
            </Group>
            {errors.length > 0 && (
              <Table.ScrollContainer minWidth={420} mah={240} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
                <Table verticalSpacing={4} fz="xs">
                  <Table.Thead><Table.Tr><Table.Th w={60}>{t('importexport.row')}</Table.Th><Table.Th>{t('importexport.problem')}</Table.Th></Table.Tr></Table.Thead>
                  <Table.Tbody>
                    {errors.map((r) => <Table.Tr key={r.row}><Table.Td>{r.row}</Table.Td><Table.Td>{r.error && rowError(t, r.error)}</Table.Td></Table.Tr>)}
                  </Table.Tbody>
                </Table>
              </Table.ScrollContainer>
            )}
            {!done && s.error > 0 && <Checkbox label={t('importexport.skipErrors')} checked={skipErrors} onChange={(e) => setSkipErrors(e.currentTarget.checked)} />}
            <Group justify="space-between">
              <Button component="a" variant="subtle" size="xs" href={`/api/importexport/jobs/${job!.id}/report/`}>{t('importexport.report')}</Button>
              {done
                ? <Button onClick={onClose}>{t('common.close')}</Button>
                : <Button loading={confirm.isPending} disabled={blocked || s.created + s.updated === 0} onClick={() => confirm.mutate()}>{t('importexport.confirm')}</Button>}
            </Group>
          </Stack>
        )}
      </Stack>
    </Modal>
  )
}

function importMessage(t: TFunction, e: unknown): string {
  if (e instanceof ApiError && e.code === 'import_unknown_columns') {
    const cols = ((e.data ?? {}) as { columns?: string[] }).columns ?? []
    return t('errors.import_unknown_columns', { columns: cols.join(', ') })
  }
  return errorMessage(t, e)
}
