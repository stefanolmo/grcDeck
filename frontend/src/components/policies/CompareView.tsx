import { Alert, Group, Loader, Modal, Select, SimpleGrid, Stack, Text } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../../api'

interface Block { op: 'equal' | 'insert' | 'delete' | 'replace'; a: string[]; b: string[] }
interface Cmp {
  a: { number: string; status: string; notes: string; extraction: string }
  b: { number: string; status: string; notes: string; extraction: string }
  available: boolean; blocks: Block[]; summary: { added: number; removed: number; unchanged: number } | null
}

/** Confronto affiancato del testo di due versioni; senza testo estratto (formato non supportato) restano le note di modifica. */
export function CompareView({ documentId, versions, onClose }: { documentId: string; versions: string[]; onClose: () => void }) {
  const { t } = useTranslation()
  const [a, setA] = useState(versions[1] ?? versions[0])
  const [b, setB] = useState(versions[0])
  const q = useQuery({ queryKey: ['compare', documentId, a, b], enabled: a !== b, queryFn: () => api<Cmp>(`/policies/documents/${documentId}/compare/?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`) })
  const data = versions.map((v) => ({ value: v, label: t('policies.versionLabel', { number: v }) }))
  return (
    <Modal closeButtonProps={{ 'aria-label': t('common.close') }} opened onClose={onClose} size="95%" centered title={t('policies.compare')}>
      <Stack gap="md">
        <Group>
          <Select label={t('policies.compareFrom')} allowDeselect={false} data={data} value={a} onChange={(v) => v && setA(v)} w={180} />
          <Select label={t('policies.compareTo')} allowDeselect={false} data={data} value={b} onChange={(v) => v && setB(v)} w={180} />
        </Group>
        {a === b && <Alert color="blue" role="status">{t('policies.compareSame')}</Alert>}
        {q.isLoading && a !== b && <Loader size="sm" />}
        {q.data && a !== b && (
          <>
            <SimpleGrid cols={{ base: 1, sm: 2 }}>
              {[q.data.a, q.data.b].map((h) => (
                <Stack key={h.number} gap={2}>
                  <Text fw={700}>{t('policies.versionLabel', { number: h.number })}</Text>
                  <Text size="sm" c="dimmed">{t('policies.changeNotes')}: {h.notes}</Text>
                </Stack>
              ))}
            </SimpleGrid>
            {!q.data.available ? (
              <Alert color="yellow" role="status">{t('policies.compareUnavailable')}</Alert>
            ) : (
              <>
                {q.data.summary && <Text size="sm">{t('policies.compareSummary', q.data.summary)}</Text>}
                <div className="grace-diff" role="table" aria-label={t('policies.compare')}>
                  {q.data.blocks.map((blk, i) => (
                    <div key={i} className="grace-diff-row" role="row" data-op={blk.op}>
                      <div role="cell" className="grace-diff-cell" data-side="a">{blk.a.map((l, j) => <div key={j}>{l || '\u00a0'}</div>)}</div>
                      <div role="cell" className="grace-diff-cell" data-side="b">{blk.b.map((l, j) => <div key={j}>{l || '\u00a0'}</div>)}</div>
                    </div>
                  ))}
                </div>
              </>
            )}
          </>
        )}
      </Stack>
    </Modal>
  )
}
