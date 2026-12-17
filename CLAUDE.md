# GRaCe (repo grcDeck) — note per lo sviluppo

Piattaforma GRC interna (clone funzionale di Formalize), single tenant, on-prem, it/en. Sviluppo modulare per fasi:
vedi `docs/ARCHITECTURE.md` (roadmap) e `README.md` (comandi).

- Backend: `cd backend && . .venv/bin/activate && export GRC_DEBUG=1`; test `pytest` (richiede PostgreSQL locale, utente `grc`); lint `ruff check . && ruff format .`.
- Frontend: `cd frontend`; `npm run build` (tsc + vite) deve passare.
- Errori API: sempre `{"code": ...}`; aggiungere la traduzione in `frontend/src/i18n/{it,en}.json` (`errors.<code>`).
- Nuovo modulo: vedi "Modularità" in `docs/ARCHITECTURE.md`. Ogni stringa UI va in entrambe le lingue.
- Non copiare testi, loghi o asset di Formalize: si replica il modello funzionale, non l'identità.
- Contenuti normativi (controlli, policy): bozze da validare con consulente legale/compliance; non inventare riferimenti.
- Nuove entità: estendi `EntityBase` + `register_entity` (vedi «Motore di entità» in `docs/ARCHITECTURE.md`); scrivi sempre tramite `apps/entities/services.py`.
- Permessi: usa `user.can(risorsa, azione)`; non confrontare ruoli (`user.role == ...`). Test dei client: `api` e `auth_client` sono lo stesso oggetto, per più utenti in un test crea `APIClient()` separati.
- Dopo modifiche ai modelli: `makemigrations` e controlla `makemigrations --check`. I test girano senza `--reuse-db`.

## Brand
Prodotto: **GRaCe** — *Governance · Risk · Compliance*. Asset in `frontend/public/brand` (marchio, logo completo) e favicon in
`frontend/public`; palette e tema Mantine in `frontend/src/brand.ts` (navy `#1c3860`, blu `#2f63f7`, teal `#14948a`; font titoli Outfit, self-hosted).
Il logo è pensato per **sfondi chiari**: non ricolorarlo, non usarlo su sfondi scuri, non ridisegnarlo. Header = marchio + testo `GRaCe`;
logo completo solo nella schermata di login. Usa i colori da `brand.ts`/tema (`color="grace"`), non esadecimali sparsi.

## Deploy / HTTPS
`web` = Caddy (`frontend/Caddyfile`, `frontend/docker-entrypoint.sh`); modalità TLS `off|letsencrypt|internal|custom` via `GRC_TLS` + `GRC_SITE_ADDRESS`.
Provare la config senza Docker: installa `caddy`, `GRC_WEB_ROOT=<cartella dist>`, `GRC_CERT_DIR=<cartella certificati>`, aggiungi `backend`/hostname a `/etc/hosts`
e fai bypassare il proxy di rete del sandbox (`NO_PROXY`). Il backend in compose ha sempre `GRC_BEHIND_PROXY=1`.
