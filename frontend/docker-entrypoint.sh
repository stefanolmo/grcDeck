#!/bin/sh
# Controlla la coerenza tra indirizzo e modalità TLS prima di avviare Caddy:
# un hostname con TLS=off farebbe richiedere a Caddy certificati Let's Encrypt in automatico.
set -eu

SITE="${GRC_SITE_ADDRESS:-:80}"
TLS="${GRC_TLS:-off}"

case "$TLS" in
  off|letsencrypt|internal|custom) ;;
  *) echo "GRC_TLS non valido: '$TLS' (usa off | letsencrypt | internal | custom)" >&2; exit 1 ;;
esac

case "$SITE" in
  :*) is_hostname=0 ;;
  *)  is_hostname=1 ;;
esac

if [ "$TLS" = "off" ] && [ "$is_hostname" = "1" ]; then
  echo "GRC_SITE_ADDRESS='$SITE' è un hostname ma GRC_TLS=off. Per HTTPS imposta GRC_TLS (letsencrypt|internal|custom); per solo HTTP usa GRC_SITE_ADDRESS=:80." >&2
  exit 1
fi
if [ "$TLS" != "off" ] && [ "$is_hostname" = "0" ]; then
  echo "GRC_TLS=$TLS richiede un hostname in GRC_SITE_ADDRESS (es. grc.azienda.local), non '$SITE'." >&2
  exit 1
fi
CERTS="${GRC_CERT_DIR:-/certs}"
if [ "$TLS" = "custom" ] && { [ ! -r "$CERTS/fullchain.pem" ] || [ ! -r "$CERTS/privkey.pem" ]; }; then
  echo "GRC_TLS=custom: mancano deploy/certs/fullchain.pem e/o deploy/certs/privkey.pem." >&2
  exit 1
fi

exec "$@"
