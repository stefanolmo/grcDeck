import { AppShell, Avatar, Burger, Group, Menu, NavLink, ScrollArea, Text, UnstyledButton } from '@mantine/core'
import { useDisclosure } from '@mantine/hooks'
import { IconLogout, IconUser } from '@tabler/icons-react'
import { useQuery } from '@tanstack/react-query'
import { Fragment } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, NavLink as RouterLink, Outlet, useNavigate } from 'react-router-dom'
import { api, type ModuleItem } from '../api'
import { useAuth } from '../auth'
import { useStateLabels } from '../stateLabels'
import { BrandMark } from './Brand'
import { ColorSchemeToggle } from './ColorSchemeToggle'
import { GlobalSearch, SearchField, SearchIconButton } from './GlobalSearch'
import { LanguageSwitch } from './LanguageSwitch'
import { NotificationBell } from './NotificationBell'
import { ModuleIcon } from './icons'

const GROUP_ORDER: ModuleItem['group'][] = ['grc', 'operations', 'system']

export function Layout() {
  const { t } = useTranslation()
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [opened, { toggle, close }] = useDisclosure()
  const modules = useQuery({ queryKey: ['modules'], queryFn: () => api<ModuleItem[]>('/modules') })
  useStateLabels()

  return (
    <AppShell
      header={{ height: 56 }}
      navbar={{ width: 250, breakpoint: 'sm', collapsed: { mobile: !opened } }}
      padding="lg"
    >
      <AppShell.Header>
        <div className="grace-header">
          <Group wrap="nowrap">
            <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" />
            <Link to="/" aria-label={t('app.name')} style={{ textDecoration: 'none' }}>
              <BrandMark />
            </Link>
          </Group>
          <div className="grace-header-search"><SearchField /></div>
          <Group gap="sm" wrap="nowrap" className="grace-header-end">
            <SearchIconButton />
            <LanguageSwitch />
            <NotificationBell />
            <ColorSchemeToggle />
            <Menu position="bottom-end" width={240} withInitialFocusPlaceholder={false}>
              <Menu.Target>
                <UnstyledButton aria-label={t('nav.userMenu')} style={{ borderRadius: '50%' }}>
                  <Avatar radius="xl" size="sm" color="grace" variant="filled">
                    {(user?.full_name ?? '?').slice(0, 1).toUpperCase()}
                  </Avatar>
                </UnstyledButton>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{user?.email}</Menu.Label>
                <Menu.Item leftSection={<IconUser size={14} />} onClick={() => navigate('/profile')}>
                  {t('nav.profile')}
                </Menu.Item>
                <Menu.Item
                  leftSection={<IconLogout size={14} />}
                  onClick={async () => {
                    await logout()
                    navigate('/login')
                  }}
                >
                  {t('nav.logout')}
                </Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        </div>
      </AppShell.Header>

      <AppShell.Navbar p="xs">
        <AppShell.Section grow component={ScrollArea}>
          {GROUP_ORDER.map((group, i) => {
            const items = (modules.data ?? []).filter((m) => m.group === group)
            if (!items.length) return null
            return (
              <Fragment key={group}>
                <Text fz="xs" fw={600} c="dimmed" px="xs" mt={i > 0 ? 'md' : 4} mb={4}>{t(`groups.${group}`)}</Text>
                {items.map((m) => (
                  <NavLink
                    key={m.key}
                    component={RouterLink}
                    to={m.key === 'dashboard' ? '/' : m.path}
                    end={m.key === 'dashboard'}
                    label={t(`modules.${m.key}`)}
                    leftSection={<ModuleIcon name={m.icon} />}
                    onClick={close}
                  />
                ))}
              </Fragment>
            )
          })}
        </AppShell.Section>
      </AppShell.Navbar>

      <AppShell.Main>
        <Outlet />
      </AppShell.Main>
      <GlobalSearch />
    </AppShell>
  )
}
