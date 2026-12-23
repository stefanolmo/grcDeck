import { Center, Loader } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api, type ModuleItem } from './api'
import { useAuth } from './auth'
import { Layout } from './components/Layout'
import { Administration } from './pages/Administration'
import { ResponsePage } from './components/questionnaires/ResponsePage'
import { PortalPage } from './components/portal/PortalPage'
import { Dashboard } from './pages/Dashboard'
import { ModulePage } from './pages/ModulePage'
import { BiaCampaignPage } from './components/bcm/BiaCampaignPage'
import { Login } from './pages/Login'
import { Profile } from './pages/Profile'
import { WorkflowBuilder } from './pages/WorkflowBuilder'
import { CampaignPage } from './components/risk/CampaignPage'
import { Styleguide } from './pages/Styleguide'

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth()
  const location = useLocation()
  if (loading) return <Center mih="100vh"><Loader /></Center>
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />
  return <>{children}</>
}

/** Mostra la sezione solo se il backend l'ha concessa all'utente (menu e route restano allineati). */
function ModuleRoute({ moduleKey, children }: { moduleKey: string; children: React.ReactNode }) {
  const modules = useQuery({ queryKey: ['modules'], queryFn: () => api<ModuleItem[]>('/modules') })
  if (modules.isLoading) return <Center><Loader /></Center>
  if (!modules.data?.some((m) => m.key === moduleKey)) return <Navigate to="/" replace />
  return <>{children}</>
}

const PLACEHOLDER_SECTIONS = [
  'risk', 'compliance', 'policies', 'tasks', 'suppliers', 'incidents',
  'inventory', 'audit', 'bcm', 'privacy',
]

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/portal/:token" element={<PortalPage />} />
      <Route element={<RequireAuth><Layout /></RequireAuth>}>
        <Route index element={<Dashboard />} />
        <Route path="profile" element={<Profile />} />
        {import.meta.env.DEV && <Route path="styleguide" element={<Styleguide />} />}
        <Route path="workflows/:entity?" element={<ModuleRoute moduleKey="workflows"><WorkflowBuilder /></ModuleRoute>} />
        {PLACEHOLDER_SECTIONS.map((k) => (
          <Route key={k} path={`${k}/:plural?`} element={<ModuleRoute moduleKey={k}><ModulePage moduleKey={k} /></ModuleRoute>} />
        ))}
        <Route path="bcm/campaigns/:campaignId" element={<ModuleRoute moduleKey="bcm"><BiaCampaignPage /></ModuleRoute>} />
        <Route path="risk/campaigns/:campaignId" element={<ModuleRoute moduleKey="risk"><CampaignPage /></ModuleRoute>} />
        <Route path="questionnaires/responses/:id" element={<ResponsePage />} />
        <Route path="administration/:tab?" element={<ModuleRoute moduleKey="administration"><Administration /></ModuleRoute>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}
