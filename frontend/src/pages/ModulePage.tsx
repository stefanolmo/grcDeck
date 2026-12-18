import { Center, Loader, Stack, Tabs, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { EntityPage } from '../components/entity/EntityPage'
import { RequirementsPage } from '../components/compliance/RequirementsPage'
import { ActionsPage } from '../components/tasks/ActionsPage'
import { useMeta } from '../meta'
import { Section } from './Section'

/** Sezione con entità: tab per tipo di entità, UI generata dai metadati. Senza entità: segnaposto. */
export function ModulePage({ moduleKey }: { moduleKey: string }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { plural } = useParams()
  const meta = useMeta()
  if (meta.isLoading) return <Center><Loader /></Center>
  const entities = (meta.data ?? []).filter((e) => e.module === moduleKey)
  if (entities.length === 0) return <Section moduleKey={moduleKey} />

  const current = entities.find((e) => e.path.endsWith(`/${plural}`))
  if (!current) return <Navigate to={entities[0].path.replace(/^\/[^/]+/, `/${moduleKey}`)} replace />
  return (
    <Stack>
      <Title order={2}>{t(`modules.${moduleKey}`)}</Title>
      <Tabs value={current.key} onChange={(k) => {
        const e = entities.find((x) => x.key === k)
        if (e) navigate(e.path)
      }}>
        <Tabs.List mb="md" style={{ flexWrap: 'nowrap', overflowX: 'auto', overflowY: 'hidden' }}>
          {entities.map((e) => <Tabs.Tab key={e.key} value={e.key}>{t(`entities.${e.key}`)}</Tabs.Tab>)}
        </Tabs.List>
      </Tabs>
      {current.key === 'action' ? <ActionsPage key={current.key} meta={current} />
        : current.key === 'requirement' ? <RequirementsPage key={current.key} meta={current} frameworkMeta={entities.find((e) => e.key === 'framework')} />
        : <EntityPage key={current.key} meta={current} />}
    </Stack>
  )
}
