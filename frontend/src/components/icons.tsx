import {
  IconAlertTriangle,
  IconClipboardCheck,
  IconFileText,
  IconFlame,
  IconLayoutDashboard,
  IconListCheck,
  IconLifebuoy,
  IconLock,
  IconServer,
  IconSettings,
  IconShieldCheck,
  IconSquareDot,
  IconTruck,
  IconBinaryTree,
  type Icon,
} from '@tabler/icons-react'

// Il backend restituisce il nome dell'icona; qui lo mappiamo al componente.
const ICONS: Record<string, Icon> = {
  'layout-dashboard': IconLayoutDashboard,
  'alert-triangle': IconAlertTriangle,
  'shield-check': IconShieldCheck,
  'file-text': IconFileText,
  'list-checks': IconListCheck,
  truck: IconTruck,
  flame: IconFlame,
  server: IconServer,
  'clipboard-check': IconClipboardCheck,
  'life-buoy': IconLifebuoy,
  lock: IconLock,
  workflow: IconBinaryTree,
  settings: IconSettings,
}

export function ModuleIcon({ name, size = 18 }: { name: string; size?: number }) {
  const C = ICONS[name] ?? IconSquareDot
  return <C size={size} stroke={1.6} />
}
