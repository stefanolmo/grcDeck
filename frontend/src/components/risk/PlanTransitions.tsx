import { Alert, Button, Group, Modal, Stack, Text, TextInput, Textarea, FileInput, Anchor } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api, uploadFile, type EntityMeta, type FileInfo } from '../../api'
import { errorMessage } from '../../errors'
import { DateField } from '../DateField'
import { TransitionBar } from '../entity/TransitionBar'

/** Barra di stato del piano. L'approvazione avviene fuori da GRaCe (Organi): qui si *registra* la delibera. */
export function PlanTransitions({ meta, planId, onChanged }: { meta: EntityMeta; planId: string; onChanged: () => void }) {
  const [approving, setApproving] = useState(false)
  return (
    <>
      <TransitionBar meta={meta} id={planId} onChanged={onChanged} intercept={(to) => { if (to === 'approved') { setApproving(true); return true } return false }} />
      {approving && <ApprovalModal meta={meta} planId={planId} onClose={(done) => { setApproving(false); if (done) onChanged() }} />}
    </>
  )
}

function ApprovalModal({ meta, planId, onClose }: { meta: EntityMeta; planId: string; onClose: (done: boolean) => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [date, setDate] = useState<string | null>(null)
  const [ref, setRef] = useState('')
  const [note, setNote] = useState('')
  const [file, setFile] = useState<FileInfo | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: () => api(`/risk/plans/${planId}/register-approval/`, { method: 'POST', body: { approval_date: date, resolution_reference: ref, resolution_file: file ? [file.id] : [], note } }),
    onSuccess: () => {
      void qc.invalidateQueries()
      notifications.show({ color: 'green', message: t('risk.approvalRegistered') })
      onClose(true)
    },
    onError: (e) => setError(errorMessage(t, e)),
  })
  void meta
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={() => onClose(false)} title={t('risk.registerApproval')} centered size="lg">
      <form onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
        <Stack gap="sm">
          <Text size="sm" c="dimmed">{t('risk.registerApprovalHelp')}</Text>
          <DateField label={t('risk.approvalDate')} required value={date} onChange={setDate} />
          <TextInput label={t('risk.resolutionReference')} description={t('risk.resolutionReferenceHelp')} required value={ref} onChange={(e) => setRef(e.currentTarget.value)} maxLength={300} />
          <FileInput label={t('risk.resolutionFile')} required placeholder={t('entity.addFile')} value={null} disabled={busy} clearable={false}
            onChange={async (f) => { if (!f) return; setBusy(true); try { setFile(await uploadFile(f)) } catch (e) { setError(errorMessage(t, e)) } finally { setBusy(false) } }} />
          {file && <Anchor href={`/api/files/${file.id}/download`} size="sm">{file.name}</Anchor>}
          <Textarea label={t('transition.note')} autosize minRows={2} value={note} onChange={(e) => setNote(e.currentTarget.value)} />
          {error && <Alert color="red" role="alert">{error}</Alert>}
          <Group justify="flex-end">
            <Button variant="default" onClick={() => onClose(false)}>{t('common.cancel')}</Button>
            <Button type="submit" loading={save.isPending} disabled={!date || !ref.trim() || !file}>{t('risk.register')}</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}
