import { ActionIcon, Button, Group, Select, Stack, Text, TextInput } from '@mantine/core'
import { IconTrash } from '@tabler/icons-react'
import { useTranslation } from 'react-i18next'

export interface Contact { name: string; role: string; email: string; phone: string; language: string }
const empty = (): Contact => ({ name: '', role: '', email: '', phone: '', language: 'it' })

/** Contatti del fornitore (nome, ruolo, email, telefono, lingua): il primo con email riceve i questionari. */
export function ContactsEditor({ value, onChange, disabled }: { value: Contact[]; onChange: (v: Contact[]) => void; disabled?: boolean }) {
  const { t } = useTranslation()
  const rows = value ?? []
  const set = (i: number, patch: Partial<Contact>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  return (
    <Stack gap="xs">
      <Text size="sm" fw={500}>{t('fields.contract.supplier_contacts')}</Text>
      <Text size="xs" c="dimmed">{t('suppliers.contactsHelp')}</Text>
      {rows.map((c, i) => (
        <Group key={i} align="flex-end" gap="xs" wrap="wrap">
          <TextInput label={t('suppliers.contact.name')} size="xs" disabled={disabled} value={c.name} onChange={(e) => set(i, { name: e.currentTarget.value })} />
          <TextInput label={t('suppliers.contact.role')} size="xs" disabled={disabled} value={c.role} onChange={(e) => set(i, { role: e.currentTarget.value })} />
          <TextInput label={t('suppliers.contact.email')} size="xs" type="email" disabled={disabled} value={c.email} onChange={(e) => set(i, { email: e.currentTarget.value })} />
          <TextInput label={t('suppliers.contact.phone')} size="xs" w={130} disabled={disabled} value={c.phone} onChange={(e) => set(i, { phone: e.currentTarget.value })} />
          <Select label={t('suppliers.contact.language')} size="xs" w={90} allowDeselect={false} disabled={disabled} data={[{ value: 'it', label: 'IT' }, { value: 'en', label: 'EN' }]} value={c.language || 'it'} onChange={(v) => set(i, { language: v ?? 'it' })} />
          {!disabled && <ActionIcon variant="subtle" color="red" aria-label={t('entity.remove')} onClick={() => onChange(rows.filter((_, j) => j !== i))}><IconTrash size={14} /></ActionIcon>}
        </Group>
      ))}
      {!disabled && <Group><Button size="compact-xs" variant="light" disabled={rows.length >= 20} onClick={() => onChange([...rows, empty()])}>{t('suppliers.contact.add')}</Button></Group>}
    </Stack>
  )
}
