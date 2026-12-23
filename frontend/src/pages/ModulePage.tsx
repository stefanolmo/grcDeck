import { Center, Loader, Stack, Tabs, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { EntityPage } from '../components/entity/EntityPage'
import { CampaignsList } from '../components/risk/CampaignsList'
import { BiaCampaignsList } from '../components/bcm/BiaCampaignsList'
import { CoherencePage } from '../components/bcm/CoherencePage'
import { CoveragePage } from '../components/bcm/CoveragePage'
import { RequirementsPage } from '../components/compliance/RequirementsPage'
import { ToReadPage } from '../components/policies/ToReadPage'
import { BreachRegister } from '../components/privacy/BreachRegister'
import { DeadlinesPage } from '../components/incidents/DeadlinesPage'
import { SupplyCalendar } from '../components/suppliers/SupplyCalendar'
import { SupplyPage } from '../components/suppliers/SupplyPage'
import { ActionsPage } from '../components/tasks/ActionsPage'
import { useMeta } from '../meta'
import { Section } from './Section'

/** Schede senza entità propria («virtuali») di alcuni moduli: `first` = prima delle schede di entità. */
const VIRTUAL: Record<string, { key: string; label: string; first?: boolean }[]> = {
  policies: [{ key: 'to-read', label: 'policies.toRead' }],
  privacy: [{ key: 'register', label: 'privacy.tabRegister' }],
  bcm: [{ key: 'coverage', label: 'continuity.coverageTab' }, { key: 'coherence', label: 'bcm.coh.tab' }],
  incidents: [{ key: 'deadlines', label: 'incidents.tabDeadlines' }],
  suppliers: [
    { key: 'supply', label: 'suppliers.tabSupplies', first: true },
    { key: 'calendar', label: 'suppliers.tabCalendar' },
    { key: 'vendors', label: 'suppliers.tabVendors' },
  ],
}

/** Sezione con entità: tab per tipo di entità, UI generata dai metadati. Senza entità: segnaposto. */
export function ModulePage({ moduleKey }: { moduleKey: string }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { plural } = useParams()
  const loc = useLocation()
  const meta = useMeta()
  if (meta.isLoading) return <Center><Loader /></Center>
  const allEntities = (meta.data ?? []).filter((e) => e.module === moduleKey)
  const entities = allEntities.filter((e) => e.nav !== false) // le entità figlie (nav=false) si usano dentro altre pagine
  const virtuals = VIRTUAL[moduleKey] ?? []
  if (entities.length === 0 && virtuals.length === 0) return <Section moduleKey={moduleKey} />

  const tabs = [
    ...virtuals.filter((v) => v.first).map((v) => ({ key: v.key, label: t(v.label), path: `/${moduleKey}/${v.key}`, virtual: true })),
    ...entities.map((e) => ({ key: e.key, label: t(`entities.${e.key}`), path: e.path.replace(/^\/[^/]+/, `/${moduleKey}`), virtual: false })),
    ...virtuals.filter((v) => !v.first).map((v) => ({ key: v.key, label: t(v.label), path: `/${moduleKey}/${v.key}`, virtual: true })),
  ]
  const currentTab = tabs.find((x) => x.path.endsWith(`/${plural}`))
  const aliased = !currentTab && entities.find((e) => e.aliases?.includes(plural ?? ''))
  if (aliased) return <Navigate to={`${aliased.path.replace(/^\/[^/]+/, `/${moduleKey}`)}${loc.search}`} replace />
  if (!currentTab) return <Navigate to={tabs[0].path} replace />
  const current = currentTab.virtual ? undefined : entities.find((e) => e.key === currentTab.key)
  return (
    <Stack>
      <Title order={2}>{t(`modules.${moduleKey}`)}</Title>
      <Tabs value={currentTab.key} onChange={(k) => { const x = tabs.find((y) => y.key === k); if (x) navigate(x.path) }}>
        <Tabs.List mb="md" style={{ flexWrap: 'nowrap', overflowX: 'auto', overflowY: 'hidden' }}>
          {tabs.map((x) => <Tabs.Tab key={x.key} value={x.key}>{x.label}</Tabs.Tab>)}
        </Tabs.List>
      </Tabs>
      {currentTab.key === 'to-read' ? <ToReadPage />
        : currentTab.key === 'deadlines' ? <DeadlinesPage />
        : currentTab.key === 'register' ? <BreachRegister />
        : currentTab.key === 'coherence' ? <CoherencePage />
        : currentTab.key === 'coverage' ? <CoveragePage />
        : currentTab.key === 'supply' ? <SupplyPage />
        : currentTab.key === 'calendar' ? <SupplyCalendar />
        : currentTab.key === 'vendors' ? <VendorsPage />
        : !current ? null
        : current.key === 'action' ? <ActionsPage key={current.key} meta={current} />
        : current.key === 'risk_campaign' ? <CampaignsList key={current.key} meta={current} />
        : current.key === 'bia_campaign' ? <BiaCampaignsList key={current.key} meta={current} />
        : current.key === 'requirement' ? <RequirementsPage key={current.key} meta={current} frameworkMeta={entities.find((e) => e.key === 'framework')} />
        : <EntityPage key={current.key} meta={current} />}
    </Stack>
  )
}

/** Fornitori = Organizzazioni di tipo «fornitore» (nessuna anagrafica duplicata): elenco con la scheda dell'Inventario. */
function VendorsPage() {
  const meta = useMeta().data?.find((m) => m.key === 'organization')
  if (!meta) return null
  return <EntityPage key="vendors" meta={meta} extraQuery="&cf.kind=supplier" />
}
