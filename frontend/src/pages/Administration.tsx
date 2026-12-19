import { Stack, Tabs, Title } from '@mantine/core'
import { useTranslation } from 'react-i18next'
import { Navigate, useNavigate, useParams } from 'react-router-dom'
import { AdminUsers } from './AdminUsers'
import { AccessAdmin } from './admin/AccessAdmin'
import { CatalogsAdmin } from './admin/CatalogsAdmin'
import { ConnectionsAdmin } from './admin/ConnectionsAdmin'
import { EmailAdmin } from './admin/EmailAdmin'
import { CustomFieldsAdmin } from './admin/CustomFieldsAdmin'
import { QuestionnairesAdmin } from '../components/questionnaires/QuestionnairesAdmin'
import { GlpiAdmin } from './admin/GlpiAdmin'
import { PortalAdmin } from './admin/PortalAdmin'
import { RolesAdmin } from './admin/RolesAdmin'

const TABS = ['users', 'roles', 'fields', 'connections', 'catalogs', 'questionnaires', 'portal', 'glpi', 'email', 'access'] as const

export function Administration() {
  const { t } = useTranslation()
  const { tab } = useParams()
  const navigate = useNavigate()
  if (!tab || !(TABS as readonly string[]).includes(tab)) return <Navigate to="/administration/users" replace />
  return (
    <Stack>
      <Title order={2}>{t('modules.administration')}</Title>
      <Tabs value={tab} onChange={(v) => v && navigate(`/administration/${v}`)}>
        <Tabs.List mb="md">
          {TABS.map((k) => <Tabs.Tab key={k} value={k}>{t(`admin.tabs.${k}`)}</Tabs.Tab>)}
        </Tabs.List>
      </Tabs>
      {tab === 'users' && <AdminUsers />}
      {tab === 'roles' && <RolesAdmin />}
      {tab === 'fields' && <CustomFieldsAdmin />}
      {tab === 'connections' && <ConnectionsAdmin />}
      {tab === 'catalogs' && <CatalogsAdmin />}
      {tab === 'questionnaires' && <QuestionnairesAdmin />}
      {tab === 'portal' && <PortalAdmin />}
      {tab === 'glpi' && <GlpiAdmin />}
      {tab === 'email' && <EmailAdmin />}
      {tab === 'access' && <AccessAdmin />}
    </Stack>
  )
}
