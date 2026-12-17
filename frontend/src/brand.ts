import { createTheme, type MantineColorsTuple } from '@mantine/core'

/** Palette di GRaCe, ricavata dal logo (public/brand). Non usare colori fuori da qui. */
export const brand = {
  navy: '#1c3860', // wordmark
  blue: '#2f63f7', // scudo, azione primaria
  teal: '#14948a', // scudo, accento
} as const

type RGB = [number, number, number]
const hex = (h: string): RGB => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as RGB
const toHex = (c: RGB) => '#' + c.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')
const mix = (a: RGB, b: RGB, t: number): RGB => [0, 1, 2].map((i) => a[i] + (b[i] - a[i]) * t) as RGB

/** 10 tonalità: 0-5 verso il bianco, 6 = colore base, 7-9 verso il blu notte. */
function scale(base: string): MantineColorsTuple {
  const c = hex(base)
  const white: RGB = [255, 255, 255]
  const deep: RGB = hex('#0f1d36')
  const light = [0.93, 0.84, 0.7, 0.52, 0.3, 0.12].map((t) => toHex(mix(c, white, t)))
  const dark = [0.14, 0.3, 0.48].map((t) => toHex(mix(c, deep, t)))
  return [...light, base, ...dark] as unknown as MantineColorsTuple
}

/** Neutri "blu inchiostro" (tinta del navy del logo) al posto del grigio freddo di default.
 *  gray[5] e gray[6] reggono il contrasto AA (4,5:1) su bianco: servono a testo secondario e segnaposto. */
const gray: MantineColorsTuple = [
  '#f6f8fc', '#eef1f7', '#e1e6f0', '#ccd4e3', '#a9b4ca',
  '#6b7a94', '#586782', '#445169', '#323d52', '#222b3d',
]

/** Tema scuro: blu notte derivato dal navy del logo. Mantine usa dark[7] come sfondo, dark[6] per
 *  superfici e campi, dark[4] per i bordi, dark[0] per il testo, dark[2] per il testo secondario. */
const dark: MantineColorsTuple = [
  '#e8eefa', '#c9d3e8', '#a3b2cf', '#8a9bbb', '#33456a',
  '#27385a', '#1b2a45', '#121d33', '#0d1526', '#080e1a',
]

export const theme = createTheme({
  primaryColor: 'grace',
  primaryShade: 6,
  black: '#16233a', // testo in tema chiaro: inchiostro blu, non nero puro
  // red: base più scura del default di Mantine (#fa5252, 3,3:1 con testo bianco) per i pulsanti distruttivi (≥4,5:1).
  colors: { grace: scale(brand.blue), teal: scale(brand.teal), navy: scale(brand.navy), red: scale('#c92a2a'), gray, dark },
  fontFamily: 'Inter, "Segoe UI", system-ui, -apple-system, Roboto, "Helvetica Neue", Arial, sans-serif',
  headings: { fontFamily: '"Outfit", Inter, system-ui, sans-serif', fontWeight: '600' },
  defaultRadius: 'md',
  components: {
    Title: { styles: { root: { color: 'light-dark(var(--mantine-color-navy-6), var(--mantine-color-dark-0))' } } },
  },
})
