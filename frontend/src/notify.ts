import { notifications } from '@mantine/notifications'
import i18n from './i18n'

/** Il pulsante «chiudi» dei messaggi a comparsa deve avere un nome accessibile (WCAG): lo si aggiunge a ogni messaggio. */
type Show = typeof notifications.show
const original: Show = notifications.show.bind(notifications)
const patched: Show = (data, store) => original({ closeButtonProps: { 'aria-label': i18n.t('common.close') }, ...data }, store)
;(notifications as { show: Show }).show = patched
