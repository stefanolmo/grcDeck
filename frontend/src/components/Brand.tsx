import { Group, Image, Text } from '@mantine/core'
import { brand } from '../brand'

/** Marchio + nome per l'header (il logo completo con payoff è solo per la schermata di login). */
export function BrandMark({ size = 30 }: { size?: number }) {
  return (
    <Group gap={8} wrap="nowrap">
      <Image src="/brand/grace-mark-128.png" alt="" h={size} w="auto" fit="contain" />
      <Text ff="Outfit, sans-serif" fw={700} fz={size * 0.75} c={brand.navy} lh={1}>
        GRaCe
      </Text>
    </Group>
  )
}

/** Logo completo (scudo + GRaCe + Governance · Risk · Compliance). Solo su sfondi chiari. */
export function BrandLogo({ width = 340 }: { width?: number }) {
  return <Image src="/brand/grace-logo-900.png" alt="GRaCe — Governance · Risk · Compliance" w={width} maw="100%" h="auto" />
}
