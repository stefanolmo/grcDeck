import { Center, Loader, Stack, Tabs, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { EntityPage } from '../components/entity/EntityPage'
import { CampaignsList } from '../components/risk/CampaignsList'
import { RequirementsPage } from '../components/compliance/RequirementsPage'
import { ToReadPage } from '../components/policies/ToReadPage'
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
  const allEntities = (meta.data ?? []).filter((e) => e.module === moduleKey)
  const entities = allEntities.filter((e) => e.nav !== false) // le entità figlie (nav=false) si usano dentro altre pagine
  if (entities.length === 0) return <Section moduleKey={moduleKey} />

  const virtual = moduleKey === 'policies' ? 'to-read' : null // scheda senza entità: «Da leggere»
  const current = entities.find((e) => e.path.endsWith(`/${plural}`))
  if (virtual && plural === virtual) {
    return (
      <Stack>
        <Title order={2}>{t(`modules.${moduleKey}`)}</Title>
        <Tabs value={virtual} onChange={(k) => { const e = entities.find((x) => x.key === k); if (e) navigate(e.path) }}>
          <Tabs.List mb="md" style={{ flexWrap: 'nowrap', overflowX: 'auto', overflowY: 'hidden' }}>
            {entities.map((e) => <Tabs.Tab key={e.key} value={e.key}>{t(`entities.${e.key}`)}</Tabs.Tab>)}
            <Tabs.Tab value={virtual}>{t('policies.toRead')}</Tabs.Tab>
          </Tabs.List>
        </Tabs>
        <ToReadPage />
      </Stack>
    )
  }
  if (!current) return <Navigate to={entities[0].path.replace(/^\/[^/]+/, `/${moduleKey}`)} replace />
  return (
    <Stack>
      <Title order={2}>{t(`modules.${moduleKey}`)}</Title>
      <Tabs value={current.key} onChange={(k) => {
        const e = entities.find((x) => x.key === k)
        if (e) navigate(e.path)
        else if (k === virtual) navigate(`/${moduleKey}/${virtual}`)
      }}>
        <Tabs.List mb="md" style={{ flexWrap: 'nowrap', overflowX: 'auto', overflowY: 'hidden' }}>
          {entities.map((e) => <Tabs.Tab key={e.key} value={e.key}>{t(`entities.${e.key}`)}</Tabs.Tab>)}
          {virtual && <Tabs.Tab value={virtual}>{t('policies.toRead')}</Tabs.Tab>}
        </Tabs.List>
      </Tabs>
      {current.key === 'action' ? <ActionsPage key={current.key} meta={current} />
        : current.key === 'risk_campaign' ? <CampaignsList key={current.key} meta={current} />
        : current.key === 'requirement' ? <RequirementsPage key={current.key} meta={current} frameworkMeta={entities.find((e) => e.key === 'framework')} />
        : <EntityPage key={current.key} meta={current} />}
    </Stack>
  )
}
