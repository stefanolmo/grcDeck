import { ProceduresView } from './ProceduresView'
import { MitigationMatrix } from '../bcm/MitigationMatrix'
import { Badge, Button, Group, Loader, Progress, SegmentedControl, Select, Stack, Table, Text, Title, UnstyledButton } from '@mantine/core'
import { IconChevronDown, IconChevronRight, IconInbox, IconPlus } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useSearchParams } from 'react-router-dom'
import { api, type Entity, type EntityMeta, type Page } from '../../api'
import { useCatalog } from '../../catalogs'
import { EntityDrawer } from '../entity/EntityDrawer'
import { EntityPage } from '../entity/EntityPage'
import { ImportExportMenu } from '../ImportExport'
import { EmptyState } from '../ui/EmptyState'
import { StatusChip } from '../ui/StatusChip'
import { useLabel } from '../../meta'

interface Node {
  code: string; level?: 'function' | 'category' | 'measure'; id?: string; point?: string; state?: string | null
  total: number; assessed: number; not_assessed: number; excluded: number; percentage: number | null; children: Node[]
}
interface Tree { framework: { id: string; name: string }; summary: Omit<Node, 'code' | 'children'>; tree: Node[] }
interface Ict {
  systems: { id: string; code: string; name: string; exceptions: number }[]
  requirements: { id: string; name: string; framework: string; state: string | null; qualifications: string[]; exceptions: { system: string; state: string; note: string }[]; voluntary_systems: string[] }[]
}
const VIEWS = ['tree', 'list', 'ict', 'mitigation', 'procedures'] as const

/** Requisiti: albero con % di conformità per livello, elenco filtrabile per nodo e vista «Beni ICT». */
export function RequirementsPage({ meta, frameworkMeta }: { meta: EntityMeta; frameworkMeta?: EntityMeta }) {
  const { t } = useTranslation()
  const [params, setParams] = useSearchParams()
  const view = (VIEWS as readonly string[]).includes(params.get('view') ?? '') ? (params.get('view') as (typeof VIEWS)[number]) : 'tree'
  const open = params.get('open')
  const set = (k: string, v: string | null) => setParams((p) => { const n = new URLSearchParams(p); if (v) n.set(k, v); else n.delete(k); return n }, { replace: k !== 'open' || !v })
  const frameworks = useQuery({ queryKey: ['frameworks-all'], queryFn: () => api<Page<Entity>>(`${frameworkMeta?.path ?? '/compliance/frameworks'}/?page_size=100`), staleTime: 30_000 })
  const fwId = params.get('framework') ?? frameworks.data?.results.find((f) => f.fields.active)?.id ?? frameworks.data?.results[0]?.id ?? null
  const [node, setNode] = useState<{ level: string; code: string } | null>(null)
  const canCreate = meta.permissions.includes('create')
  const filter = fwId ? `&f.framework=${fwId}${node ? `&f.${node.level}=${encodeURIComponent(node.code)}` : ''}` : ''
  return (
    <Stack>
      <Group justify="space-between" align="flex-start">
        <Stack gap={2}>
          <Title order={3}>{t('entities.requirement')}</Title>
          <Text size="sm" c="dimmed" maw={720}>{t('entityHelp.requirement')}</Text>
        </Stack>
        <Group gap="sm">
          <ImportExportMenu profile="entity:requirement" canImport={meta.permissions.includes('import')} canExport={meta.permissions.includes('export')} />
          {canCreate && <Button leftSection={<IconPlus size={16} />} onClick={() => set('open', 'new')}>{t('entityNew.requirement')}</Button>}
        </Group>
      </Group>
      <Group gap="md" align="flex-end">
        <Select label={t('entities.framework')} allowDeselect={false} value={fwId} onChange={(v) => { set('framework', v); setNode(null) }} w={220}
          data={(frameworks.data?.results ?? []).map((f) => ({ value: f.id, label: f.name }))} />
        <SegmentedControl aria-label={t('tasks.view')} value={view} onChange={(v) => set('view', v === 'tree' ? null : v)}
          data={VIEWS.map((v) => ({ value: v, label: t(`compliance.views.${v}`) }))} />
      </Group>
      {view === 'tree' && fwId && <TreeView fwId={fwId} selected={node} onSelect={(n) => { setNode(n); set('view', 'list') }} onOpen={(id) => set('open', id)} />}
      {view === 'list' && (
        <>
          {node && (
            <Group gap="xs">
              <Badge variant="light" size="lg">{node.code}</Badge>
              <Button size="compact-xs" variant="subtle" onClick={() => setNode(null)}>{t('compliance.clearNode')}</Button>
            </Group>
          )}
          <EntityPage key={`${fwId}-${node?.code ?? ''}`} meta={meta} embedded extraQuery={filter} />
        </>
      )}
      {view === 'ict' && <IctView onOpen={(id) => set('open', id)} />}
      {view === 'mitigation' && <MitigationMatrix onOpenRequirement={(id) => set('open', id)} />}
      {view === 'procedures' && <ProceduresView fwId={fwId} onOpen={(id) => set('open', id)} />}
      {view !== 'list' && open && <EntityDrawer key={open} meta={meta} id={open} onClose={() => set('open', null)} />}
    </Stack>
  )
}

function Pct({ n }: { n: Pick<Node, 'percentage' | 'assessed' | 'total' | 'not_assessed'> }) {
  const { t } = useTranslation()
  const v = n.percentage
  return (
    <Group gap="xs" wrap="nowrap" miw={230}>
      <Progress value={v ?? 0} w={110} size="md" color={v === null ? 'gray' : v >= 75 ? 'teal' : v >= 40 ? 'yellow' : 'red'}
        aria-label={v === null ? t('compliance.noData') : `${v}%`} />
      <Text size="xs" fw={600} w={44}>{v === null ? '—' : `${v}%`}</Text>
      <Text size="xs" c="dimmed">{t('compliance.assessedOf', { assessed: n.assessed, total: n.total })}</Text>
    </Group>
  )
}

function TreeView({ fwId, selected, onSelect, onOpen }: { fwId: string; selected: { level: string; code: string } | null; onSelect: (n: { level: string; code: string }) => void; onOpen: (id: string) => void }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['compliance-tree', fwId], queryFn: () => api<Tree>(`/compliance/tree/?framework=${fwId}`) })
  if (q.isLoading) return <Loader />
  if (!q.data || q.data.tree.length === 0) return <EmptyState icon={<IconInbox size={22} stroke={1.6} />} title={t('compliance.noRequirements')} text={t('compliance.noRequirementsText')} />
  return (
    <Stack gap="xs">
      <Group gap="md">
        <Text fw={600}>{q.data.framework.name}</Text>
        <Pct n={q.data.summary} />
      </Group>
      <Table verticalSpacing={4} withRowBorders>
        <Table.Tbody>{q.data.tree.map((n) => <Row key={n.code} node={n} depth={0} selected={selected} onSelect={onSelect} onOpen={onOpen} />)}</Table.Tbody>
      </Table>
    </Stack>
  )
}

function Row({ node, depth, selected, onSelect, onOpen }: { node: Node; depth: number; selected: { level: string; code: string } | null; onSelect: (n: { level: string; code: string }) => void; onOpen: (id: string) => void }) {
  const { t } = useTranslation()
  const label = useLabel()
  const [open, setOpen] = useState(depth < 1)
  const states = useCatalog('requirement_status_weights')
  const isLeaf = !node.level
  const has = node.children.length > 0
  const fnName = node.level === 'function' ? t(`compliance.functions.${node.code}`, { defaultValue: '' }) : ''
  return (
    <>
      <Table.Tr data-selected={selected?.code === node.code || undefined}>
        <Table.Td pl={8 + depth * 22}>
          <Group gap={4} wrap="nowrap">
            {has ? (
              <UnstyledButton onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-label={`${open ? t('compliance.collapse') : t('compliance.expand')} ${node.code}`}>
                {open ? <IconChevronDown size={14} /> : <IconChevronRight size={14} />}
              </UnstyledButton>
            ) : <span style={{ width: 14 }} />}
            {isLeaf ? (
              <UnstyledButton onClick={() => node.id && onOpen(node.id)}><Text size="sm" ff="monospace">{node.code}</Text></UnstyledButton>
            ) : (
              <UnstyledButton onClick={() => onSelect({ level: node.level!, code: node.code })} title={t('compliance.showRequirements')}>
                <Text size="sm" fw={depth === 0 ? 700 : 500}>{node.code}{fnName && ` · ${fnName}`}</Text>
              </UnstyledButton>
            )}
          </Group>
        </Table.Td>
        <Table.Td>
          {isLeaf
            ? <StatusChip tone={node.state === 'attuato' ? 'ok' : node.state === 'non_attuato' ? 'critical' : node.state === 'parzialmente_attuato' ? 'warn' : 'neutral'} size="sm">
                {node.state ? label(states.data?.items.find((i) => i.code === node.state)?.labels, node.state) : t('compliance.notAssessedShort')}
              </StatusChip>
            : <Pct n={node} />}
        </Table.Td>
      </Table.Tr>
      {open && node.children.map((c) => <Row key={c.code} node={c} depth={depth + 1} selected={selected} onSelect={onSelect} onOpen={onOpen} />)}
    </>
  )
}

function IctView({ onOpen }: { onOpen: (id: string) => void }) {
  const { t } = useTranslation()
  const label = useLabel()
  const states = useCatalog('requirement_status_weights')
  const q = useQuery({ queryKey: ['ict'], queryFn: () => api<Ict>('/compliance/ict-assets/') })
  if (q.isLoading) return <Loader />
  const d = q.data
  if (!d || d.requirements.length === 0) return <EmptyState icon={<IconInbox size={22} stroke={1.6} />} title={t('compliance.ictEmptyTitle')} text={t('compliance.ictEmptyText')} />
  const sysName = (id: string) => d.systems.find((s) => s.id === id)?.name ?? id
  const st = (c: string | null) => (c ? label(states.data?.items.find((i) => i.code === c)?.labels, c) : t('compliance.notAssessedShort'))
  return (
    <Stack>
      <Text size="sm" c="dimmed" maw={760}>{t('compliance.ictHelp')}</Text>
      <Title order={5}>{t('compliance.ictSystems')}</Title>
      {d.systems.length === 0 ? <Text size="sm" c="dimmed">{t('compliance.ictNoSystems')}</Text> : (
        <Group gap="xs">{d.systems.map((s) => <Badge key={s.id} variant="light" size="lg" color={s.exceptions ? 'red' : 'gray'}>{s.code} {s.name}{s.exceptions ? ` · ${t('compliance.ictExceptions', { count: s.exceptions })}` : ''}</Badge>)}</Group>
      )}
      <Table.ScrollContainer minWidth={640} scrollAreaProps={{ viewportProps: { tabIndex: 0 } }}>
        <Table verticalSpacing="xs" highlightOnHover>
          <Table.Thead><Table.Tr>
            <Table.Th>{t('entities.requirement')}</Table.Th><Table.Th>{t('compliance.stateGme')}</Table.Th><Table.Th>{t('compliance.ictOnSystems')}</Table.Th><Table.Th>{t('compliance.ictVoluntary')}</Table.Th>
          </Table.Tr></Table.Thead>
          <Table.Tbody>
            {d.requirements.map((r) => (
              <Table.Tr key={r.id} style={{ cursor: 'pointer' }} onClick={() => onOpen(r.id)}>
                <Table.Td><Text size="sm" fw={500}>{r.framework} {r.name}</Text></Table.Td>
                <Table.Td>{st(r.state)}</Table.Td>
                <Table.Td>{r.exceptions.length ? r.exceptions.map((e) => `${sysName(e.system)}: ${st(e.state)}`).join('; ') : '—'}</Table.Td>
                <Table.Td>{r.voluntary_systems.length ? r.voluntary_systems.length : '—'}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      </Table.ScrollContainer>
    </Stack>
  )
}
