import { Alert, Button, Divider, Group, Stack, Text, Title } from '@mantine/core'
import { IconInbox } from '@tabler/icons-react'
import { useState } from 'react'
import { DateField } from '../components/DateField'
import { EmptyState } from '../components/ui/EmptyState'
import { RISK_LEVELS, RiskLevelChip } from '../components/ui/Risk'
import { RiskMatrix } from '../components/ui/RiskMatrix'
import { StatusChip, TONES } from '../components/ui/StatusChip'

/** Guida visiva dei componenti (solo in sviluppo: `npm run dev`, /styleguide). Serve a vedere e testare i token nei due temi. */
export function Styleguide() {
  const [date, setDate] = useState<string | null>('2027-03-31')
  const statuses: { tone: (typeof TONES)[number]; label: string }[] = [
    { tone: 'ok', label: 'Conforme' }, { tone: 'info', label: 'In corso' }, { tone: 'warn', label: 'Parzialmente conforme' },
    { tone: 'critical', label: 'Non conforme' }, { tone: 'neutral', label: 'Non applicabile' },
  ]
  return (
    <Stack gap="xl" maw={760}>
      <Title order={2}>Styleguide</Title>
      <Stack gap="xs"><Title order={4}>Toni di stato</Title>
        <Group>{TONES.map((t) => <StatusChip key={t} tone={t}>{t}</StatusChip>)}</Group>
        <Group>{statuses.map((s) => <StatusChip key={s.label} tone={s.tone}>{s.label}</StatusChip>)}</Group>
        <Group>{TONES.map((t) => <StatusChip key={t} tone={t} size="sm">{t}</StatusChip>)}</Group>
      </Stack>
      <Divider />
      <Stack gap="xs"><Title order={4}>Livelli di rischio</Title>
        <Text size="sm" c="dimmed">Colore + barre + testo: il livello si legge anche senza distinguere i colori.</Text>
        <Group>{RISK_LEVELS.map((l) => <RiskLevelChip key={l} level={l} />)}</Group>
      </Stack>
      <Stack gap="xs"><Title order={4}>Matrice probabilità × impatto</Title><RiskMatrix /></Stack>
      <Divider />
      <Stack gap="xs"><Title order={4}>Azioni e avvisi</Title>
        <Group><Button>Primaria</Button><Button variant="default">Secondaria</Button><Button color="red" variant="subtle">Distruttiva</Button></Group>
        <Alert color="grace" title="Informazione">Testo di un avviso informativo.</Alert>
      </Stack>
      <Divider />
      <Stack gap="xs"><Title order={4}>Data</Title><DateField label="Fine garanzia" value={date} onChange={setDate} /></Stack>
      <Divider />
      <Stack gap="xs"><Title order={4}>Stato vuoto</Title>
        <EmptyState icon={<IconInbox size={22} stroke={1.6} />} title="Nessun rischio ancora" text="Crea il primo rischio per iniziare a misurare l'esposizione."
          actions={[{ label: 'Nuovo rischio', onClick: () => {}, primary: true }, { label: 'Importa da Excel', onClick: () => {} }]} />
      </Stack>
    </Stack>
  )
}
